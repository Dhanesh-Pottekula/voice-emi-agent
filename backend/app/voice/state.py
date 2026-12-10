from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.domain.enums import CallOutcomeType, LanguageCode
from app.domain.schemas import BorrowerIdentityDTO, PostVerificationContextDTO

EventEmitter = Callable[[str, dict[str, Any]], Awaitable[None]]
TeardownCallback = Callable[[], Awaitable[None]]


@dataclass
class CallOutcome:
    """Deterministic and extracted call outcome fields."""

    outcome: CallOutcomeType = CallOutcomeType.INCOMPLETE
    verified: bool = False
    language_used: LanguageCode = LanguageCode.EN_IN
    payment_link_sent: bool = False
    escalate_to_human: bool = False
    escalation_reason: str | None = None
    promise_to_pay_date: date | None = None
    callback_time: str | None = None
    short_summary: str = ""
    notes: str = ""


@dataclass
class CallRuntime:
    """Mutable runtime state for the active voice session."""

    stage: str = "verification"
    verification_attempts: int = 0
    compacted_call_progress: str | None = None
    turn_metrics: list[dict[str, Any]] = field(default_factory=list)
    outcome_persisted: bool = False
    closing: bool = False
    graceful_close: bool = False
    user_away_prompts: int = 0
    emit_event: EventEmitter | None = None
    teardown_cb: TeardownCallback | None = None


@dataclass
class CallState:
    """Top-level session state shared across Stage A and Stage B agents."""

    call_session_id: str
    room_name: str
    borrower_id: str
    installment_id: str
    borrower_identity: BorrowerIdentityDTO
    current_language: LanguageCode
    financial_context: PostVerificationContextDTO | None = None
    outcome: CallOutcome = field(default_factory=CallOutcome)
    runtime: CallRuntime = field(default_factory=CallRuntime)

    def __post_init__(self) -> None:
        self.outcome.language_used = self.current_language
