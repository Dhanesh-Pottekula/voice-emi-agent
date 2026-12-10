import json

from fastapi import APIRouter, Depends

from app.api.dependencies import get_call_repo, get_call_service
from app.domain.enums import CallOutcomeType, CallSessionStatus, LanguageCode
from app.domain.exceptions import CallSessionNotFoundError
from app.domain.schemas import (
    CallOutcomeRecordDTO,
    LatencySummaryDTO,
    StartCallRequestDTO,
    StartCallResponseDTO,
)
from app.repositories.call_session_repo import CallSessionRepository
from app.services.call_service import CallService

router = APIRouter(prefix="/calls", tags=["calls"])


def _compute_latency_summary(turn_metrics_json: str) -> LatencySummaryDTO | None:
    try:
        turns = json.loads(turn_metrics_json or "[]")
    except json.JSONDecodeError:
        return None
    if not turns:
        return None

    totals = sorted(t["total_ms"] for t in turns if t.get("total_ms") is not None)
    eou_vals = [t["eou_ms"] for t in turns if t.get("eou_ms") is not None]
    llm_vals = [t["llm_ttft_ms"] for t in turns if t.get("llm_ttft_ms") is not None]
    tts_vals = [t["tts_ttfb_ms"] for t in turns if t.get("tts_ttfb_ms") is not None]

    def _percentile(sorted_vals: list[float], pct: float) -> float | None:
        if not sorted_vals:
            return None
        idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
        return round(sorted_vals[idx], 1)

    return LatencySummaryDTO(
        p50_total_ms=_percentile(totals, 50),
        p90_total_ms=_percentile(totals, 90),
        avg_eou_ms=round(sum(eou_vals) / len(eou_vals), 1) if eou_vals else None,
        avg_llm_ttft_ms=round(sum(llm_vals) / len(llm_vals), 1) if llm_vals else None,
        avg_tts_ttfb_ms=round(sum(tts_vals) / len(tts_vals), 1) if tts_vals else None,
        turn_count=len(turns),
    )


@router.post("/start", response_model=StartCallResponseDTO)
async def start_call(
    req: StartCallRequestDTO,
    service: CallService = Depends(get_call_service),
) -> StartCallResponseDTO:
    return await service.initiate_call(req)


@router.get("/{call_session_id}", response_model=CallOutcomeRecordDTO)
async def get_call_outcome(
    call_session_id: str,
    repo: CallSessionRepository = Depends(get_call_repo),
) -> CallOutcomeRecordDTO:
    cs = await repo.get_by_id(call_session_id)
    if cs is None:
        raise CallSessionNotFoundError(call_session_id)

    return CallOutcomeRecordDTO(
        call_session_id=cs.id,
        room_name=cs.room_name,
        borrower_id=cs.borrower_id,
        installment_id=cs.installment_id,
        status=CallSessionStatus(cs.status),
        outcome=CallOutcomeType(cs.outcome),
        verified=cs.verified,
        language_used=LanguageCode(cs.language_used),
        promise_to_pay_date=cs.promise_to_pay_date,
        payment_link_sent=cs.payment_link_sent,
        escalate_to_human=cs.escalate_to_human,
        short_summary=cs.short_summary or "",
        started_at=cs.started_at,
        ended_at=cs.ended_at,
        latency_summary=_compute_latency_summary(cs.turn_metrics_json),
        extra={
            "escalation_reason": cs.escalation_reason,
            "notes": cs.notes,
        },
    )
