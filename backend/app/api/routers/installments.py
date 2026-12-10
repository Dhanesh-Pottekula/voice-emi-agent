from fastapi import APIRouter, Depends

from app.api.dependencies import get_installment_service
from app.domain.schemas import InstallmentDTO, StatusUpdateRequestDTO
from app.services.installment_service import InstallmentService

router = APIRouter(prefix="/installments", tags=["installments"])


@router.patch("/{installment_id}/status", response_model=InstallmentDTO)
async def update_installment_status(
    installment_id: str,
    req: StatusUpdateRequestDTO,
    service: InstallmentService = Depends(get_installment_service),
) -> InstallmentDTO:
    return await service.override_status_for_retest(installment_id, req)


@router.post("/{installment_id}/simulate-payment", response_model=InstallmentDTO)
async def simulate_payment(
    installment_id: str,
    service: InstallmentService = Depends(get_installment_service),
) -> InstallmentDTO:
    return await service.settle_via_mock_webhook(installment_id)
