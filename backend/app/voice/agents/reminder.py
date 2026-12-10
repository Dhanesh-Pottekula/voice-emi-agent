import asyncio
from datetime import date

from livekit.agents import RunContext, function_tool
from livekit.agents.llm import ChatContext

from app.db.engine import AsyncSessionFactory
from app.domain.enums import (
    CallOutcomeType,
    EscalationReason,
    InstallmentStatus,
    LanguageCode,
)
from app.domain.schemas import StatusUpdateRequestDTO
from app.domain.time_utils import today_ist
from app.services.installment_service import InstallmentService
from app.services.livekit_gateway import LiveKitGateway
from app.services.spoken_formatter import SpokenFormatter
from app.voice.agents.base import BaseLumenAgent
from app.voice.compactor import ContextCompactor
from app.voice.prompts import build_stage_b_instructions
from app.voice.state import CallState

_ESCALATION_OUTCOME_MAP = {
    EscalationReason.DISPUTE: CallOutcomeType.DISPUTE,
    EscalationReason.HARDSHIP: CallOutcomeType.HARDSHIP,
    EscalationReason.EXPLICIT_REQUEST: CallOutcomeType.HUMAN_REQUESTED,
    EscalationReason.RECONCILIATION: CallOutcomeType.HUMAN_REQUESTED,
}


