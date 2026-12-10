import asyncio
import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
load_dotenv(Path(__file__).resolve().parents[3] / ".env")

from livekit.agents import (
    AgentSession,
    AutoSubscribe,
    JobContext,
    JobExecutorType,
    JobProcess,
    RoomInputOptions,
    WorkerOptions,
    cli,
)
from livekit.plugins import deepgram, sarvam

from app.config import get_settings
from app.db.engine import AsyncSessionFactory
from app.domain.enums import CallOutcomeType, CallSessionStatus, LanguageCode
from app.services.call_service import CallService
from app.services.livekit_gateway import LiveKitGateway
from app.services.llm_client import BaseTextLLMClient, build_text_llm, parse_json_safely
from app.voice.agents.verification import VerificationAgent
from app.voice.compactor import ContextCompactor
from app.voice.llm_factory import build_voice_llm
from app.voice.state import CallState

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

_EXTRACTOR_PROMPT = """Extract a structured JSON summary of this EMI reminder voice call from the transcript.
Return ONLY valid JSON with keys:
- "outcome": one of ["incomplete", "will_pay_on_time", "already_paid", "promise_to_pay", "hardship", "dispute", "human_requested", "callback", "wrong_number", "family_member", "verification_failed", "refused_or_opt_out", "no_response"]
- "short_summary": 1-2 sentence factual summary
- "promise_to_pay_date": "YYYY-MM-DD" or null
- "escalate_to_human": boolean
- "escalation_reason": "hardship" | "dispute" | "explicit_request" | "reconciliation" | null
"""


def _extract_item_text(item: Any) -> str:
    text = getattr(item, "text_content", None)
    if callable(text):
        text = text()
    if text is not None:
        return str(text)
    content = getattr(item, "content", "")
    if isinstance(content, list):
        return " ".join(str(c) for c in content)
    return str(content)


async def _extract_outcome_with_llm(
    extractor_client: BaseTextLLMClient,
    history_dict: dict[str, Any],
    state: CallState,
) -> dict[str, Any]:
    """Run post-call structured extraction over full session.history with deterministic overrides."""
    extracted: dict[str, Any] = {}
    try:
        response = await extractor_client.generate_text(
            system_prompt=_EXTRACTOR_PROMPT,
            messages=[
                {"role": "user", "content": f"Transcript JSON:\n{json.dumps(history_dict)}"}
            ],
            json_mode=True,
        )
        extracted = parse_json_safely(response.text)
    except Exception as exc:
        logger.warning("Post-call LLM extraction failed, using deterministic state: %s", exc)

    # Deterministic overrides from CallState always win over LLM extraction
    outcome_val = state.outcome.outcome.value
    if outcome_val == CallOutcomeType.INCOMPLETE.value and extracted.get("outcome"):
        try:
            outcome_val = CallOutcomeType(extracted["outcome"]).value
        except ValueError:
            pass

    promise_date = state.outcome.promise_to_pay_date
    if promise_date is None and extracted.get("promise_to_pay_date"):
        try:
            promise_date = date.fromisoformat(str(extracted["promise_to_pay_date"]))
        except ValueError:
            promise_date = None

    escalate = state.outcome.escalate_to_human or bool(
        extracted.get("escalate_to_human", False)
    )
    escalation_reason = state.outcome.escalation_reason or extracted.get(
        "escalation_reason"
    )
    short_summary = (
        state.outcome.short_summary
        or str(extracted.get("short_summary") or "").strip()
        or state.outcome.notes
        or f"Call ended with outcome {outcome_val}."
    )

    return {
        "status": CallSessionStatus.COMPLETED.value,
        "outcome": outcome_val,
        "verified": state.outcome.verified,
        "language_used": state.outcome.language_used.value,
        "payment_link_sent": state.outcome.payment_link_sent,
        "escalate_to_human": escalate,
        "escalation_reason": escalation_reason,
        "promise_to_pay_date": promise_date,
        "short_summary": short_summary,
        "notes": state.outcome.notes,
    }


def prewarm_process(proc: JobProcess) -> None:
    """No local VAD or turn-detector models loaded; Deepgram Flux handles turn detection in the cloud."""
    pass


