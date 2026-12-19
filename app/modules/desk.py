"""The desk terminal: an ESP32-S3 panel next to the Pi (round voice screen, 2.4" menu screen with touch,
three buttons, an encoder, the latching focus button, a slider, RGBW LEDs and an LD2410C presence sensor).

The panel only draws and reports. `app.desk` (the bridge on the Pi) posts every input to
POST /api/desk/input and forwards every `desk` bus event to the panel over USB. All the meaning
(what a button does, what the menu holds) lives here, so it can change without reflashing.

Messages to the panel (bus event "desk", data = one message):
  {"t":"menu","title":..,"items":[..],"sel":i,"hint":..}   {"t":"toast","text":..}
  {"t":"voice","state":"idle|listening|thinking|speaking|muted","level":0..1}
  {"t":"led","mode":"idle|listening|thinking|speaking|alert|focus|off"}   {"t":"ring","mode":"on|off|breathe"}
  {"t":"next","time":"11:05","title":..}
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.events import bus
from app.core.tools import ToolContext, ToolError, call, tool

log = logging.getLogger("kairo.desk")
PRESENCE_FRESH_S = 300      # a desk sensor that reported in the last 5 min wins over Home Assistant
TIMERS = (5, 15, 25, 45)
PAGES = (("Azi", "azi"), ("Bani", "bani"), ("Jurnal", "jurnal"), ("Tu", "tu"), ("Conversație", "chat"))
MUSIC = (("Pauză", "pause"), ("Continuă", "resume"), ("Următoarea", "next"), ("Anterioara", "previous"), ("Stop", "stop"))
ROOT = ("Azi", "Lumini", "Muzică", "Cronometru", "Ecran mare")


def _state() -> dict:
    return get_db().kv_get("desk") or {}


def _save(**kw) -> dict:
    st = {**_state(), **kw}
    get_db().kv_set("desk", st)
    return st


def out(msg: dict) -> None:
    """Send one message to the panel (through the bridge)."""
    bus.publish("desk", msg)


def focus_on() -> bool:
    return bool(_state().get("focus"))


def present() -> bool | None:
    """The desk sensor's answer, or None when no desk sensor reported recently."""
    st = _state()
    seen = st.get("seen_at")
    if seen is None or "present" not in st:
        return None
    if (clock.now() - datetime.fromisoformat(seen)).total_seconds() > PRESENCE_FRESH_S:
        return None
    return bool(st["present"])


# ── the menu ─────────────────────────────────────────────────────────

class Menu:
    """A stack of screens. Each screen is (title, [(label, action)], hint)."""

    def __init__(self) -> None:
        self.stack: list[str] = ["root"]
        self.sel = 0
        self._items: list[tuple[str, tuple]] = []

    @property
    def screen(self) -> str:
        return self.stack[-1]

    def build(self) -> tuple[str, list[tuple[str, tuple]], str]:
        s = self.screen
        if s == "root":
            return "Kairo", [(x, ("open", x)) for x in ROOT], "rotește · apasă"
        if s == "Azi":
            from app.modules import plans as pl
            items = [p for p in pl.day_view()["items"] if p["mine"] and p["state"] in ("planned", "active", "postponed")]
            rows = [(f"{p['time'] or '--:--'}  {p['title']}", ("done", p["id"])) for p in items]
            return "Azi", rows or [("Nimic de făcut", ("noop",))], "apasă = făcut"
        if s == "Lumini":
            from app.modules.home import scenes
            rows = [(n.capitalize(), ("scene", n)) for n in scenes()]
            return "Lumini", rows + [("Stinge", ("lights_off",))], "apasă = pune scena"
        if s == "Muzică":
            return "Muzică", [(lbl, ("music", a)) for lbl, a in MUSIC], ""
        if s == "Cronometru":
            st = _state().get("timer_end")
            rows = [(f"{m} minute", ("timer", m)) for m in TIMERS]
            if st:
                rows.insert(0, (f"Oprește (până la {st[11:16]})", ("timer", 0)))
            return "Cronometru", rows, ""
        if s == "Ecran mare":
            return "Ecran mare", [(lbl, ("page", key)) for lbl, key in PAGES], "ce arată ecranul mare"
        return s, [], ""

    def render(self) -> dict:
        title, items, hint = self.build()
        self._items = items
        self.sel = max(0, min(self.sel, len(items) - 1))
        return {"t": "menu", "title": title, "items": [i[0] for i in items], "sel": self.sel, "hint": hint,
                "back": len(self.stack) > 1}

    def move(self, d: int) -> None:
        if self._items:
            self.sel = (self.sel + d) % len(self._items)

    def back(self) -> None:
        if len(self.stack) > 1:
            prev = self.stack.pop()
            self.render()
            self.sel = next((i for i, (lbl, _) in enumerate(self._items) if lbl == prev), 0)
        else:
            self.sel = 0

    def action(self, i: int | None = None) -> tuple:
        if i is not None:
            self.sel = i
        self.render()
        return self._items[self.sel][1] if self._items else ("noop",)


