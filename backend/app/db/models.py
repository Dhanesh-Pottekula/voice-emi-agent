from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.domain.enums import CallOutcomeType, CallSessionStatus, InstallmentStatus, LanguageCode
from app.domain.time_utils import now_utc, today_ist


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


class Borrower(Base):
    __tablename__ = "borrowers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_e164: Mapped[str] = mapped_column(String(20), nullable=False)
    dob: Mapped[date] = mapped_column(Date, nullable=False)
    preferred_language: Mapped[str] = mapped_column(
        String(10), nullable=False, default=LanguageCode.EN_IN.value
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

    loans: Mapped[list["Loan"]] = relationship(
        back_populates="borrower", cascade="all, delete-orphan"
    )
    call_sessions: Mapped[list["CallSession"]] = relationship(
        back_populates="borrower", cascade="all, delete-orphan"
    )


class Loan(Base):
    __tablename__ = "loans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    borrower_id: Mapped[str] = mapped_column(
        ForeignKey("borrowers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_name: Mapped[str] = mapped_column(String(120), nullable=False)
    principal_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    emi_amount_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

    borrower: Mapped["Borrower"] = relationship(back_populates="loans")
    installments: Mapped[list["EmiInstallment"]] = relationship(
        back_populates="loan", cascade="all, delete-orphan"
    )


class EmiInstallment(Base):
    __tablename__ = "emi_installments"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    loan_id: Mapped[str] = mapped_column(
        ForeignKey("loans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    billing_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    amount_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=InstallmentStatus.PENDING.value
    )
    payment_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )

    loan: Mapped["Loan"] = relationship(back_populates="installments")
    call_sessions: Mapped[list["CallSession"]] = relationship(
        back_populates="installment", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["InstallmentAuditLog"]] = relationship(
        back_populates="installment", cascade="all, delete-orphan"
    )

    @property
    def days_overdue(self) -> int:
        if self.status == InstallmentStatus.PAID.value:
            return 0
        return max(0, (today_ist() - self.due_date).days)


class CallSession(Base):
    __tablename__ = "call_sessions"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    room_name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    borrower_id: Mapped[str] = mapped_column(
        ForeignKey("borrowers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    installment_id: Mapped[str] = mapped_column(
        ForeignKey("emi_installments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=CallSessionStatus.DISPATCHED.value, index=True
    )
    outcome: Mapped[str] = mapped_column(
        String(32), nullable=False, default=CallOutcomeType.INCOMPLETE.value
    )
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    language_used: Mapped[str] = mapped_column(
        String(10), nullable=False, default=LanguageCode.EN_IN.value
    )
    payment_link_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalate_to_human: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalation_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    promise_to_pay_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    short_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    turn_metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    borrower: Mapped["Borrower"] = relationship(back_populates="call_sessions")
    installment: Mapped["EmiInstallment"] = relationship(back_populates="call_sessions")


class InstallmentAuditLog(Base):
    __tablename__ = "installment_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    installment_id: Mapped[str] = mapped_column(
        ForeignKey("emi_installments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_status: Mapped[str] = mapped_column(String(20), nullable=False)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

    installment: Mapped["EmiInstallment"] = relationship(back_populates="audit_logs")
