from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    """Return the current timezone-aware datetime in Asia/Kolkata (IST)."""
    return datetime.now(IST)


def today_ist() -> date:
    """Return the current calendar date in Asia/Kolkata (IST)."""
    return now_ist().date()


def now_utc() -> datetime:
    """Return the current timezone-aware datetime in UTC."""
    return datetime.now(timezone.utc)
