import asyncio
import logging
from typing import Any

from livekit.agents import Agent, RunContext, function_tool
from livekit.agents.llm import ChatContext, ChatMessage

from app.db.engine import AsyncSessionFactory
from app.domain.enums import CallOutcomeType, LanguageCode
from app.repositories.borrower_repo import BorrowerRepository
from app.services.livekit_gateway import LiveKitGateway
from app.voice.compactor import ContextCompactor
from app.voice.state import CallState

logger = logging.getLogger(__name__)


def _normalize_language(raw: str) -> LanguageCode | None:
    cleaned = raw.strip().lower()
    if cleaned in ("en", "en-in", "english"):
        return LanguageCode.EN_IN
    if cleaned in ("hi", "hi-in", "hindi", "हिन्दी", "हिंदी"):
        return LanguageCode.HI_IN
    return None


class BaseLumenAgent(Agent):
    """Shared base agent handling background compaction, language switching, and clean teardown."""

    def __init__(
        self,
        *,
        instructions: str,
        state: CallState,
        compactor: ContextCompactor,
        livekit_gateway: LiveKitGateway,
        chat_ctx: ChatContext | None = None,
    ) -> None:
        super().__init__(instructions=instructions, chat_ctx=chat_ctx)
        self.state = state
        self.compactor = compactor
        self.livekit_gateway = livekit_gateway

    def _build_instructions(self) -> str:
        raise NotImplementedError

    async def _emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.state.runtime.emit_event is not None:
            await self.state.runtime.emit_event(event_type, payload)

    async def on_user_turn_completed(
        self, turn_ctx: ChatContext, new_message: ChatMessage
    ) -> None:
        if self.compactor.apply_ready_compaction(turn_ctx, self.state):
            await self.update_chat_ctx(turn_ctx)
        self.compactor.maybe_schedule(turn_ctx, self.state)

    @function_tool
    async def switch_language(self, context: RunContext, language: str) -> str:
        """Switch the spoken language of the call between English ('en-IN') and Hindi ('hi-IN').

        Args:
            language: Target language code ('en-IN' or 'hi-IN').
        """
        lang_code = _normalize_language(language)
        if lang_code is None:
            return "Unsupported language. Only 'en-IN' (English) and 'hi-IN' (Hindi) are supported."

        if lang_code == self.state.current_language:
            return f"Language is already set to {lang_code.value}."

        self.livekit_gateway.apply_tts_language(context.session.tts, lang_code)

        # Update STT only if it exposes update_options with language (e.g., Sarvam); keep Deepgram nova-3 multi untouched.
        stt_plugin = context.session.stt
        if stt_plugin is not None and "sarvam" in type(stt_plugin).__module__.lower():
            update_fn = getattr(stt_plugin, "update_options", None)
            if callable(update_fn):
                try:
                    update_fn(language=lang_code.value)
                except Exception as exc:
                    logger.debug("STT language update skipped: %s", exc)

        self.state.current_language = lang_code
        self.state.outcome.language_used = lang_code

        async with AsyncSessionFactory() as db:
            repo = BorrowerRepository(db)
            await repo.update_preferred_language(self.state.borrower_id, lang_code.value)
            await db.commit()

        await self.update_instructions(self._build_instructions())
        await self._emit(
            "agent_state",
            {
                "stage": self.state.runtime.stage,
                "language": lang_code.value,
                "verified": self.state.outcome.verified,
            },
        )
        await self._emit(
            "tool_call",
            {"tool": "switch_language", "language": lang_code.value},
        )
        return (
            f"Switched language to {lang_code.value}. "
            "Continue the conversation in this language now."
        )

    async def close_and_persist(self, outcome: str, notes: str = "") -> None:
        """Record final outcome and trigger the 6-step teardown sequence."""
        try:
            outcome_enum = CallOutcomeType(outcome)
        except ValueError:
            outcome_enum = CallOutcomeType.INCOMPLETE

        self.state.outcome.outcome = outcome_enum
        if notes:
            self.state.outcome.notes = notes
        self.state.runtime.graceful_close = True

        if not self.state.runtime.closing and self.state.runtime.teardown_cb is not None:
            self.state.runtime.closing = True
            asyncio.create_task(self.state.runtime.teardown_cb())