menu = Menu()
_timer: asyncio.Task | None = None


def show() -> None:
    out(menu.render())


async def _do(action: tuple) -> str | None:
    ctx = ToolContext(channel="desk")
    kind = action[0]
    if kind == "open":
        menu.stack.append(action[1])
        menu.sel = 0
        return None
    if kind == "done":
        return (await call("plans_done", {"id": action[1]}, ctx))["message"]
    if kind == "scene":
        return (await call("home_scene", {"name": action[1]}, ctx))["message"]
    if kind == "lights_off":
        return (await call("home_lights", {"on": False}, ctx))["message"]
    if kind == "music":
        return (await call("home_music", {"action": action[1]}, ctx))["message"]
    if kind == "timer":
        return start_timer(action[1])
    if kind == "page":
        bus.publish("desk_page", {"page": action[1]})
        return None
    return None


def start_timer(minutes: int) -> str:
    global _timer
    if _timer and not _timer.done():
        _timer.cancel()
    if not minutes:
        _save(timer_end=None)
        bus.publish("desk_timer", {"end": None})
        return "Cronometru oprit."
    end = clock.now() + timedelta(minutes=minutes)
    _save(timer_end=clock.iso(end))
    bus.publish("desk_timer", {"end": clock.iso(end), "minutes": minutes})

    async def ring() -> None:
        await asyncio.sleep(minutes * 60)
        from app.core.notify import send
        _save(timer_end=None)
        bus.publish("desk_timer", {"end": None})
        out({"t": "led", "mode": "alert"})
        send(f"Au trecut cele {minutes} minute.", kind="timer", voice=not focus_on())

    _timer = asyncio.create_task(ring())
    return f"Cronometru: {minutes} minute."


# ── inputs from the panel ────────────────────────────────────────────

def _next_plan() -> dict | None:
    from app.modules import plans as pl
    mine = [p for p in pl.day_view()["items"] if p["mine"]]
    return next((p for p in mine if p["state"] == "active"), None) or \
        next((p for p in mine if p["state"] in ("postponed", "planned") and p["time"]), None) or \
        next((p for p in mine if p["state"] in ("postponed", "planned")), None)


def set_focus(on: bool) -> str:
    _save(focus=on)
    bus.publish("focus", {"on": on})
    out({"t": "ring", "mode": "on" if on else "off"})
    out({"t": "led", "mode": "focus" if on else "idle"})
    out({"t": "voice", "state": "muted" if on else "idle", "level": 0})
    return "Mod focus: nu te deranjez, scriu doar pe Telegram." if on else "Gata cu focusul, sunt aici."


def set_presence(here: bool, cm: int | None = None) -> None:
    """The scheduler notices the change through home.presence() and announces arrive/leave."""
    _save(present=here, seen_at=clock.iso(clock.now()), distance_cm=cm)


