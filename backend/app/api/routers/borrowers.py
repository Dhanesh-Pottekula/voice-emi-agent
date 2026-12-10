from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_borrower_repo
from app.config import get_settings
from app.domain.enums import CallOutcomeType, InstallmentStatus, LanguageCode
from app.domain.exceptions import BorrowerNotFoundError
from app.domain.schemas import BorrowerSummaryDTO, CallStatsDTO, InstallmentDTO
from app.repositories.borrower_repo import BorrowerRepository

router = APIRouter(prefix="/borrowers", tags=["borrowers"])


def _to_summary(row) -> BorrowerSummaryDTO:
    borrower, loan, installment, attempts_count, latest_call = row
    return BorrowerSummaryDTO(
        borrower_id=borrower.id,
        full_name=borrower.full_name,
        phone_e164=borrower.phone_e164,
        dob=borrower.dob,
        preferred_language=LanguageCode(borrower.preferred_language),
        loan_id=loan.id,
        loan_product=loan.product_name,
        installment=InstallmentDTO(
            id=installment.id,
            loan_id=installment.loan_id,
            billing_month=installment.billing_month,
            due_date=installment.due_date,
            amount_rupees=installment.amount_inr,
            status=InstallmentStatus(installment.status),
            days_overdue=installment.days_overdue,
            payment_ref=installment.payment_ref,
            paid_at=installment.paid_at,
        ),
        call_stats=CallStatsDTO(
            attempts_this_month=attempts_count,
            last_call_outcome=(
                CallOutcomeType(latest_call.outcome) if latest_call else None
            ),
            last_call_at=latest_call.started_at if latest_call else None,
        ),
    )


@router.get("", response_model=list[BorrowerSummaryDTO])
async def list_borrowers(
    billing_month: str | None = Query(default=None),
    repo: BorrowerRepository = Depends(get_borrower_repo),
) -> list[BorrowerSummaryDTO]:
    month = billing_month or get_settings().default_billing_month
    rows = await repo.list_with_current_installment(month)
    return [_to_summary(row) for row in rows]


@router.get("/{borrower_id}", response_model=BorrowerSummaryDTO)
async def get_borrower(
    borrower_id: str,
    billing_month: str | None = Query(default=None),
    repo: BorrowerRepository = Depends(get_borrower_repo),
) -> BorrowerSummaryDTO:
    month = billing_month or get_settings().default_billing_month
    rows = await repo.list_with_current_installment(month)
    for row in rows:
        if row[0].id == borrower_id:
            return _to_summary(row)
    raise BorrowerNotFoundError(borrower_id)
