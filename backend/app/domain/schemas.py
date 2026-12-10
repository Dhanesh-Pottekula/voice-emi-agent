from datetime import date, datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    CallOutcomeType,
    CallSessionStatus,
    InstallmentStatus,
    LanguageCode,
)


class BorrowerIdentityDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    borrower_id: str
    full_name: str
    phone_e164: str
    dob: date
    preferred_language: LanguageCode


class InstallmentDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    loan_id: str
    billing_month: str
    due_date: date
    amount_rupees: int
    status: InstallmentStatus
    days_overdue: int
    payment_ref: str | None = None
    paid_at: datetime | None = None


class CallStatsDTO(BaseModel):
    attempts_this_month: int = 0
    last_call_outcome: CallOutcomeType | None = None
    last_call_at: datetime | None = None


class BorrowerSummaryDTO(BaseModel):
    borrower_id: str
    full_name: str
    phone_e164: str
    dob: date
    preferred_language: LanguageCode
    loan_id: str
    loan_product: str
    installment: InstallmentDTO
    call_stats: CallStatsDTO


class PriorCallSummaryDTO(BaseModel):
    call_session_id: str
    started_at: datetime
    outcome: CallOutcomeType
    short_summary: str


class PostVerificationContextDTO(BaseModel):
    borrower_id: str
    full_name: str
    phone_e164: str
    preferred_language: LanguageCode
    loan_id: str
    loan_product: str
    installment: InstallmentDTO
    prior_calls: list[PriorCallSummaryDTO] = Field(default_factory=list)


class StatusUpdateRequestDTO(BaseModel):
    status: InstallmentStatus
    clear_call_history: bool = False
    reason: str | None = None


class StartCallRequestDTO(BaseModel):
    borrower_id: str
    billing_month: str | None = None


class StartCallResponseDTO(BaseModel):
    call_session_id: str
    room_name: str
    livekit_url: str
    token: str
    borrower_id: str
    installment_id: str


class LatencySummaryDTO(BaseModel):
    p50_total_ms: float | None = None
    p90_total_ms: float | None = None
    avg_eou_ms: float | None = None
    avg_llm_ttft_ms: float | None = None
    avg_tts_ttfb_ms: float | None = None
    turn_count: int = 0


class CallOutcomeRecordDTO(BaseModel):
    call_session_id: str
    room_name: str
    borrower_id: str
    installment_id: str
    status: CallSessionStatus
    outcome: CallOutcomeType
    verified: bool
    language_used: LanguageCode
    promise_to_pay_date: date | None = None
    payment_link_sent: bool = False
    escalate_to_human: bool = False
    short_summary: str = ""
    started_at: datetime
    ended_at: datetime | None = None
    latency_summary: LatencySummaryDTO | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class PaymentCheckResultDTO(BaseModel):
    installment_id: str
    status: InstallmentStatus
    amount_rupees: int
    due_date: date
    payment_ref: str | None = None
    paid_at: datetime | None = None
