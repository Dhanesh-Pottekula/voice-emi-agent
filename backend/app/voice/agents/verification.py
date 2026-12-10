import re
from datetime import date, datetime

from livekit.agents import RunContext, function_tool
from livekit.agents.llm import ChatContext

from app.db.engine import AsyncSessionFactory
from app.domain.enums import CallOutcomeType, LanguageCode
from app.services.call_service import CallService
from app.services.livekit_gateway import LiveKitGateway
from app.voice.agents.base import BaseLumenAgent
from app.voice.agents.reminder import ReminderAgent
from app.voice.compactor import ContextCompactor
from app.voice.prompts import build_stage_a_instructions
from app.voice.state import CallState

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%B %d, %Y",
    "%b %d, %Y",
)

_UNVERIFIED_OUTCOMES = {
    "wrong_number": CallOutcomeType.WRONG_NUMBER,
    "family_member": CallOutcomeType.FAMILY_MEMBER,
    "refused_or_opt_out": CallOutcomeType.REFUSED_OR_OPT_OUT,
    "callback": CallOutcomeType.CALLBACK,
    "no_response": CallOutcomeType.NO_RESPONSE,
}


def _parse_dob(raw: str) -> date | None:
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", raw.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _normalize_last4(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    return digits[-4:] if len(digits) >= 4 else digits


class VerificationAgent(BaseLumenAgent):
    """Stage A agent: confirms identity with strict zero financial disclosure."""

    def __init__(
        self,
        *,
        state: CallState,
        compactor: ContextCompactor,
        livekit_gateway: LiveKitGateway,
        chat_ctx: ChatContext | None = None,
    ) -> None:
        super().__init__(
            instructions=build_stage_a_instructions(state),
            state=state,
            compactor=compactor,
            livekit_gateway=livekit_gateway,
            chat_ctx=chat_ctx,
        )

    def _build_instructions(self) -> str:
        return build_stage_a_instructions(self.state)

    async def on_enter(self) -> None:
        await self._emit(
            "agent_state",
            {
                "stage": "verification",
                "language": self.state.current_language.value,
                "verified": False,
            },
        )
        first_name = self.state.borrower_identity.full_name.split()[0]
        if self.state.current_language == LanguageCode.HI_IN:
            greeting = (
                f"नमस्ते! मैं लुमेन फाइनेंस से माया बोल रही हूँ। क्या मेरी बात {first_name} से हो रही है? "
                f"बस कन्फर्म करने के लिए अपनी जन्मतिथि या मोबाइल नंबर के आखिरी चार अंक बता दीजिए।"
            )
        else:
            greeting = (
                f"Hi! This is Maya calling from Lumen Finance. Am I speaking with {first_name}? "
                f"Just to confirm it's you, could you share your date of birth or the last four digits of your mobile number?"
            )
        await self.session.say(greeting, allow_interruptions=True)

    @function_tool
    async def verify_borrower(
        self,
        context: RunContext,
        dob: str = "",
        last4: str = "",
    ):
        """Verify the caller's identity using either their date of birth or last 4 phone digits.

        Args:
            dob: Date of birth provided by the caller (e.g. '1992-05-14' or '14 May 1992').
            last4: Last 4 digits of the registered mobile number provided by the caller.
        """
        identity = self.state.borrower_identity
        expected_last4 = _normalize_last4(identity.phone_e164)

        dob_match = bool(dob.strip()) and _parse_dob(dob) == identity.dob
        last4_match = bool(last4.strip()) and _normalize_last4(last4) == expected_last4

        if dob_match or last4_match:
            async with AsyncSessionFactory() as db:
                call_service = CallService(db, livekit_gateway=self.livekit_gateway)
                financial_ctx = await call_service.load_stage_b_financial_context(
                    self.state.borrower_id, self.state.installment_id
                )

            self.state.financial_context = financial_ctx
            self.state.outcome.verified = True
            self.state.runtime.stage = "reminder"

            await self._emit(
                "verification_status",
                {
                    "verified": True,
                    "attempts": self.state.runtime.verification_attempts + 1,
                },
            )
            await self._emit(
                "tool_call",
                {"tool": "verify_borrower", "result": "verified"},
            )
            # Return ONLY ReminderAgent (no spoken reply from Stage A -> zero double-speaking)
            return ReminderAgent(
                state=self.state,
                compactor=self.compactor,
                livekit_gateway=self.livekit_gateway,
            )

        self.state.runtime.verification_attempts += 1
        attempts = self.state.runtime.verification_attempts

        await self._emit(
            "verification_status",
            {"verified": False, "attempts": attempts},
        )
        await self._emit(
            "tool_call",
            {"tool": "verify_borrower", "result": f"failed_attempt_{attempts}"},
        )

        if attempts >= 2:
            await self.close_and_persist(
                CallOutcomeType.VERIFICATION_FAILED.value,
                "Caller failed identity verification twice.",
            )
            return (
                "Verification failed twice. Politely apologize, state that you cannot proceed "
                "without verification for security reasons, and say goodbye without mentioning any loan details."
            )

        return (
            "The provided details did not match. Politely ask the caller once more for either "
            "their date of birth or the last 4 digits of their registered mobile number."
        )

    @function_tool
    async def handle_unverified_exit(
        self,
        context: RunContext,
        reason: str,
        notes: str = "",
    ) -> str:
        """End the call immediately without disclosing any account details.

        Args:
            reason: One of 'wrong_number', 'family_member', 'refused_or_opt_out', 'callback', 'no_response'.
            notes: Brief factual note explaining why the call ended unverified.
        """
        outcome_enum = _UNVERIFIED_OUTCOMES.get(
            reason.strip().lower(), CallOutcomeType.REFUSED_OR_OPT_OUT
        )
        await self._emit(
            "tool_call",
            {"tool": "handle_unverified_exit", "reason": outcome_enum.value},
        )
        await self.close_and_persist(outcome_enum.value, notes)
        return (
            "Politely thank the caller for their time and say goodbye immediately. "
            "Do NOT disclose any loan, EMI, or account details."
        )