async def handle(evt: dict) -> dict:
    """One input from the panel. Returns {"message": ...} when there is something to show."""
    t = evt.get("t")
    msg: str | None = None
    try:
        if t == "hello":
            st = _state()
            out({"t": "ring", "mode": "on" if st.get("focus") else "off"})
            out({"t": "voice", "state": "muted" if st.get("focus") else "idle", "level": 0})
            out({"t": "led", "mode": "focus" if st.get("focus") else "idle"})
            if evt.get("focus") is not None and bool(evt["focus"]) != bool(st.get("focus")):
                msg = set_focus(bool(evt["focus"]))   # the latching button is the truth after a restart
        elif t == "btn":
            i, long = int(evt.get("id", 0)), evt.get("ev") == "long"
            if i == 1:
                bus.publish("voice_cmd", {"cmd": "stop" if long else "start"})
            elif i == 2:
                if long:
                    menu.stack, menu.sel = ["root", "Azi"], 0
                else:
                    p = _next_plan()
                    msg = (await call("plans_done", {"id": p["id"]}, ToolContext(channel="desk")))["message"] if p \
                        else "Nimic de bifat acum."
            elif i == 3:
                if long:
                    menu.stack, menu.sel = ["root"], 0
                else:
                    p = _next_plan()
                    msg = (await call("plans_postpone", {"id": p["id"], "until": "+30m"},
                                      ToolContext(channel="desk")))["message"] if p else "Nimic de amânat."
        elif t == "enc":
            menu.move(int(evt.get("d", 0)))
        elif t == "enc_btn":
            if evt.get("ev") == "long":
                menu.back()
            else:
                msg = await _do(menu.action())
        elif t == "tap":
            if evt.get("back"):
                menu.back()
            else:
                msg = await _do(menu.action(int(evt.get("i", 0))))
        elif t == "focus":
            msg = set_focus(bool(evt.get("on")))
        elif t == "presence":
            set_presence(bool(evt.get("here")), evt.get("cm"))
            return {"ok": True}
        elif t == "slider":
            _save(slider=float(evt.get("v", 0)))
            return {"ok": True}
    except ToolError as e:
        msg = str(e)
    except Exception as e:  # noqa: BLE001 – a button must never break the desk
        log.exception("desk input %s", evt)
        msg = f"N-a mers: {e}"
    show()
    if msg:
        out({"t": "toast", "text": msg})
    p = _next_plan()
    out({"t": "next", "time": (p or {}).get("time") or "", "title": (p or {}).get("title") or ""})
    return {"ok": True, "message": msg}


def voice_state(state: str, level: float = 0.0) -> None:
    """From the voice process: drives the round screen, the LEDs and the big screen."""
    if focus_on() and state == "idle":
        state = "muted"
    out({"t": "voice", "state": state, "level": round(max(0.0, min(1.0, level)), 2)})
    if state != "speaking" or level == 0:   # level updates move only the ring, not the LED mode
        out({"t": "led", "mode": {"muted": "focus"}.get(state, state)})
    bus.publish("voice_state", {"state": state, "level": level})


def alert() -> None:
    """The LED step of the escalation ladder."""
    out({"t": "led", "mode": "alert"})


@tool("desk_status", "Terminalul de pe birou: ești la birou, mod focus, cronometru.", fast=True)
def status() -> dict:
    st = _state()
    p = present()
    where = "ești la birou" if p else ("nu ești la birou" if p is False else "senzorul de la birou nu răspunde")
    t = st.get("timer_end")
    return {"present": p, "focus": bool(st.get("focus")), "timer_end": t,
            "message": f"{where.capitalize()}, focus {'pornit' if st.get('focus') else 'oprit'}"
                       + (f", cronometru până la {t[11:16]}." if t else ".")}


@tool("desk_timer", "Pornește un cronometru pe birou (minute; 0 = oprește).", {"minutes": {"type": "integer"}},
      required=["minutes"], fast=True)
async def timer_tool(minutes: int) -> dict:
    return {"message": start_timer(int(minutes))}


@tool("desk_focus", "Mod focus pe birou: Kairo nu vorbește neîntrebat, scrie doar pe Telegram.", {"on": {"type": "boolean"}},
      required=["on"], fast=True)
def focus_tool(on: bool) -> dict:
    return {"message": set_focus(bool(on))}
