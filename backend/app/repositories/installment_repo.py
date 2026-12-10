from datetime import date, datetime

from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.db.models import EmiInstallment, InstallmentAuditLog, Loan
from app.domain.time_utils import now_utc
from app.repositories.base import BaseRepository


class InstallmentRepository(BaseRepository[EmiInstallment]):
    """Data access for EMI installments and their audit logs."""

    model = EmiInstallment

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)

    async def get_for_borrower_month(
        self, borrower_id: str, billing_month: str
    ) -> EmiInstallment | None:
        """Fetch the active loan's installment for a borrower and billing month."""
        stmt = (
            select(EmiInstallment)
            .join(Loan, EmiInstallment.loan_id == Loan.id)
            .where(
                and_(
                    Loan.borrower_id == borrower_id,
                    Loan.is_active.is_(True),
                    EmiInstallment.billing_month == billing_month,
                )
            )
        )
        return await self.session.scalar(stmt)

    async def get_with_loan(self, installment_id: str) -> EmiInstallment | None:
        """Fetch an installment with its parent Loan eagerly loaded."""
        stmt = (
            select(EmiInstallment)
            .options(joinedload(EmiInstallment.loan))
            .where(EmiInstallment.id == installment_id)
        )
        return await self.session.scalar(stmt)

    async def update_status(
        self,
        installment_id: str,
        status: str,
        payment_ref: str | None,
        paid_at: datetime | None,
        due_date: date | None = None,
    ) -> EmiInstallment | None:
        """Update installment status, payment metadata, and optionally due_date."""
        values: dict[str, object] = {
            "status": status,
            "payment_ref": payment_ref,
            "paid_at": paid_at,
            "updated_at": now_utc(),
        }
        if due_date is not None:
            values["due_date"] = due_date

        await self.session.execute(
            update(EmiInstallment)
            .where(EmiInstallment.id == installment_id)
            .values(**values)
        )
        await self.session.flush()
        return await self.get_with_loan(installment_id)

    async def log_audit(
        self,
        installment_id: str,
        previous_status: str,
        new_status: str,
        actor: str,
        reason: str | None = None,
    ) -> InstallmentAuditLog:
        """Record an installment status transition in the audit log."""
        entry = InstallmentAuditLog(
            installment_id=installment_id,
            previous_status=previous_status,
            new_status=new_status,
            actor=actor,
            reason=reason,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry
