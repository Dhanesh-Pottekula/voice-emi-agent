from typing import Any


class DomainError(Exception):
    """Base domain exception mapped to structured HTTP error responses."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class BorrowerNotFoundError(DomainError):
    def __init__(self, borrower_id: str) -> None:
        super().__init__(
            code="BORROWER_NOT_FOUND",
            message=f"Borrower '{borrower_id}' was not found.",
            status_code=404,
            details={"borrower_id": borrower_id},
        )


class InstallmentNotFoundError(DomainError):
    def __init__(self, installment_id: str) -> None:
        super().__init__(
            code="INSTALLMENT_NOT_FOUND",
            message=f"Installment '{installment_id}' was not found.",
            status_code=404,
            details={"installment_id": installment_id},
        )


class CallSessionNotFoundError(DomainError):
    def __init__(self, call_session_id: str) -> None:
        super().__init__(
            code="CALL_SESSION_NOT_FOUND",
            message=f"Call session '{call_session_id}' was not found.",
            status_code=404,
            details={"call_session_id": call_session_id},
        )


class InstallmentAlreadyPaidError(DomainError):
    def __init__(
        self,
        borrower_id: str,
        installment_id: str,
        billing_month: str,
        paid_at: str | None,
        payment_ref: str | None,
    ) -> None:
        super().__init__(
            code="EMI_ALREADY_PAID",
            message=(
                f"Installment '{installment_id}' for {billing_month} is already paid."
            ),
            status_code=409,
            details={
                "borrower_id": borrower_id,
                "installment_id": installment_id,
                "billing_month": billing_month,
                "paid_at": paid_at,
                "payment_ref": payment_ref,
            },
        )


class LiveKitDispatchError(DomainError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            code="LIVEKIT_DISPATCH_FAILED",
            message=message,
            status_code=502,
            details=details,
        )
