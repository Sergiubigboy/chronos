"""Injectable clock so the scheduler and state machines are testable."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings

_offset = timedelta(0)
_frozen: datetime | None = None


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def now() -> datetime:
    """Naive local time (Europe/Bucharest by default)."""
    if _frozen is not None:
        return _frozen
    return datetime.now(tz()).replace(tzinfo=None) + _offset


def today() -> date:
    return now().date()


def logical_day(dt: datetime | None = None, cutoff_hour: int = 5) -> date:
    """A day ends at 05:00: writing at 01:30 still belongs to yesterday."""
    dt = dt or now()
    return (dt - timedelta(hours=cutoff_hour)).date()


def freeze(dt: datetime | None) -> None:
    global _frozen
    _frozen = dt


def advance(delta: timedelta) -> None:
    global _frozen
    if _frozen is None:
        _frozen = now()
    _frozen = _frozen + delta


def iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()
