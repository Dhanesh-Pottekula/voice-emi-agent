import json
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Borrower,
    CallSession,
    EmiInstallment,
    InstallmentAuditLog,
    Loan,
)
from app.domain.time_utils import now_utc, today_ist

SEED_FILE = Path(__file__).resolve().parents[2] / "data" / "seed_borrowers.json"


async def seed_database(session: AsyncSession, force_reset: bool = False) -> None:
    """Populate the database with initial borrowers, loans, installments, and prior calls."""
    if force_reset:
        await session.execute(delete(InstallmentAuditLog))
        await session.execute(delete(CallSession))
        await session.execute(delete(EmiInstallment))
        await session.execute(delete(Loan))
        await session.execute(delete(Borrower))
        await session.commit()
    else:
        existing_count = await session.scalar(select(func.count()).select_from(Borrower))
        if existing_count and existing_count > 0:
            return

    records = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    ist_today = today_ist()
    utc_now = now_utc()

    for entry in records:
        b_data = entry["borrower"]
        borrower = Borrower(
            id=b_data["id"],
            full_name=b_data["full_name"],
            phone_e164=b_data["phone_e164"],
            dob=date.fromisoformat(b_data["dob"]),
            preferred_language=b_data["preferred_language"],
        )
        session.add(borrower)

        l_data = entry["loan"]
        loan = Loan(
            id=l_data["id"],
            borrower_id=borrower.id,
            product_name=l_data["product_name"],
            principal_inr=l_data["principal_inr"],
            emi_amount_inr=l_data["emi_amount_inr"],
            is_active=True,
        )
        session.add(loan)

        i_data = entry["installment"]
        due_date = ist_today + timedelta(days=i_data["due_offset_days"])
        paid_hours_ago = i_data.get("paid_hours_ago")
        paid_at = (
            utc_now - timedelta(hours=paid_hours_ago)
            if paid_hours_ago is not None
            else None
        )
        installment = EmiInstallment(
            id=i_data["id"],
            loan_id=loan.id,
            billing_month=i_data["billing_month"],
            amount_inr=i_data["amount_inr"],
            due_date=due_date,
            status=i_data["status"],
            payment_ref=i_data.get("payment_ref"),
            paid_at=paid_at,
        )
        session.add(installment)

        for c_data in entry.get("prior_calls", []):
            started_at = utc_now - timedelta(hours=c_data.get("started_hours_ago", 24))
            promise_offset = c_data.get("promise_offset_days")
            promise_date = (
                ist_today + timedelta(days=promise_offset)
                if promise_offset is not None
                else None
            )
            call_session = CallSession(
                id=c_data["id"],
                room_name=c_data["room_name"],
                borrower_id=borrower.id,
                installment_id=installment.id,
                status=c_data["status"],
                outcome=c_data["outcome"],
                verified=c_data["verified"],
                language_used=c_data["language_used"],
                payment_link_sent=c_data["payment_link_sent"],
                escalate_to_human=c_data["escalate_to_human"],
                promise_to_pay_date=promise_date,
                short_summary=c_data.get("short_summary"),
                started_at=started_at,
                ended_at=started_at + timedelta(minutes=2),
            )
            session.add(call_session)

    await session.commit()
