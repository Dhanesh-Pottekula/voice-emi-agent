import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.domain.enums import (
    CallOutcomeType,
    CallSessionStatus,
    InstallmentStatus,
    LanguageCode,
)
from app.domain.exceptions import (
    BorrowerNotFoundError,
    InstallmentAlreadyPaidError,
    InstallmentNotFoundError,
)
from app.domain.schemas import (
    BorrowerIdentityDTO,
    InstallmentDTO,
    PostVerificationContextDTO,
    PriorCallSummaryDTO,
    StartCallRequestDTO,
    StartCallResponseDTO,
)
from app.repositories.borrower_repo import BorrowerRepository
from app.repositories.call_session_repo import CallSessionRepository
from app.repositories.installment_repo import InstallmentRepository
from app.services.livekit_gateway import LiveKitGateway

OUTCOMES_DIR = Path(__file__).resolve().parents[2] / "data" / "outcomes"


class CallService:
    """Orchestrates call initiation, staged context loading, and outcome persistence."""

    def __init__(
        self,
        session: AsyncSession,
        livekit_gateway: LiveKitGateway | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._livekit = livekit_gateway or LiveKitGateway(self._settings)
        self._borrower_repo = BorrowerRepository(session)
        self._installment_repo = InstallmentRepository(session)
        self._call_repo = CallSessionRepository(session)

    async def initiate_call(self, req: StartCallRequestDTO) -> StartCallResponseDTO:
        """Validate payment status, create a dispatched call session, dispatch worker, and mint JWT."""
        borrower = await self._borrower_repo.get_identity_only(req.borrower_id)
        if borrower is None:
            raise BorrowerNotFoundError(req.borrower_id)

        billing_month = req.billing_month or self._settings.default_billing_month
        installment = await self._installment_repo.get_for_borrower_month(
            req.borrower_id, billing_month
        )
        if installment is None:
            raise InstallmentNotFoundError(f"{req.borrower_id}:{billing_month}")

        if installment.status == InstallmentStatus.PAID.value:
            raise InstallmentAlreadyPaidError(
                borrower_id=borrower.id,
                installment_id=installment.id,
                billing_month=installment.billing_month,
                paid_at=installment.paid_at.isoformat() if installment.paid_at else None,
                payment_ref=installment.payment_ref,
            )

        await self._call_repo.mark_stale_dispatched_aborted(older_than_minutes=2)

        room_name = f"lumen-{borrower.id.lower()}-{uuid4().hex[:8]}"
        call_session = await self._call_repo.create_dispatched(
            room_name=room_name,
            borrower_id=borrower.id,
            installment_id=installment.id,
        )
        await self._session.commit()

        token = self._livekit.mint_browser_token(
            room_name=room_name,
            identity=f"browser-{borrower.id.lower()}",
            dispatch_metadata={
                "call_session_id": call_session.id,
                "borrower_id": borrower.id,
                "installment_id": installment.id,
            },
        )

        return StartCallResponseDTO(
            call_session_id=call_session.id,
            room_name=room_name,
            livekit_url=self._settings.livekit_url,
            token=token,
            borrower_id=borrower.id,
            installment_id=installment.id,
        )

    async def load_stage_a_identity(
        self, call_session_id: str, borrower_id: str
    ) -> BorrowerIdentityDTO:
        """Mark session active and load ONLY borrower identity (zero loan/EMI data)."""
        borrower = await self._borrower_repo.get_identity_only(borrower_id)
        if borrower is None:
            raise BorrowerNotFoundError(borrower_id)

        await self._call_repo.mark_active(call_session_id)
        await self._session.commit()

        return BorrowerIdentityDTO(
            borrower_id=borrower.id,
            full_name=borrower.full_name,
            phone_e164=borrower.phone_e164,
            dob=borrower.dob,
            preferred_language=LanguageCode(borrower.preferred_language),
        )

    async def load_stage_b_financial_context(
        self, borrower_id: str, installment_id: str
    ) -> PostVerificationContextDTO:
        """Lazy-load loan, installment, and prior call summaries after verification succeeds."""
        borrower = await self._borrower_repo.get_identity_only(borrower_id)
        if borrower is None:
            raise BorrowerNotFoundError(borrower_id)

        installment = await self._installment_repo.get_with_loan(installment_id)
        if installment is None:
            raise InstallmentNotFoundError(installment_id)

        recent_calls = await self._call_repo.get_recent_for_installment(
            installment_id, limit=3
        )
        prior_calls = [
            PriorCallSummaryDTO(
                call_session_id=c.id,
                started_at=c.started_at,
                outcome=CallOutcomeType(c.outcome),
                short_summary=c.short_summary or "",
            )
            for c in recent_calls
        ]

        return PostVerificationContextDTO(
            borrower_id=borrower.id,
            full_name=borrower.full_name,
            phone_e164=borrower.phone_e164,
            preferred_language=LanguageCode(borrower.preferred_language),
            loan_id=installment.loan.id,
            loan_product=installment.loan.product_name,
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
            prior_calls=prior_calls,
        )

    async def persist_call_outcome(
        self,
        call_session_id: str,
        room_name: str,
        outcome: str,
        metrics: str,
        transcript_json: str,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist final call outcome to SQLite and write a mirror JSON file."""
        extra_data = dict(extra or {})
        short_summary = str(extra_data.pop("short_summary", ""))

        call_session = await self._call_repo.finalize(
            call_session_id=call_session_id,
            outcome=outcome,
            metrics=metrics,
            short_summary=short_summary,
            transcript_json=transcript_json,
            extra=extra_data,
        )
        await self._session.commit()

        payload: dict[str, Any] = {
            "call_session_id": call_session_id,
            "room_name": room_name,
            "borrower_id": call_session.borrower_id if call_session else None,
            "installment_id": call_session.installment_id if call_session else None,
            "status": (
                call_session.status
                if call_session
                else CallSessionStatus.COMPLETED.value
            ),
            "outcome": outcome,
            "verified": call_session.verified if call_session else extra_data.get("verified", False),
            "language_used": (
                call_session.language_used
                if call_session
                else extra_data.get("language_used", LanguageCode.EN_IN.value)
            ),
            "payment_link_sent": (
                call_session.payment_link_sent
                if call_session
                else extra_data.get("payment_link_sent", False)
            ),
            "escalate_to_human": (
                call_session.escalate_to_human
                if call_session
                else extra_data.get("escalate_to_human", False)
            ),
            "escalation_reason": (
                call_session.escalation_reason
                if call_session
                else extra_data.get("escalation_reason")
            ),
            "promise_to_pay_date": (
                call_session.promise_to_pay_date.isoformat()
                if call_session and call_session.promise_to_pay_date
                else None
            ),
            "short_summary": short_summary,
            "started_at": (
                call_session.started_at.isoformat() if call_session else None
            ),
            "ended_at": (
                call_session.ended_at.isoformat()
                if call_session and call_session.ended_at
                else None
            ),
            "turn_metrics": json.loads(metrics) if metrics else [],
        }

        OUTCOMES_DIR.mkdir(parents=True, exist_ok=True)
        mirror_path = OUTCOMES_DIR / f"{room_name}.json"
        mirror_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