async def entrypoint(ctx: JobContext) -> None:
    """LiveKit voice worker entrypoint for Lumen Finance EMI reminder calls."""
    settings = get_settings()

    metadata = json.loads(ctx.job.metadata or "{}")
    call_session_id = metadata["call_session_id"]
    borrower_id = metadata["borrower_id"]
    installment_id = metadata["installment_id"]

    livekit_gateway = LiveKitGateway(settings)

    async def _load_identity():
        async with AsyncSessionFactory() as db:
            call_service = CallService(db, livekit_gateway=livekit_gateway, settings=settings)
            return await call_service.load_stage_a_identity(
                call_session_id, borrower_id
            )

    # Overlap WebRTC room connection and Stage A identity DB load
    _, identity = await asyncio.gather(
        ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY),
        _load_identity(),
    )

    state = CallState(
        call_session_id=call_session_id,
        room_name=ctx.room.name,
        borrower_id=borrower_id,
        installment_id=installment_id,
        borrower_identity=identity,
        current_language=identity.preferred_language,
    )

    compactor_llm = build_text_llm("compactor", settings)
    extractor_llm = build_text_llm("extractor", settings)
    compactor = ContextCompactor(
        llm_client=compactor_llm,
        trigger_items=20,
        hot_tail_items=4,
    )

    async def emit_event(event_type: str, payload: dict[str, Any]) -> None:
        try:
            body = json.dumps({"type": event_type, "data": payload}).encode("utf-8")
            await ctx.room.local_participant.publish_data(
                body, reliable=True, topic="call_events"
            )
        except Exception as exc:
            logger.debug("DataChannel emit '%s' skipped: %s", event_type, exc)

    state.runtime.emit_event = emit_event

    logger.info(
        "Voice worker using provider=%s model=%s",
        settings.voice_llm_provider,
        settings.voice_llm_model,
    )
    llm = build_voice_llm(settings)
    stt = deepgram.STTv2(
        model="flux-general-multi",
        eager_eot_threshold=0.4,
        eot_threshold=0.7,
        eot_timeout_ms=2500,
        api_key=settings.deepgram_api_key,
    )
    tts = sarvam.TTS(
        target_language_code=identity.preferred_language.value,
        speaker="ritu",
        api_key=settings.sarvam_api_key,
    )

    session = AgentSession(
        vad=None,
        stt=stt,
        llm=llm,
        tts=tts,
        turn_detection="stt",
        min_endpointing_delay=0.0,
        min_interruption_words=1,
        preemptive_generation=True,
        user_away_timeout=45.0,
        allow_interruptions=True,
    )

    latest_turn: dict[str, Any] = {}

    @session.on("metrics_collected")
    def _on_metrics_collected(ev: Any) -> None:
        metrics = getattr(ev, "metrics", ev)
        m_type = type(metrics).__name__.lower()
        if "eou" in m_type:
            val = getattr(metrics, "end_of_utterance_delay", None)
            if val is not None:
                latest_turn["eou_ms"] = round(float(val) * 1000, 1)
        elif "llm" in m_type:
            ttft = getattr(metrics, "ttft", None)
            if ttft is not None:
                latest_turn["llm_ttft_ms"] = round(float(ttft) * 1000, 1)
            cached = getattr(metrics, "cached_tokens", None)
            if cached is not None:
                latest_turn["cached_tokens"] = int(cached)
        elif "tts" in m_type:
            ttfb = getattr(metrics, "ttfb", None)
            if ttfb is not None:
                latest_turn["tts_ttfb_ms"] = round(float(ttfb) * 1000, 1)

    @session.on("conversation_item_added")
    def _on_conversation_item_added(ev: Any) -> None:
        item = getattr(ev, "item", ev)
        if getattr(item, "type", "") != "message":
            return
        role = getattr(item, "role", "assistant")
        text = _extract_item_text(item).strip()
        if not text:
            return

        asyncio.create_task(
            emit_event("transcript", {"role": role, "text": text})
        )

        if role == "assistant" and latest_turn:
            eou_ms = latest_turn.get("eou_ms")
            llm_ms = latest_turn.get("llm_ttft_ms")
            tts_ms = latest_turn.get("tts_ttfb_ms")
            parts = [v for v in (eou_ms, llm_ms, tts_ms) if v is not None]
            turn_entry = {
                "eou_ms": eou_ms,
                "llm_ttft_ms": llm_ms,
                "tts_ttfb_ms": tts_ms,
                "total_ms": round(sum(parts), 1) if parts else None,
                "cached_tokens": latest_turn.get("cached_tokens", 0),
            }
            latest_turn.clear()
            state.runtime.turn_metrics.append(turn_entry)
            asyncio.create_task(emit_event("turn_metrics", turn_entry))

    @session.on("user_state_changed")
    def _on_user_state_changed(ev: Any) -> None:
        if getattr(ev, "new_state", None) != "away" or state.runtime.closing:
            return
        state.runtime.user_away_prompts += 1
        if state.runtime.user_away_prompts == 1:
            msg = (
                "Politely ask in Hindi (Devanagari) if the caller is still on the line."
                if state.current_language == LanguageCode.HI_IN
                else "Politely ask if the caller is still there."
            )
            asyncio.create_task(session.generate_reply(instructions=msg))
        else:
            state.outcome.outcome = CallOutcomeType.NO_RESPONSE
            state.runtime.graceful_close = True
            if not state.runtime.closing:
                state.runtime.closing = True
                asyncio.create_task(teardown_call())

    async def teardown_call() -> None:
        """6-Step Teardown Sequence: playout -> cancel compactor -> persist -> publish -> close -> delete room."""
        state.runtime.closing = True

        # 1. Wait for goodbye playout on graceful close
        if state.runtime.graceful_close:
            await asyncio.sleep(6.0)

        # 2. Cancel background compaction
        compactor.cancel()

        # 3. Extract & persist outcome + full uncompacted transcript_json
        persisted_payload: dict[str, Any] | None = None
        if not state.runtime.outcome_persisted:
            state.runtime.outcome_persisted = True
            history_dict = session.history.to_dict()
            extra = await _extract_outcome_with_llm(
                extractor_client=extractor_llm,
                history_dict=history_dict,
                state=state,
            )
            outcome_str = extra.pop("outcome")
            async with AsyncSessionFactory() as db:
                call_service = CallService(
                    db, livekit_gateway=livekit_gateway, settings=settings
                )
                persisted_payload = await call_service.persist_call_outcome(
                    call_session_id=state.call_session_id,
                    room_name=state.room_name,
                    outcome=outcome_str,
                    metrics=json.dumps(state.runtime.turn_metrics),
                    transcript_json=json.dumps(history_dict),
                    extra=extra,
                )

        # 4. Publish call_outcome via DataChannel (best-effort)
        if persisted_payload is not None:
            await emit_event("call_outcome", persisted_payload)

        # 5. Close AgentSession (closes STT WebSocket & TTS stream)
        try:
            await session.aclose()
        except Exception as exc:
            logger.debug("session.aclose() error: %s", exc)

        # 6. Delete LiveKit room safely
        await livekit_gateway.delete_room_safe(state.room_name)

    state.runtime.teardown_cb = teardown_call
    ctx.add_shutdown_callback(teardown_call)

    initial_agent = VerificationAgent(
        state=state,
        compactor=compactor,
        livekit_gateway=livekit_gateway,
    )
    try:
        await session.start(
            room=ctx.room,
            agent=initial_agent,
            room_input_options=RoomInputOptions(close_on_disconnect=True),
        )
    except Exception as exc:
        logger.exception(
            "Voice worker entrypoint failed for call_session=%s room=%s",
            call_session_id,
            ctx.room.name,
        )
        try:
            async with AsyncSessionFactory() as db:
                call_service = CallService(
                    db, livekit_gateway=livekit_gateway, settings=settings
                )
                await call_service.persist_call_outcome(
                    call_session_id=call_session_id,
                    room_name=ctx.room.name,
                    outcome=CallOutcomeType.INCOMPLETE.value,
                    metrics="[]",
                    transcript_json="[]",
                    extra={
                        "status": CallSessionStatus.ABORTED.value,
                        "short_summary": f"Worker error: {exc}",
                        "notes": f"Worker error: {exc}",
                    },
                )
        except Exception:
            logger.exception("Failed to persist worker error to DB for %s", call_session_id)
        raise


if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm_process,
            agent_name="lumen-emi-agent",
            job_executor_type=JobExecutorType.THREAD,
        )
    )
