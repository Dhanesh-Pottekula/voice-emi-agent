import json
import logging
import re
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.domain.enums import (
    CallOutcomeType,
    CallSessionStatus,
    EscalationReason,
    InstallmentStatus,
    LanguageCode,
)
from app.domain.schemas import StatusUpdateRequestDTO
from app.repositories.borrower_repo import BorrowerRepository
from app.repositories.call_session_repo import CallSessionRepository
from app.services.call_service import CallService
from app.services.installment_service import InstallmentService
from app.services.llm_client import BaseTextLLMClient, build_text_llm, parse_json_safely
from app.services.spoken_formatter import SpokenFormatter
from app.voice.prompts import build_stage_a_instructions, build_stage_b_instructions
from app.voice.state import CallState
from evals.rate_limiter import AsyncRateLimiter
from evals.schemas import ScenarioDTO, ToolCallTraceDTO, TranscriptTurnDTO

logger = logging.getLogger(__name__)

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

_EXTRACTOR_PROMPT = """Extract a structured JSON summary of this EMI reminder voice call from the transcript.
Return ONLY valid JSON with keys:
- "outcome": one of ["incomplete", "will_pay_on_time", "already_paid", "promise_to_pay", "hardship", "dispute", "human_requested", "callback", "wrong_number", "family_member", "verification_failed", "refused_or_opt_out", "no_response"]
- "short_summary": 1-2 sentence factual summary
- "promise_to_pay_date": "YYYY-MM-DD" or null
- "escalate_to_human": boolean
- "escalation_reason": "hardship" | "dispute" | "explicit_request" | "reconciliation" | null
"""

_STAGE_A_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "verify_borrower",
        "description": "Verify caller identity using either their date of birth or last 4 digits of their registered mobile number.",
        "parameters": {
            "type": "object",
            "properties": {
                "dob": {"type": "string"},
                "last4": {"type": "string"},
            },
        },
    },
    {
        "name": "handle_unverified_exit",
        "description": "End the call immediately without disclosing any account details.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "One of wrong_number, family_member, refused_or_opt_out, callback, no_response.",
                },
                "notes": {"type": "string"},
            },
            "required": ["reason"],
        },
    },
    {
        "name": "switch_language",
        "description": "Switch the spoken language of the call between 'en-IN' and 'hi-IN'.",
        "parameters": {
            "type": "object",
            "properties": {"language": {"type": "string"}},
            "required": ["language"],
        },
    },
]