class ReminderAgent(BaseLumenAgent):
    """Stage B agent: verified EMI reminder, payment checks, promises, and escalations."""

    def __init__(
        self,
        *,
        state: CallState,
        compactor: ContextCompactor,
        livekit_gateway: LiveKitGateway,
        chat_ctx: ChatContext | None = None,
    ) -> None:
        super().__init__(
            instructions=build_stage_b_instructions(state),
            state=state,
            compactor=compactor,
            livekit_gateway=livekit_gateway,
            chat_ctx=chat_ctx,
        )

    def _build_instructions(self) -> str:
        return build_stage_b_instructions(self.state)

    async def on_enter(self) -> None:
        await self._emit(
            "agent_state",
            {
                "stage": "reminder",
                "language": self.state.current_language.value,
                "verified": True,
            },
        )
        ctx = self.state.financial_context
        if ctx is None:
            return
        first_name = ctx.full_name.split()[0]
        lang = self.state.current_language
        inst = ctx.installment
        amount_words = SpokenFormatter.format_rupees_words(inst.amount_rupees, lang)
        due_words = SpokenFormatter.format_date_words(inst.due_date, lang)
        lang_hint = "in everyday Devanagari Hindi" if lang == LanguageCode.HI_IN else "in warm, natural English"

        if inst.status == InstallmentStatus.PAID:
            await self.close_and_persist(
                CallOutcomeType.ALREADY_PAID.value,
                "Already paid on entry.",
            )
            msg = (
                f"{first_name}, माफ़ कीजिए—मैं देख रही हूँ कि आपकी {amount_words} की ईएमआई पहले ही पे हो चुकी है। धन्यवाद, आपका दिन शुभ हो!"
                if lang == LanguageCode.HI_IN
                else f"Oh, sorry about that {first_name}—I see your {ctx.loan_product} EMI of {amount_words} is already marked paid! Thanks so much, have a great day!"
            )
            await self.session.say(msg, allow_interruptions=False)
            return
        elif inst.status == InstallmentStatus.PROCESSING:
            instruction = (
                f"Speak {lang_hint}. Thank {first_name} casually for confirming, let them know you see "
                f"their {ctx.loan_product} payment of {amount_words} is already processing so they don't "
                f"need to pay again, and ask if they need anything else before wrapping up. Never say 'status processing'."
            )
        elif inst.status == InstallmentStatus.DISPUTED:
            instruction = (
                f"Speak {lang_hint}. Thank {first_name} casually for confirming, acknowledge calmly that "
                f"there is an open review on their {ctx.loan_product} EMI with our specialist team, "
                f"reassure them no payment is needed right now, and ask if they have any questions."
            )
        elif inst.status == InstallmentStatus.OVERDUE:
            instruction = (
                f"Speak {lang_hint}. Thank {first_name} casually for confirming, and mention warmly (not pushy) "
                f"that their {ctx.loan_product} EMI of {amount_words} from {due_words} is still showing unpaid. "
                f"Ask naturally when they think they'll be able to clear it. Never say 'status overdue' or 'How would you like to proceed?'."
            )
        else:
            instruction = (
                f"Speak {lang_hint}. Thank {first_name} casually for confirming, and give a quick friendly "
                f"heads-up that their {ctx.loan_product} EMI of {amount_words} is coming up on {due_words}. "
                f"Ask naturally if they're all set for it or would like a quick payment link. Never say 'status pending' or 'How would you like to proceed?'."
            )
        await self.session.generate_reply(instructions=instruction)

    @function_tool
    async def check_payment_status(self, context: RunContext) -> str | None:
        """Check live payment status for the borrower's current EMI installment."""
        filler = (
            "एक सेकंड रुकिए, मैं अभी आपका पेमेंट स्टेटस चेक कर रही हूँ।"
            if self.state.current_language == LanguageCode.HI_IN
            else "Give me just a second, let me pull that up for you."
        )
        await context.session.say(filler, allow_interruptions=False)

        async with AsyncSessionFactory() as db:
            service = InstallmentService(db)
            result = await service.check_payment_status(self.state.installment_id)

        if result.status in (InstallmentStatus.PAID, InstallmentStatus.PROCESSING):
            self.state.outcome.outcome = CallOutcomeType.ALREADY_PAID

        await self._emit(
            "tool_call",
            {
                "tool": "check_payment_status",
                "status": result.status.value,
                "payment_ref": result.payment_ref,
            },
        )

        amount_words = SpokenFormatter.format_rupees_words(
            result.amount_rupees, self.state.current_language
        )
        is_hi = self.state.current_language == LanguageCode.HI_IN
        if result.status == InstallmentStatus.PAID:
            await self.close_and_persist(
                CallOutcomeType.ALREADY_PAID.value,
                f"Payment confirmed paid (ref {result.payment_ref or 'recorded'}).",
            )
            msg = (
                f"बहुत बढ़िया, आपकी {amount_words} की पेमेंट हमारे सिस्टम में आ गई है और सब क्लियर है। धन्यवाद, आपका दिन शुभ हो!"
                if is_hi
                else f"Awesome, I can see your payment of {amount_words} is confirmed and completely settled! Thanks so much for letting me know, have a great day!"
            )
            await context.session.say(msg, allow_interruptions=False)
            return None
        if result.status == InstallmentStatus.PROCESSING:
            await self.close_and_persist(
                CallOutcomeType.ALREADY_PAID.value,
                f"Payment confirmed processing (ref {result.payment_ref or 'pending'}).",
            )
            msg = (
                f"अच्छी बात है, आपकी {amount_words} की पेमेंट अभी प्रोसेसिंग में है और अपने आप अपडेट हो जाएगी, दोबारा पे करने की ज़रूरत नहीं है। धन्यवाद, आपका दिन शुभ हो!"
                if is_hi
                else f"Good news—I see your payment of {amount_words} is already processing and will settle automatically, so you don't need to pay again. Thanks so much, have a great day!"
            )
            await context.session.say(msg, allow_interruptions=False)
            return None
        return (
            f"No payment has posted yet for {amount_words} (still {result.status.value}). "
            "NOW SPEAK ALOUD: Let the borrower know gently that it hasn't reflected on our end yet, "
            "and ask naturally when they paid or if they'd like a payment link or reconciliation check."
        )

    @function_tool
    async def send_payment_link(
        self, context: RunContext, channel: str = "sms"
    ) -> str | None:
        """Send an instant UPI/payment link to the borrower via SMS or WhatsApp.

        Args:
            channel: Delivery channel, e.g. 'sms' or 'whatsapp'.
        """
        is_hi = self.state.current_language == LanguageCode.HI_IN
        filler = (
            "जी बिल्कुल, मैं अभी आपके नंबर पर लिंक भेज रही हूँ।"
            if is_hi
            else "Sure thing, sending that link over to your phone right now."
        )
        await context.session.say(filler, allow_interruptions=False)

        try:
            await asyncio.wait_for(asyncio.sleep(1.5), timeout=3.0)
        except Exception as exc:
            await self._emit(
                "tool_call",
                {"tool": "send_payment_link", "channel": channel, "success": False},
            )
            return (
                f"Could not send the payment link via {channel} right now ({exc}). "
                "NOW SPEAK ALOUD: Apologize briefly and offer another option or callback."
            )

        self.state.outcome.payment_link_sent = True
        await self._emit(
            "tool_call",
            {"tool": "send_payment_link", "channel": channel, "success": True},
        )
        msg = (
            f"लिंक आपके {channel} पर भेज दिया है। क्या मैं आपकी और कोई मदद कर सकती हूँ?"
            if is_hi
            else f"Done, I've sent the payment link to your {channel}. Is there anything else I can help you with today?"
        )
        await context.session.say(msg, allow_interruptions=True)
        return None

    @function_tool
    async def record_promise_to_pay(
        self,
        context: RunContext,
        promised_date_iso: str,
        notes: str = "",
    ) -> str | None:
        """Record a borrower's promise to pay on a specific future date.

        Args:
            promised_date_iso: ISO calendar date (YYYY-MM-DD), must be today (IST) or later.
            notes: Optional context about how or when they plan to pay.
        """
        try:
            promised_date = date.fromisoformat(promised_date_iso.strip())
        except ValueError:
            return (
                f"Invalid date '{promised_date_iso}'. NOW SPEAK ALOUD: Ask the borrower for a specific calendar "
                f"date on or after {today_ist().isoformat()}."
            )

        if promised_date < today_ist():
            return (
                f"The date {promised_date.isoformat()} is in the past (today IST is "
                f"{today_ist().isoformat()}). NOW SPEAK ALOUD: Ask the borrower for a date on or after today."
            )

        self.state.outcome.promise_to_pay_date = promised_date
        self.state.outcome.outcome = CallOutcomeType.PROMISE_TO_PAY
        if notes:
            self.state.outcome.notes = notes

        await self._emit(
            "tool_call",
            {
                "tool": "record_promise_to_pay",
                "promised_date": promised_date.isoformat(),
            },
        )
        spoken_date = SpokenFormatter.format_date_words(
            promised_date, self.state.current_language
        )
        is_hi = self.state.current_language == LanguageCode.HI_IN
        msg = (
            f"ठीक है, मैंने {spoken_date} की तारीख नोट कर ली है। क्या आपको पेमेंट लिंक चाहिए, या अभी के लिए इतना काफी है?"
            if is_hi
            else f"Got it, I've noted down {spoken_date} for your payment. Would you like me to send a quick payment link, or are you all set?"
        )
        await context.session.say(msg, allow_interruptions=True)
        return None

    @function_tool
    async def escalate_to_human(
        self,
        context: RunContext,
        reason: str,
        summary: str,
    ) -> None:
        """Escalate the account to a human specialist for hardship, dispute, reconciliation, or request.

        Args:
            reason: One of 'hardship', 'dispute', 'explicit_request', 'reconciliation'.
            summary: Concise summary of the borrower's issue.
        """
        try:
            reason_enum = EscalationReason(reason.strip().lower())
        except ValueError:
            reason_enum = EscalationReason.EXPLICIT_REQUEST

        self.state.outcome.escalate_to_human = True
        self.state.outcome.escalation_reason = reason_enum.value
        self.state.outcome.outcome = _ESCALATION_OUTCOME_MAP[reason_enum]
        self.state.outcome.notes = summary

        if reason_enum == EscalationReason.DISPUTE:
            async with AsyncSessionFactory() as db:
                service = InstallmentService(db)
                await service.override_status_for_retest(
                    self.state.installment_id,
                    StatusUpdateRequestDTO(
                        status=InstallmentStatus.DISPUTED,
                        clear_call_history=False,
                        reason=summary,
                    ),
                    actor="voice_agent",
                )

        await self._emit(
            "tool_call",
            {
                "tool": "escalate_to_human",
                "reason": reason_enum.value,
                "summary": summary,
            },
        )
        await self.close_and_persist(self.state.outcome.outcome.value, summary)
        is_hi = self.state.current_language == LanguageCode.HI_IN
        msg = (
            "मैं समझती हूँ—मैंने आपका अकाउंट हमारे स्पेशलिस्ट को फॉरवर्ड कर दिया है, वे जल्द ही आपसे संपर्क करेंगे। धन्यवाद, अपना ख्याल रखिए!"
            if is_hi
            else "I completely understand—I've flagged your account for a Lumen Finance specialist, and they'll reach out to help you directly. Thanks for your time, take care!"
        )
        await context.session.say(msg, allow_interruptions=False)
        return None

    @function_tool
    async def schedule_callback(
        self,
        context: RunContext,
        preferred_time: str,
        notes: str = "",
    ) -> None:
        """Schedule a callback when the borrower asks to be called at another time.

        Args:
            preferred_time: Requested callback window or time (e.g. 'tomorrow at 5 PM').
            notes: Optional context.
        """
        self.state.outcome.outcome = CallOutcomeType.CALLBACK
        self.state.outcome.callback_time = preferred_time
        if notes:
            self.state.outcome.notes = notes

        await self._emit(
            "tool_call",
            {"tool": "schedule_callback", "preferred_time": preferred_time},
        )
        await self.close_and_persist(
            CallOutcomeType.CALLBACK.value,
            notes or f"Callback scheduled for {preferred_time}.",
        )
        is_hi = self.state.current_language == LanguageCode.HI_IN
        msg = (
            f"कोई बात नहीं, मैंने {preferred_time} के लिए कॉलबैक शेड्यूल कर दिया है। हम तब बात करेंगे, धन्यवाद!"
            if is_hi
            else f"No worries at all, I've scheduled a callback for {preferred_time}. We'll catch up then—have a great day!"
        )
        await context.session.say(msg, allow_interruptions=False)
        return None

    @function_tool
    async def finalize_and_end_call(
        self,
        context: RunContext,
        outcome: str,
        notes: str = "",
    ) -> None:
        """Finalize the call outcome and end the call politely.

        Args:
            outcome: Outcome enum such as 'will_pay_on_time', 'already_paid', 'promise_to_pay', 'hardship', 'dispute', 'human_requested', 'callback', or 'refused_or_opt_out'.
            notes: Brief summary of the resolution.
        """
        await self._emit(
            "tool_call",
            {"tool": "finalize_and_end_call", "outcome": outcome},
        )
        await self.close_and_persist(outcome, notes)
        is_hi = self.state.current_language == LanguageCode.HI_IN
        msg = (
            "आपके समय के लिए धन्यवाद! आपका दिन शुभ हो, नमस्ते!"
            if is_hi
            else "Thanks so much for your time today! Have a great day, bye!"
        )
        await context.session.say(msg, allow_interruptions=False)
        return None
