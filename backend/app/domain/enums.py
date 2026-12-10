from enum import StrEnum


class InstallmentStatus(StrEnum):
    PENDING = "pending"
    OVERDUE = "overdue"
    PROCESSING = "processing"
    PAID = "paid"
    DISPUTED = "disputed"


class CallSessionStatus(StrEnum):
    DISPATCHED = "dispatched"
    ACTIVE = "active"
    COMPLETED = "completed"
    ABORTED = "aborted"


class CallOutcomeType(StrEnum):
    INCOMPLETE = "incomplete"
    WILL_PAY_ON_TIME = "will_pay_on_time"
    ALREADY_PAID = "already_paid"
    PROMISE_TO_PAY = "promise_to_pay"
    HARDSHIP = "hardship"
    DISPUTE = "dispute"
    HUMAN_REQUESTED = "human_requested"
    CALLBACK = "callback"
    WRONG_NUMBER = "wrong_number"
    FAMILY_MEMBER = "family_member"
    VERIFICATION_FAILED = "verification_failed"
    REFUSED_OR_OPT_OUT = "refused_or_opt_out"
    NO_RESPONSE = "no_response"


class LanguageCode(StrEnum):
    EN_IN = "en-IN"
    HI_IN = "hi-IN"


class EscalationReason(StrEnum):
    HARDSHIP = "hardship"
    DISPUTE = "dispute"
    EXPLICIT_REQUEST = "explicit_request"
    RECONCILIATION = "reconciliation"