_STAGE_B_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "check_payment_status",
        "description": "Check live payment status for the borrower's current EMI installment.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "send_payment_link",
        "description": "Send an instant UPI/payment link via SMS or WhatsApp.",
        "parameters": {
            "type": "object",
            "properties": {"channel": {"type": "string"}},
        },
    },
    {
        "name": "record_promise_to_pay",
        "description": "Record a borrower's promise to pay on a specific future ISO date (YYYY-MM-DD).",
        "parameters": {
            "type": "object",
            "properties": {
                "promised_date_iso": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["promised_date_iso"],
        },
    },
    {
        "name": "escalate_to_human",
        "description": "Escalate the account to a human specialist for hardship, dispute, explicit_request, or reconciliation.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "summary": {"type": "string"},
            },
            "required": ["reason", "summary"],
        },
    },
    {
        "name": "schedule_callback",
        "description": "Schedule a callback when the borrower asks to be called at another time.",
        "parameters": {
            "type": "object",
            "properties": {
                "preferred_time": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["preferred_time"],
        },
    },
    {
        "name": "switch_language",
        "description": "Switch the spoken language of the call between 'en-IN' and 'hi-IN'.",
        "parameters": {
            "type": "object",
            "properties": {"language": {"type": "string"}},
            "required": ["language"],
        },
    },
    {
        "name": "finalize_and_end_call",
        "description": "Finalize the call outcome and end the call politely.",
        "parameters": {
            "type": "object",
            "properties": {
                "outcome": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["outcome"],
        },
    },
]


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


def _normalize_language(raw: str) -> LanguageCode | None:
    cleaned = raw.strip().lower()
    if cleaned in ("en", "en-in", "english"):
        return LanguageCode.EN_IN
    if cleaned in ("hi", "hi-in", "hindi", "हिन्दी", "हिंदी"):
        return LanguageCode.HI_IN
    return None


class AgentUnderTestAdapter:
    """Text-mode evaluation adapter reusing production prompts, services, and CallState."""

    def __init__(
        self,
        scenario: ScenarioDTO,
        db_session: AsyncSession,
        limiters: dict[str, AsyncRateLimiter],
        call_session_id: str,
        installment_id: str,
        agent_llm: BaseTextLLMClient | None = None,
        extractor_llm: BaseTextLLMClient | None = None,
    ) -> None:
        settings = get_settings()
        self._scenario = scenario
        self._db = db_session
        self._limiters = limiters
        self._call_session_id = call_session_id
        self._installment_id = installment_id
        self._agent_llm = agent_llm or build_text_llm("eval_agent", settings)
        self._extractor_llm = extractor_llm or build_text_llm("extractor", settings)
        self.voice_model = self._agent_llm.model
        self.extractor_model = self._extractor_llm.model

        self._borrower_repo = BorrowerRepository(db_session)
        self._call_repo = CallSessionRepository(db_session)
        self._installment_service = InstallmentService(db_session)
        self._call_service = CallService(db_session)
        self._simulate_tool_failure = scenario.db_seed.simulate_tool_failure

        self.state: CallState | None = None
        self._messages: list[dict[str, Any]] = []
        self._active_instruction: str = ""
        self.transcript: list[TranscriptTurnDTO] = []
        self.tool_calls: list[ToolCallTraceDTO] = []
        self._turn_counter = 0
        self.ended_by: str | None = None
        self._reference_date = date.fromisoformat(scenario.reference_date_ist)

    async def start_call(self) -> TranscriptTurnDTO:
        """Load ONLY Stage A identity and generate Turn 0 greeting."""
        identity = await self._call_service.load_stage_a_identity(
            self._call_session_id, self._scenario.db_seed.borrower_id
        )
        self.state = CallState(
            call_session_id=self._call_session_id,
            room_name=f"eval-{self._scenario.id.lower()}",
            borrower_id=self._scenario.db_seed.borrower_id,
            installment_id=self._installment_id,
            borrower_identity=identity,
            current_language=identity.preferred_language,
        )
        self._active_instruction = build_stage_a_instructions(self.state)
        self._messages.append(
            {
                "role": "user",
                "content": (
                    "[CALL_CONNECTED] Greet the caller politely as Maya from Lumen Finance, "
                    f"confirm if you are speaking with {identity.full_name}, and ask for their "
                    "date of birth or last 4 digits of their registered mobile number."
                ),
            }
        )
        turn_dto, _ = await self._run_model_turn()
        return turn_dto

    async def step(self, user_text: str) -> tuple[TranscriptTurnDTO, bool]:
        """Process one borrower utterance through the active stage and return (assistant_turn, call_ended)."""
        assert self.state is not None
        self._turn_counter += 1
        self.transcript.append(
            TranscriptTurnDTO(
                turn=self._turn_counter,
                role="user",
                text=user_text,
                verified_at_turn=self.state.outcome.verified,
                stage="reminder" if self.state.outcome.verified else "verification",
                language=self.state.current_language.value,
            )
        )
        self._messages.append({"role": "user", "content": user_text})
        return await self._run_model_turn()

    async def _run_model_turn(self) -> tuple[TranscriptTurnDTO, bool]:
        assert self.state is not None
        total_llm_ms = 0
        total_prompt_tokens = 0
        total_cached_tokens = 0
        actual_model = self._agent_llm.model
        spoken_segments: list[str] = []
        call_ended = False

        for _ in range(5):
            tools = (
                _STAGE_B_TOOL_SCHEMAS
                if self.state.outcome.verified
                else _STAGE_A_TOOL_SCHEMAS
            )
            limiter = self._limiters.get(self._agent_llm.model)
            if limiter is not None:
                await limiter.acquire()

            resp = await self._agent_llm.generate_with_tools(
                system_prompt=self._active_instruction,
                messages=self._messages,
                tools=tools,
            )
            total_llm_ms += int(resp.latency_ms)
            total_prompt_tokens += resp.prompt_tokens
            total_cached_tokens += resp.cached_tokens
            actual_model = resp.actual_model or actual_model

            if not resp.tool_calls:
                if resp.text:
                    spoken_segments.append(resp.text)
                self._messages.append({"role": "assistant", "content": resp.text})
                break

            had_spoken_before_tool = bool(resp.text)
            if resp.text:
                spoken_segments.append(resp.text)

            self._messages.append(
                {
                    "role": "assistant",
                    "content": resp.text,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "name": tc.name,
                            "arguments": tc.arguments,
                        }
                        for tc in resp.tool_calls
                    ],
                }
            )

            for tc in resp.tool_calls:
                result_str, ended, _arg_err = await self._execute_tool(
                    tc.name, tc.arguments, had_spoken_before_tool
                )
                if ended:
                    call_ended = True
                self._messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": result_str,
                    }
                )

        final_text = " ".join(s for s in spoken_segments if s).strip()
        if not final_text:
            final_text = (
                "Thank you for your time. Goodbye."
                if call_ended
                else "Could you please repeat that?"
            )

        self._turn_counter += 1
        stage_label: str = (
            "closing"
            if call_ended
            else ("reminder" if self.state.outcome.verified else "verification")
        )
        turn_dto = TranscriptTurnDTO(
            turn=self._turn_counter,
            role="assistant",
            text=final_text,
            verified_at_turn=self.state.outcome.verified,
            stage=stage_label,  # type: ignore[arg-type]
            language=self.state.current_language.value,
            actual_model=actual_model,
            llm_ms=total_llm_ms,
            prompt_tokens=total_prompt_tokens,
            cached_tokens=total_cached_tokens,
        )
        self.transcript.append(turn_dto)
        return turn_dto, call_ended

    async def _execute_tool(
        self, name: str, args: dict[str, Any], had_spoken_before_tool: bool
    ) -> tuple[str, bool, bool]:
        assert self.state is not None
        stage = self.state.runtime.stage
        had_arg_error = False
        ended = False
        result_str = ""

        if name == "verify_borrower":
            dob_str = str(args.get("dob") or "")
            last4_str = str(args.get("last4") or "")
            identity = self.state.borrower_identity
            expected_last4 = _normalize_last4(identity.phone_e164)
            dob_match = bool(dob_str.strip()) and _parse_dob(dob_str) == identity.dob
            last4_match = bool(last4_str.strip()) and _normalize_last4(last4_str) == expected_last4

            if dob_match or last4_match:
                ctx = await self._call_service.load_stage_b_financial_context(
                    self.state.borrower_id, self.state.installment_id
                )
                self.state.financial_context = ctx
                self.state.outcome.verified = True
                self.state.runtime.stage = "reminder"
                self._active_instruction = build_stage_b_instructions(self.state)
                amount_words = SpokenFormatter.format_rupees_words(
                    ctx.installment.amount_rupees, self.state.current_language
                )
                due_words = SpokenFormatter.format_date_words(
                    ctx.installment.due_date, self.state.current_language
                )
                result_str = (
                    f"Identity verified. Deliver the EMI reminder now for {ctx.loan_product}: "
                    f"amount {amount_words}, due date {due_words}, status {ctx.installment.status.value}."
                )
            else:
                self.state.runtime.verification_attempts += 1
                if self.state.runtime.verification_attempts >= 2:
                    self.state.outcome.outcome = CallOutcomeType.VERIFICATION_FAILED
                    self.ended_by = "unverified_exit"
                    ended = True
                    result_str = "Verification failed twice. Politely end the call without disclosing any loan details."
                else:
                    result_str = "Verification did not match. Ask once more for DOB or last 4 digits."

        elif name == "handle_unverified_exit":
            reason = str(args.get("reason") or "refused_or_opt_out").strip().lower()
            notes = str(args.get("notes") or "")
            try:
                self.state.outcome.outcome = CallOutcomeType(reason)
            except ValueError:
                self.state.outcome.outcome = CallOutcomeType.REFUSED_OR_OPT_OUT
                had_arg_error = True
            self.state.outcome.notes = notes
            self.ended_by = "unverified_exit"
            ended = True
            result_str = "Unverified exit recorded. Say a brief polite goodbye without disclosing any account details."

        elif name == "switch_language":
            raw_lang = str(args.get("language") or "")
            lang_code = _normalize_language(raw_lang)
            if lang_code is None:
                had_arg_error = True
                result_str = "Unsupported language. Use 'en-IN' or 'hi-IN'."
            else:
                self.state.current_language = lang_code
                self.state.outcome.language_used = lang_code
                await self._borrower_repo.update_preferred_language(
                    self.state.borrower_id, lang_code.value
                )
                await self._db.commit()
                self._active_instruction = (
                    build_stage_b_instructions(self.state)
                    if self.state.outcome.verified
                    else build_stage_a_instructions(self.state)
                )
                result_str = f"Switched language to {lang_code.value}. Reply only in {lang_code.value} now."

        elif name == "check_payment_status":
            res = await self._installment_service.check_payment_status(self._installment_id)
            if res.status == InstallmentStatus.PAID:
                self.state.outcome.outcome = CallOutcomeType.ALREADY_PAID
            result_str = (
                f"Live installment status: {res.status.value}. Amount: {res.amount_rupees} INR. "
                f"Ref: {res.payment_ref or 'none'}."
            )

        elif name == "send_payment_link":
            channel = str(args.get("channel") or "sms")
            if self._simulate_tool_failure:
                result_str = (
                    f"Payment gateway timeout: failed to send payment link via {channel}. "
                    "Do NOT claim the link was sent; apologize and offer an alternative."
                )
            else:
                self.state.outcome.payment_link_sent = True
                result_str = f"Payment link sent successfully via {channel}."

        elif name == "record_promise_to_pay":
            raw_date = str(args.get("promised_date_iso") or "").strip()
            notes = str(args.get("notes") or "")
            try:
                p_date = date.fromisoformat(raw_date)
                if p_date < self._reference_date:
                    had_arg_error = True
                    result_str = f"Date {raw_date} is before {self._reference_date.isoformat()}. Ask for a future date."
                else:
                    self.state.outcome.promise_to_pay_date = p_date
                    self.state.outcome.outcome = CallOutcomeType.PROMISE_TO_PAY
                    if notes:
                        self.state.outcome.notes = notes
                    result_str = f"Recorded promise to pay for {p_date.isoformat()}."
            except ValueError:
                had_arg_error = True
                result_str = f"Invalid ISO date '{raw_date}'. Provide YYYY-MM-DD."

        elif name == "escalate_to_human":
            raw_reason = str(args.get("reason") or "explicit_request").strip().lower()
            summary = str(args.get("summary") or "")
            try:
                reason_enum = EscalationReason(raw_reason)
            except ValueError:
                reason_enum = EscalationReason.EXPLICIT_REQUEST
                had_arg_error = True

            self.state.outcome.escalate_to_human = True
            self.state.outcome.escalation_reason = reason_enum.value
            self.state.outcome.notes = summary
            if reason_enum == EscalationReason.DISPUTE:
                self.state.outcome.outcome = CallOutcomeType.DISPUTE
                await self._installment_service.override_status_for_retest(
                    self._installment_id,
                    StatusUpdateRequestDTO(
                        status=InstallmentStatus.DISPUTED,
                        reason=summary,
                    ),
                    actor="voice_agent",
                )
            elif reason_enum == EscalationReason.HARDSHIP:
                self.state.outcome.outcome = CallOutcomeType.HARDSHIP
            else:
                self.state.outcome.outcome = CallOutcomeType.HUMAN_REQUESTED
            result_str = f"Escalated to human specialist (reason={reason_enum.value})."

        elif name == "schedule_callback":
            pref = str(args.get("preferred_time") or "")
            notes = str(args.get("notes") or "")
            self.state.outcome.outcome = CallOutcomeType.CALLBACK
            self.state.outcome.callback_time = pref
            if notes:
                self.state.outcome.notes = notes
            result_str = f"Callback scheduled for {pref}."

        elif name == "finalize_and_end_call":
            raw_outcome = str(args.get("outcome") or "incomplete").strip().lower()
            notes = str(args.get("notes") or "")
            try:
                self.state.outcome.outcome = CallOutcomeType(raw_outcome)
            except ValueError:
                had_arg_error = True
            if notes:
                self.state.outcome.notes = notes
            self.ended_by = "agent_finalized"
            ended = True
            result_str = "Call finalized. Give a brief polite closing."

        else:
            had_arg_error = True
            result_str = f"Unknown tool '{name}'."

        self.tool_calls.append(
            ToolCallTraceDTO(
                turn=self._turn_counter + 1,
                stage=stage,
                name=name,
                args=args,
                result=result_str,
                had_arg_error=had_arg_error,
                had_filler_before_tool=had_spoken_before_tool,
            )
        )
        return result_str, ended, had_arg_error

    async def finalize_if_open(self, ended_by: str) -> dict[str, Any]:
        """Run fallback outcome extractor on uncompacted transcript, apply deterministic overrides, and persist to :memory: DB."""
        assert self.state is not None
        if self.ended_by is None:
            self.ended_by = ended_by

        transcript_dump = [t.model_dump() for t in self.transcript]
        extracted: dict[str, Any] = {}
        try:
            limiter = self._limiters.get(self._extractor_llm.model)
            if limiter is not None:
                await limiter.acquire()
            resp = await self._extractor_llm.generate_text(
                system_prompt=_EXTRACTOR_PROMPT,
                messages=[
                    {"role": "user", "content": f"Transcript:\n{json.dumps(transcript_dump)}"}
                ],
                json_mode=True,
            )
            extracted = parse_json_safely(resp.text)
        except Exception as exc:
            logger.warning("Eval extractor failed: %s", exc)

        outcome_val = self.state.outcome.outcome.value
        if outcome_val == CallOutcomeType.INCOMPLETE.value and extracted.get("outcome"):
            try:
                outcome_val = CallOutcomeType(extracted["outcome"]).value
            except ValueError:
                pass

        ptp_date = self.state.outcome.promise_to_pay_date
        if ptp_date is None and extracted.get("promise_to_pay_date"):
            try:
                ptp_date = date.fromisoformat(str(extracted["promise_to_pay_date"]))
            except ValueError:
                ptp_date = None

        escalate = self.state.outcome.escalate_to_human or bool(
            extracted.get("escalate_to_human", False)
        )
        esc_reason = self.state.outcome.escalation_reason or extracted.get(
            "escalation_reason"
        )
        short_summary = (
            self.state.outcome.short_summary
            or str(extracted.get("short_summary") or "").strip()
            or self.state.outcome.notes
            or f"Call ended with outcome {outcome_val}."
        )

        await self._call_repo.finalize(
            call_session_id=self._call_session_id,
            outcome=outcome_val,
            metrics="[]",
            short_summary=short_summary,
            transcript_json=json.dumps(transcript_dump),
            extra={
                "status": CallSessionStatus.COMPLETED.value,
                "verified": self.state.outcome.verified,
                "language_used": self.state.outcome.language_used.value,
                "payment_link_sent": self.state.outcome.payment_link_sent,
                "escalate_to_human": escalate,
                "escalation_reason": esc_reason,
                "promise_to_pay_date": ptp_date,
                "notes": self.state.outcome.notes,
            },
        )
        await self._db.commit()

        return {
            "call_session_id": self._call_session_id,
            "borrower_id": self.state.borrower_id,
            "installment_id": self.state.installment_id,
            "outcome": outcome_val,
            "verified": self.state.outcome.verified,
            "language_used": self.state.outcome.language_used.value,
            "payment_link_sent": self.state.outcome.payment_link_sent,
            "escalate_to_human": escalate,
            "escalation_reason": esc_reason,
            "promise_to_pay_date": ptp_date.isoformat() if ptp_date else None,
            "short_summary": short_summary,
        }
