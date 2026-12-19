"""The scheduler: one asyncio loop, 20 s tick. All state is in SQLite, so restarts lose nothing."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from app.core import clock, prefs
from app.core.db import get_db
from app.core.events import bus
from app.core.notify import nudge_text, plan_buttons, send, speak
from app.modules import actions as house
from app.modules import desk
from app.modules import plans as pl
from app.scheduler import rituals

log = logging.getLogger("kairo.scheduler")
TICK_S = 20


async def perform(action: dict) -> None:
    kind = action["type"]
    if kind == "run_actions":
        asyncio.create_task(_safe(house.run(action["steps"])))
        return
    p = action["plan"]
    tone = pl.tone()
    left = action.get("tokens_left", pl.tokens_left())
    fmt = {"title": p["title"], "time": p["time"] or "azi", "tokens": left}
    if kind == "checkin":
        send(nudge_text("checkin", tone, **fmt), buttons=plan_buttons(p["id"], left, gentle=True), kind="plan")
    elif kind in ("telegram", "telegram_soft", "insist"):
        key = kind if p["time"] else ("flex" if kind != "insist" else "insist")
        send(nudge_text(key, tone, **fmt), buttons=plan_buttons(p["id"], left), kind="plan")
        if kind == "insist" and not desk.focus_on():
            speak(nudge_text("voice", tone, **fmt))
    elif kind == "voice":
        if desk.focus_on():   # focus: no voice, the reminder goes to Telegram instead
            send(nudge_text("telegram", tone, **fmt), buttons=plan_buttons(p["id"], left), kind="plan")
        else:
            speak(nudge_text("voice", tone, **fmt))
    elif kind == "led":
        from app.integrations import wled
        desk.alert()
        asyncio.create_task(_safe(wled.pulse("portocaliu", times=4)))
    elif kind == "missed":
        send(nudge_text("missed", tone, **fmt), kind="missed")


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

    def _maybe_update(self) -> None:
        """Self-update from GitHub, only when the launcher can restart us (never in tests)."""
        import os
        import time
        if not os.environ.get("KAIRO_LAUNCHER") or not prefs.get("auto_update"):
            return
        last = getattr(self, "_last_update", None)
        if last is None:  # first check 2 minutes after start, not during boot
            self._last_update = time.monotonic() - prefs.get("update_check_min") * 60 + 120
            return
        if time.monotonic() - last < prefs.get("update_check_min") * 60:
            return
        self._last_update = time.monotonic()
        from app.modules import update
        asyncio.create_task(_safe(update.check()))

    async def tick(self, now: datetime | None = None) -> list[str]:
        now = now or clock.now()
        did = []
        self._maybe_update()
        paused = get_db().kv_get("paused_until")
        if paused and paused > clock.iso(now):
            return did
        for a in pl.due_actions(now):
            await perform(a)
            did.append(f"plan:{a['type']}:{a['plan']['id']}")
        t = rituals.ritual_times()
        away = pl.is_away(now.date())
        woke_by_routine = get_db().scalar("SELECT COUNT(*) FROM plan_events e JOIN plans p ON p.id = e.plan_id "
                                          "WHERE e.event = 'actions' AND p.title = 'Trezire' AND substr(e.ts,1,10) = ?",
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
        self._last_presence = p

    def _drain_events(self) -> None:
        while not self._events.empty():
            self._events.get_nowait()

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
