from datetime import timedelta
from uuid import uuid4

from sqlalchemy import delete, desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CallSession
from app.domain.enums import CallOutcomeType, CallSessionStatus
from app.domain.time_utils import now_utc
from app.repositories.base import BaseRepository

_FINAL_SESSION_STATUSES = (
    CallSessionStatus.COMPLETED.value,
    CallSessionStatus.ABORTED.value,
)


class CallSessionRepository(BaseRepository[CallSession]):
    """Data access for voice call sessions."""

    model = CallSession

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)

    async def create_dispatched(
        self, room_name: str, borrower_id: str, installment_id: str
    ) -> CallSession:
        """Create a new call session in the dispatched state."""
        call_session = CallSession(
            id=f"CALL-{uuid4().hex[:12].upper()}",
            room_name=room_name,
            borrower_id=borrower_id,
            installment_id=installment_id,
            status=CallSessionStatus.DISPATCHED.value,
            outcome=CallOutcomeType.INCOMPLETE.value,
        )
        return await self.save(call_session)

    async def mark_active(self, call_session_id: str) -> None:
        """Transition a dispatched call session to active."""
        await self.session.execute(
            update(CallSession)
            .where(CallSession.id == call_session_id)
            .values(status=CallSessionStatus.ACTIVE.value)
        )
        await self.session.flush()

    async def mark_stale_dispatched_aborted(self, older_than_minutes: int = 2) -> int:
        """Mark orphaned dispatched sessions older than the threshold as aborted."""
        cutoff = now_utc() - timedelta(minutes=older_than_minutes)
        result = await self.session.execute(
            update(CallSession)
            .where(
                CallSession.status == CallSessionStatus.DISPATCHED.value,
                CallSession.started_at < cutoff,
            )
            .values(
                status=CallSessionStatus.ABORTED.value,
                ended_at=now_utc(),
                short_summary="Aborted stale dispatched session before worker connected.",
            )
        )
        await self.session.flush()
        return int(result.rowcount or 0)

    async def get_recent_for_installment(
        self, installment_id: str, limit: int = 3
    ) -> list[CallSession]:
        """Return recent completed or aborted call sessions for an installment."""
        stmt = (
            select(CallSession)
            .where(
                CallSession.installment_id == installment_id,
                CallSession.status.in_(_FINAL_SESSION_STATUSES),
            )
            .order_by(desc(CallSession.started_at))
            .limit(limit)
        )
        return list((await self.session.scalars(stmt)).all())

    async def finalize(
        self,
        call_session_id: str,
        outcome: str,
        metrics: str,
        short_summary: str,
        transcript_json: str,
        extra: dict | None = None,
    ) -> CallSession | None:
        """Finalize a call session with its outcome, metrics, summary, and full transcript."""
        extra_fields = extra or {}
        values: dict[str, object] = {
            "status": extra_fields.get("status", CallSessionStatus.COMPLETED.value),
            "outcome": outcome,
            "turn_metrics_json": metrics,
            "short_summary": short_summary,
            "transcript_json": transcript_json,
            "ended_at": now_utc(),
        }
        for key in (
            "verified",
            "language_used",
            "payment_link_sent",
            "escalate_to_human",
            "escalation_reason",
            "promise_to_pay_date",
            "notes",
        ):
            if key in extra_fields:
                values[key] = extra_fields[key]

        await self.session.execute(
            update(CallSession)
            .where(CallSession.id == call_session_id)
            .values(**values)
        )
        await self.session.flush()
        return await self.get_by_id(call_session_id)

    async def delete_for_installment(self, installment_id: str) -> int:
        """Delete all call sessions associated with an installment."""
        result = await self.session.execute(
            delete(CallSession).where(CallSession.installment_id == installment_id)
        )
        await self.session.flush()
        return int(result.rowcount or 0)
