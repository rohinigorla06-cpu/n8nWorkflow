"""Time helpers. All stored datetimes are naive local time in the student's zone."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

ISO_FORMAT = "%Y-%m-%dT%H:%M:%S"


def now_local(tz: str = "Asia/Kolkata") -> datetime:
    return datetime.now(ZoneInfo(tz)).replace(tzinfo=None, microsecond=0)


def parse_dt(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None, microsecond=0)
    text = value.strip().replace("Z", "")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Invalid date/time: {value!r}. Use YYYY-MM-DDTHH:MM:SS.") from exc
    return dt.replace(tzinfo=None, microsecond=0)


def fmt_dt(value: datetime) -> str:
    return value.strftime(ISO_FORMAT)


def parse_date(value: str | date) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return date.fromisoformat(value[:10])
