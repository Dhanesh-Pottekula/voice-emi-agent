from datetime import date

from app.domain.enums import LanguageCode
from app.domain.schemas import PriorCallSummaryDTO

_MONTHS_EN = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

_MONTHS_HI = (
    "",
    "जनवरी",
    "फ़रवरी",
    "मार्च",
    "अप्रैल",
    "मई",
    "जून",
    "जुलाई",
    "अगस्त",
    "सितंबर",
    "अक्टूबर",
    "नवंबर",
    "दिसंबर",
)


class SpokenFormatter:
    """Formats amounts, dates, phone numbers, and prior calls for natural TTS output."""

    @staticmethod
    def format_rupees_words(amount: int, language: LanguageCode) -> str:
        """Format an integer rupee amount into natural spoken Indian currency."""
        formatted = f"{amount:,}"
        if language == LanguageCode.HI_IN:
            return f"{formatted} रुपये"
        return f"{formatted} rupees"

    @staticmethod
    def format_date_words(d: date, language: LanguageCode) -> str:
        """Format a calendar date into natural spoken form."""
        if language == LanguageCode.HI_IN:
            return f"{d.day} {_MONTHS_HI[d.month]} {d.year}"
        return f"{d.day} {_MONTHS_EN[d.month]} {d.year}"

    @staticmethod
    def mask_phone(phone_e164: str) -> str:
        """Return a masked phone string revealing only the last 4 digits."""
        digits = "".join(ch for ch in phone_e164 if ch.isdigit())
        last4 = digits[-4:] if len(digits) >= 4 else digits
        return f"ending in {last4}"

    @staticmethod
    def format_prior_calls(calls: list[PriorCallSummaryDTO]) -> str:
        """Format up to 3 prior calls into a compact <= 100-token summary."""
        if not calls:
            return "None."
        lines: list[str] = []
        for c in calls[:3]:
            summary = (c.short_summary or "").strip()
            if len(summary) > 90:
                summary = summary[:87] + "..."
            lines.append(f"- {c.started_at.date().isoformat()} ({c.outcome.value}): {summary}")
        text = "\n".join(lines)
        return text[:380]
