"""Injectable clock so the scheduler and state machines are testable."""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.config import get_settings

_offset: timedelta | None = None
_frozen: datetime | None = None


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def _demo_offset() -> timedelta:
    """KAIRO_FAKE_NOW=2026-12-17T10:00 shifts the clock (demos and screenshots only)."""
    raw = os.environ.get("KAIRO_FAKE_NOW")
    if not raw:
        return timedelta(0)
    return datetime.fromisoformat(raw) - datetime.now(tz()).replace(tzinfo=None)


def now() -> datetime:
    """Naive local time (Europe/Bucharest by default)."""
    if _frozen is not None:
        return _frozen
    global _offset
    if _offset is None:
        _offset = _demo_offset()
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
