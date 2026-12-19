"""Time helpers. Everything in Fog Mode is timezone-aware and in IST (UTC+05:30, no DST)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")


def now_ist() -> datetime:
    return datetime.now(IST).replace(microsecond=0)


def parse_dt(value: str | datetime) -> datetime:
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def fmt_dt(dt: datetime) -> str:
    return dt.astimezone(IST).isoformat(timespec="seconds")


def parse_day(value: str | date) -> date:
    return value if isinstance(value, date) else date.fromisoformat(value)


def combine(day: str | date, hhmm: str, day_offset: int = 0) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime.combine(parse_day(day), time(h, m), tzinfo=IST) + timedelta(days=day_offset)


def minutes_between(start: datetime, end: datetime) -> float:
    """Minutes from start to end (negative if end is earlier)."""
    return (end - start).total_seconds() / 60.0


def add_minutes(dt: datetime, minutes: float) -> datetime:
    return dt + timedelta(minutes=minutes)


def hhmm(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%H:%M")
