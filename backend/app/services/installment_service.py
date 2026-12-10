from datetime import timedelta
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import InstallmentStatus
from app.domain.exceptions import InstallmentNotFoundError
from app.domain.schemas import (
    InstallmentDTO,
    PaymentCheckResultDTO,
    StatusUpdateRequestDTO,
)
from app.domain.time_utils import now_utc, today_ist
from app.repositories.call_session_repo import CallSessionRepository
from app.repositories.installment_repo import InstallmentRepository


class InstallmentService:
    """Business logic for EMI installment status checks, overrides, and mock settlement."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._installment_repo = InstallmentRepository(session)
        self._call_repo = CallSessionRepository(session)

    @staticmethod
    def _to_dto(inst) -> InstallmentDTO:
        return InstallmentDTO(
            id=inst.id,
            loan_id=inst.loan_id,
            billing_month=inst.billing_month,
            due_date=inst.due_date,
            amount_rupees=inst.amount_inr,
            status=InstallmentStatus(inst.status),
            days_overdue=inst.days_overdue,
            payment_ref=inst.payment_ref,
            paid_at=inst.paid_at,
        )

    async def check_payment_status(self, installment_id: str) -> PaymentCheckResultDTO:
        """Return live payment status for an installment."""
        inst = await self._installment_repo.get_with_loan(installment_id)
        if inst is None:
            raise InstallmentNotFoundError(installment_id)
        return PaymentCheckResultDTO(
            installment_id=inst.id,
            status=InstallmentStatus(inst.status),
            amount_rupees=inst.amount_inr,
            due_date=inst.due_date,
            payment_ref=inst.payment_ref,
            paid_at=inst.paid_at,
        )

    async def override_status_for_retest(
        self,
        installment_id: str,
        req: StatusUpdateRequestDTO,
        actor: str = "browser_tester",
    ) -> InstallmentDTO:
        """Override installment status for QA/retesting, normalizing due_date and audit logs."""
        inst = await self._installment_repo.get_with_loan(installment_id)
        if inst is None:
            raise InstallmentNotFoundError(installment_id)

        previous_status = inst.status
        new_status = req.status.value
        ist_today = today_ist()

        due_date = inst.due_date
        if req.status == InstallmentStatus.OVERDUE:
            due_date = ist_today - timedelta(days=5)
        elif req.status == InstallmentStatus.PENDING:
            due_date = ist_today + timedelta(days=5)

        if req.status == InstallmentStatus.PAID:
            payment_ref = inst.payment_ref or f"UTR{uuid4().hex[:12].upper()}"
            paid_at = inst.paid_at or now_utc()
        else:
            payment_ref = None
            paid_at = None

        updated = await self._installment_repo.update_status(
            installment_id=installment_id,
            status=new_status,
            payment_ref=payment_ref,
            paid_at=paid_at,
            due_date=due_date,
        )
        await self._installment_repo.log_audit(
            installment_id=installment_id,
            previous_status=previous_status,
            new_status=new_status,
            actor=actor,
            reason=req.reason or "Manual status override",
        )
        if req.clear_call_history:
            await self._call_repo.delete_for_installment(installment_id)

        await self._session.commit()
        return self._to_dto(updated)

    async def settle_via_mock_webhook(self, installment_id: str) -> InstallmentDTO:
        """Simulate an instant UPI/bank payment settlement webhook."""
        inst = await self._installment_repo.get_with_loan(installment_id)
        if inst is None:
            raise InstallmentNotFoundError(installment_id)

        previous_status = inst.status
        payment_ref = f"UTR{uuid4().hex[:12].upper()}"
        paid_at = now_utc()

        updated = await self._installment_repo.update_status(
            installment_id=installment_id,
            status=InstallmentStatus.PAID.value,
            payment_ref=payment_ref,
            paid_at=paid_at,
        )
        await self._installment_repo.log_audit(
            installment_id=installment_id,
            previous_status=previous_status,
            new_status=InstallmentStatus.PAID.value,
            actor="mock_webhook",
            reason="Simulated payment webhook settlement",
        )
        await self._session.commit()
        return self._to_dto(updated)
