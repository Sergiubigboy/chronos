"""The scheduler: one asyncio loop, 20 s tick. All state is in SQLite, so restarts lose nothing."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from app.core import clock, prefs
from app.core.db import get_db
from app.core.events import bus
from app.core.notify import commitment_buttons, nudge_text, send, speak
from app.modules import commitments as cm
from app.modules import routines
from app.scheduler import rituals

log = logging.getLogger("kairo.scheduler")
TICK_S = 20


async def perform(action: dict) -> None:
    c = action["commitment"]
    tone = cm.tone()
    fmt = {"title": c["title"], "time": c["due_at"][11:16], "tokens": action.get("tokens_left", cm.tokens_left())}
    kind = action["type"]
    if kind in ("telegram", "telegram_soft", "insist"):
        send(nudge_text(kind, tone, **fmt), buttons=commitment_buttons(c["id"], cm.tokens_left()), kind="commitment")
        if kind == "insist":
            speak(nudge_text("voice", tone, **fmt))
    elif kind == "voice":
        speak(nudge_text("voice", tone, **fmt))
    elif kind == "led":
        from app.integrations import wled
        asyncio.create_task(_safe(wled.pulse("portocaliu", times=4)))
    elif kind == "missed":
        send(nudge_text("missed", tone, **fmt), kind="missed")
        for rid in routines.event_routines("commitment", event="missed", title=c["title"]):
            asyncio.create_task(_safe(routines.run_routine(rid)))


async def _safe(coro) -> None:
    try:
        await coro
    except Exception:  # noqa: BLE001
        log.exception("background task failed")


def _ritual_due(name: str, spec: str, now: datetime) -> bool:
    """spec: 'HH:MM' daily, 'SU HH:MM' weekly, '01 HH:MM' monthly (day of month)."""
    db = get_db()
    parts = spec.split()
    hhmm = parts[-1]
    if len(parts) == 2:
        p = parts[0]
        if p.isdigit():
            if now.day != int(p):
                return False
        elif ["MO", "TU", "WE", "TH", "FR", "SA", "SU"][now.weekday()] != p:
            return False
    if now.strftime("%H:%M") < hhmm:
        return False
    key = f"ritual.last.{name}"
    if db.kv_get(key) == now.date().isoformat():
        return False
    # don't fire a ritual hours late after downtime
    hh, mm = (int(x) for x in hhmm.split(":"))
    if (now - now.replace(hour=hh, minute=mm, second=0, microsecond=0)).total_seconds() > 3 * 3600:
        db.kv_set(key, now.date().isoformat())
        return False
    db.kv_set(key, now.date().isoformat())
    return True


class Scheduler:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._last_presence: bool | None = None
        self._events = bus.subscribe()

    async def tick(self, now: datetime | None = None) -> list[str]:
        now = now or clock.now()
        did = []
        paused = get_db().kv_get("paused_until")
        if paused and paused > clock.iso(now):
            return did
        for a in cm.due_actions(now):
            await perform(a)
            did.append(f"commitment:{a['type']}:{a['commitment']['id']}")
        for rid in routines.due(now):
            asyncio.create_task(_safe(routines.run_routine(rid)))
            did.append(f"routine:{rid}")
        t = rituals.ritual_times()
        away = cm.is_away(now.date())
        woke_by_routine = get_db().scalar("SELECT COUNT(*) FROM routines WHERE template='trezire' AND substr(last_run_at,1,10)=?",
                                          (now.date().isoformat(),))
        for name, fn in (("morning", rituals.morning_briefing), ("evening", rituals.evening_planning),
                         ("weekly", rituals.weekly_report), ("nightly", rituals.nightly)):
            if name != "nightly" and not prefs.get(f"ritual_{name}"):
                continue
            if _ritual_due(name, t[name], now):
                if away and name in ("morning", "evening"):
                    continue
                if name == "morning" and woke_by_routine:
                    continue  # the wake routine already gave the briefing
                asyncio.create_task(_safe(fn()))
                did.append(f"ritual:{name}")
        if prefs.get("ritual_money") and _ritual_due("money_weekly", t["money_weekly"], now):
            asyncio.create_task(_safe(rituals.money_report("last_week")))
        if prefs.get("ritual_money") and _ritual_due("money_monthly", t["money_monthly"], now):
            asyncio.create_task(_safe(rituals.money_report("last_month")))
        await self._presence()
        self._drain_events()
        return did

    async def _presence(self) -> None:
        try:
            from app.modules.home import presence
            p = await presence()
        except Exception:  # noqa: BLE001
            return
        if p is not None and self._last_presence is not None and p != self._last_presence:
            state = "arrive" if p else "leave"
            bus.publish("presence", {"state": state})
            for rid in routines.event_routines("presence", state=state):
                asyncio.create_task(_safe(routines.run_routine(rid)))
        self._last_presence = p

    def _drain_events(self) -> None:
        while not self._events.empty():
            e = self._events.get_nowait()
            if e["type"] == "commitment" and e["data"].get("state") == "done":
                c = get_db().one("SELECT title FROM commitments WHERE id = ?", (e["data"]["id"],))
                for rid in routines.event_routines("commitment", event="done", title=c["title"] if c else ""):
                    asyncio.create_task(_safe(routines.run_routine(rid)))

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("tick failed")
            await asyncio.sleep(TICK_S)

    def start(self) -> None:
        self._task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
