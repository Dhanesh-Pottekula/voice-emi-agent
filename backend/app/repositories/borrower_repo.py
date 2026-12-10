from sqlalchemy import and_, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Borrower, CallSession, EmiInstallment, Loan
from app.domain.enums import CallSessionStatus
from app.repositories.base import BaseRepository

_COUNTED_SESSION_STATUSES = (
    CallSessionStatus.ACTIVE.value,
    CallSessionStatus.COMPLETED.value,
    CallSessionStatus.ABORTED.value,
)


class BorrowerRepository(BaseRepository[Borrower]):
    """Data access for borrowers and their current-month installment summaries."""

    model = Borrower

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)

    async def list_with_current_installment(
        self, billing_month: str
    ) -> list[tuple[Borrower, Loan, EmiInstallment, int, CallSession | None]]:
        """Return borrowers with their active loan, installment, attempt count, and latest completed call."""
        stmt = (
            select(Borrower, Loan, EmiInstallment)
            .join(Loan, and_(Loan.borrower_id == Borrower.id, Loan.is_active.is_(True)))
            .join(
                EmiInstallment,
                and_(
                    EmiInstallment.loan_id == Loan.id,
                    EmiInstallment.billing_month == billing_month,
                ),
            )
            .order_by(Borrower.id.asc())
        )
        rows = (await self.session.execute(stmt)).all()
        if not rows:
            return []

        installment_ids = [inst.id for _, _, inst in rows]

        counts_stmt = (
            select(CallSession.installment_id, func.count(CallSession.id))
            .where(
                CallSession.installment_id.in_(installment_ids),
                CallSession.status.in_(_COUNTED_SESSION_STATUSES),
            )
            .group_by(CallSession.installment_id)
        )
        counts_map: dict[str, int] = dict((await self.session.execute(counts_stmt)).all())

        completed_stmt = (
            select(CallSession)
            .where(
                CallSession.installment_id.in_(installment_ids),
                CallSession.status == CallSessionStatus.COMPLETED.value,
            )
            .order_by(desc(CallSession.started_at))
        )
        latest_map: dict[str, CallSession] = {}
        for cs in (await self.session.scalars(completed_stmt)).all():
            if cs.installment_id not in latest_map:
                latest_map[cs.installment_id] = cs

        return [
            (
                borrower,
                loan,
                installment,
                counts_map.get(installment.id, 0),
                latest_map.get(installment.id),
            )
            for borrower, loan, installment in rows
        ]

    async def get_identity_only(self, borrower_id: str) -> Borrower | None:
        """Fetch only the Borrower identity record (used for Stage A zero-disclosure)."""
        return await self.get_by_id(borrower_id)

    async def update_preferred_language(self, borrower_id: str, language: str) -> None:
        """Persist the borrower's preferred language."""
        await self.session.execute(
            update(Borrower)
            .where(Borrower.id == borrower_id)
            .values(preferred_language=language)
        )
        await self.session.flush()
