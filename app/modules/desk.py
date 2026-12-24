"""The desk terminal: an ESP32-S3 panel next to the Pi (round voice screen, 2.4" landscape menu screen with
touch, three soft-key buttons, an encoder, the latching sleep button, a slider, RGBW LEDs and an LD2410C
presence sensor).

The panel only draws and reports. `app.desk` (the bridge on the Pi) posts every input to
POST /api/desk/input and forwards every `desk` bus event to the panel over USB. All the meaning
(what a button does, what the menu holds) lives here, so it can change without reflashing.

The three buttons are soft keys: their labels sit at the bottom of the menu screen and change with
the screen. The left one is almost always "Vorbește".

Messages to the panel (bus event "desk", data = one message):
  {"t":"menu","title":..,"items":[..],"sel":i,"keys":[l,c,r],"card":{"k","t","s"}|null,"back":bool,"slider":..}
  {"t":"toast","text":..}        {"t":"sleep","on":bool}
  {"t":"voice","state":"idle|listening|thinking|speaking|sleep","level":0..1}
  {"t":"led","mode":"idle|listening|thinking|speaking|alert|sleep|off"}   {"t":"ring","mode":"on|off|breathe"}
  {"t":"next","time":"11:05","title":..,"min":minutes until it or -1}   {"t":"timer","left":s,"total":s}
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.events import bus
from app.core.tasks import spawn
from app.core.tools import ToolContext, ToolError, call, tool

log = logging.getLogger("kairo.desk")
PRESENCE_FRESH_S = 300      # a desk sensor that reported in the last 5 min wins over Home Assistant
CONFIRM_S = 5               # reboot / power off need a second press within this window
SLIDE_S = 0.35              # slider debounce for lights and speaker
TIMERS = (5, 15, 25, 45)
PAGES = (("Azi", "azi"), ("Bani", "bani"), ("Jurnal", "jurnal"), ("Tu", "tu"), ("Conversație", "chat"))
MUSIC = (("Pauză", "pause"), ("Continuă", "resume"), ("Următoarea", "next"), ("Anterioara", "previous"), ("Stop", "stop"))
ROOT = ("Azi", "Lumini", "Muzică", "Cronometru", "Ecran mare", "Sistem")
SYSTEM = {
    "restart_kairo": ("Repornește Kairo", ["sudo", "-n", "systemctl", "restart", "kairo-core"], "Repornesc Kairo…"),
    "reboot": ("Repornește Pi-ul", ["sudo", "-n", "systemctl", "reboot"], "Repornesc Pi-ul…"),
    "poweroff": ("Oprește Pi-ul", ["sudo", "-n", "systemctl", "poweroff"], "Opresc Pi-ul. Scoate-l din priză după 10 s."),
}
TALK = ("Vorbește", ("talk",))
NONE = ("", ("noop",))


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
    """Sleep mode (the latching metal button). Kept as "focus" in storage and on the bus."""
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


def _open_plans() -> list[dict]:
    from app.modules import plans as pl
    return [p for p in pl.day_view()["items"] if p["mine"] and p["state"] in ("planned", "active", "postponed")]


def _next_plan() -> dict | None:
    mine = _open_plans()
    return next((p for p in mine if p["state"] == "active"), None) or \
        next((p for p in mine if p["time"]), None) or (mine[0] if mine else None)


def _minutes_until(p: dict | None) -> int:
    if not p or not p.get("at"):
        return -1
    return max(0, int((datetime.fromisoformat(p["at"]) - clock.now()).total_seconds() // 60))


def _card(p: dict | None) -> dict:
    if not p:
        return {"k": "", "t": "Liber", "s": "nimic planificat"}
    k = "acum" if p["state"] == "active" else (p.get("time") or "azi")
    n = p.get("postponed_count") or 0
    s = f"amânat de {n} ori" if n > 1 else ("amânat o dată" if n == 1 else (p.get("actions") or ""))
    return {"k": k, "t": p["title"], "s": s}


# ── the menu ─────────────────────────────────────────────────────────

class Menu:
    """A stack of screens. Each screen has rows (label, action), three soft keys and maybe a card."""

    def __init__(self) -> None:
        self.stack: list[str] = ["home"]
        self.sel = 0
        self._items: list[tuple[str, tuple]] = []
        self._keys: list[tuple[str, tuple]] = [TALK, NONE, NONE]
        self.armed: tuple[str, float] | None = None     # (system action, when) waiting for the second press

    @property
    def screen(self) -> str:
        return self.stack[-1]

    def home(self) -> None:
        self.stack, self.sel, self.armed = ["home"], 0, None

    def _selected(self) -> tuple | None:
        return self._items[self.sel][1] if self._items and 0 <= self.sel < len(self._items) else None

    def build(self) -> dict:
        s = self.screen
        card = None
        slider = "kairo"
        keys = [TALK, NONE, NONE]
        if s == "home":
            p = _next_plan()
            card = _card(p)
            rows = [(x, ("open", x)) for x in ROOT]
            if p:
                keys = [TALK, ("Făcut", ("done", p["id"])), ("Amână", ("postpone", p["id"]))]
            return {"title": "Kairo", "rows": rows, "keys": keys, "card": card, "slider": slider}
        if s == "Azi":
            rows = [(f"{p['time'] or '--:--'}  {p['title']}", ("plan", p["id"])) for p in _open_plans()]
            if rows:
                keys = [TALK, ("Făcut", ("done_sel",)), ("Amână", ("postpone_sel",))]
            return {"title": "Azi", "rows": rows or [("Nimic de făcut azi", ("noop",))], "keys": keys,
                    "card": None, "slider": slider}
        if s == "Lumini":
            from app.modules.home import scenes
            rows = [(n.capitalize(), ("scene", n)) for n in scenes()]
            return {"title": "Lumini", "rows": rows, "card": None, "slider": "lights",
                    "keys": [TALK, ("Stinge", ("lights", False)), ("Aprinde", ("lights", True))]}
        if s == "Muzică":
            paused = bool(_state().get("music_paused"))
            return {"title": "Muzică", "rows": [(lbl, ("music", a)) for lbl, a in MUSIC], "card": None,
                    "slider": "speaker",
                    "keys": [("Înapoi", ("music", "previous")),
                             ("Pornește", ("music", "resume")) if paused else ("Pauză", ("music", "pause")),
                             ("Înainte", ("music", "next"))]}
        if s == "Cronometru":
            end = _state().get("timer_end")
            rows = [(f"{m} minute", ("timer", m)) for m in TIMERS]
            keys = [TALK, ("+5 min", ("timer_add", 5)), ("Stop", ("timer", 0)) if end else NONE]
            title = f"Cronometru · {end[11:16]}" if end else "Cronometru"
            return {"title": title, "rows": rows, "keys": keys, "card": None, "slider": slider}
        if s == "Ecran mare":
            return {"title": "Ecran mare", "rows": [(lbl, ("page", key)) for lbl, key in PAGES], "keys": keys,
                    "card": None, "slider": slider}
        if s == "Sistem":
            armed = self._armed_action()
            rows = [("Apasă iar ca să confirmi" if armed == k else lbl, ("system", k)) for k, (lbl, _, _) in SYSTEM.items()]
            keys = [TALK, ("Repornește", ("system", "reboot")), ("Oprește", ("system", "poweroff"))]
            return {"title": "Sistem", "rows": rows, "keys": keys, "card": None, "slider": slider}
        return {"title": s, "rows": [], "keys": keys, "card": None, "slider": slider}

    def _armed_action(self) -> str | None:
        if self.armed and time.monotonic() - self.armed[1] <= CONFIRM_S:
            return self.armed[0]
        return None

    def render(self) -> dict:
        b = self.build()
        self._items, self._keys = b["rows"], b["keys"]
        self.sel = max(0, min(self.sel, len(self._items) - 1))
        return {"t": "menu", "title": b["title"], "items": [i[0] for i in self._items], "sel": self.sel,
                "keys": [k[0] for k in self._keys], "card": b["card"], "back": len(self.stack) > 1,
                "slider": b["slider"]}

    def move(self, d: int) -> None:
        if self._items:
            self.sel = (self.sel + d) % len(self._items)

    def back(self) -> None:
        self.armed = None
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
        return self._selected() or ("noop",)

    def key(self, i: int) -> tuple:
        self.render()
        return self._keys[i][1] if 0 <= i < len(self._keys) else ("noop",)

    def slider(self) -> str:
        return self.build()["slider"]


menu = Menu()
_timer: asyncio.Task | None = None
_slide: dict = {"v": None, "task": None}


def show() -> None:
    out(menu.render())


async def _system(key: str) -> str:
    """Second press within CONFIRM_S runs it; the first only arms it."""
    if menu._armed_action() != key:
        menu.armed = (key, time.monotonic())
        return f"{SYSTEM[key][0]}? Apasă încă o dată."
    menu.armed = None
    _, cmd, msg = SYSTEM[key]

    async def run() -> None:
        await asyncio.sleep(1.5)    # let the answer reach the panel first
        try:
            p = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.PIPE)
            _, err = await p.communicate()
            if p.returncode:
                log.error("%s failed: %s", cmd, err.decode(errors="replace").strip())
                out({"t": "toast", "text": "N-am voie să fac asta (sudoers)."})
        except OSError as e:
            log.error("%s: %s", cmd, e)
    spawn(run())
    return msg


async def _do(action: tuple) -> str | None:
    ctx = ToolContext(channel="desk")
    kind = action[0]
    if kind == "open":
        menu.stack.append(action[1])
        menu.sel = 0
        return None
    if kind == "talk":
        bus.publish("voice_cmd", {"cmd": "start"})
        return None
    if kind in ("done", "plan"):
        return (await call("plans_done", {"id": action[1]}, ctx))["message"]
    if kind == "postpone":
        return (await call("plans_postpone", {"id": action[1], "until": "+30m"}, ctx))["message"]
    if kind in ("done_sel", "postpone_sel"):
        sel = menu._selected()
        if not sel or sel[0] != "plan":
            return "Alege un plan din listă."
        return await _do(("done" if kind == "done_sel" else "postpone", sel[1]))
    if kind == "scene":
        return (await call("home_scene", {"name": action[1]}, ctx))["message"]
    if kind == "lights":
        return (await call("home_lights", {"on": action[1]}, ctx))["message"]
    if kind == "music":
        msg = (await call("home_music", {"action": action[1]}, ctx))["message"]
        if action[1] in ("pause", "resume", "stop"):
            _save(music_paused=action[1] != "resume")
        return msg
    if kind == "timer":
        return start_timer(action[1])
    if kind == "timer_add":
        end = _state().get("timer_end")
        left = (datetime.fromisoformat(end) - clock.now()).total_seconds() / 60 if end else 0
        return start_timer(max(1, round(left)) + action[1] if left > 0 else action[1])
    if kind == "page":
        bus.publish("desk_page", {"page": action[1]})
        return None
    if kind == "system":
        return await _system(action[1])
    return None


def start_timer(minutes: int) -> str:
    global _timer
    if _timer and not _timer.done():
        _timer.cancel()
    if not minutes:
        _save(timer_end=None, timer_total=None)
        bus.publish("desk_timer", {"end": None})
        out({"t": "timer", "left": 0, "total": 0})
        return "Cronometru oprit."
    end = clock.now() + timedelta(minutes=minutes)
    _save(timer_end=clock.iso(end), timer_total=minutes * 60)
    bus.publish("desk_timer", {"end": clock.iso(end), "minutes": minutes})
    out({"t": "timer", "left": minutes * 60, "total": minutes * 60})
    _timer = spawn(_ring(minutes * 60, minutes))
    return f"Cronometru: {minutes} minute."


async def _ring(wait_s: float, minutes: int) -> None:
    await asyncio.sleep(max(0, wait_s))
    from app.core.notify import send
    _save(timer_end=None, timer_total=None)
    bus.publish("desk_timer", {"end": None})
    out({"t": "timer", "left": 0, "total": 0})
    out({"t": "led", "mode": "alert"})
    from app.modules import rules
    rules.fire("timer")
    send("A trecut minutul." if minutes == 1 else f"Au trecut cele {minutes} minute.", kind="timer", voice=not focus_on())


def resume_timer() -> None:
    """After a restart (Kairo updates itself) a running timer goes on; one that ended meanwhile rings now."""
    global _timer
    st = _state()
    end = st.get("timer_end")
    if end:
        left = (datetime.fromisoformat(end) - clock.now()).total_seconds()
        if left < -3600:
            _save(timer_end=None, timer_total=None)
            return
        _timer = spawn(_ring(left, round((st.get("timer_total") or 60) / 60)))


async def _slide_apply(kind: str) -> None:
    await asyncio.sleep(SLIDE_S)
    v = _slide["v"]
    ctx = ToolContext(channel="desk")
    try:
        if kind == "lights":
            await call("home_lights", {"on": v > 0.02, "brightness": round(v * 100)}, ctx)
        elif kind == "speaker":
            await call("home_volume", {"level": round(v * 100)}, ctx)
    except Exception as e:  # noqa: BLE001
        log.warning("slider %s: %s", kind, e)


def _slider(v: float) -> dict:
    """Kairo's own volume is set by the bridge on the Pi; lights and speaker go through Home tools."""
    v = max(0.0, min(1.0, v))
    _save(slider=v)
    kind = menu.slider()
    if kind == "kairo":
        return {"ok": True, "volume": v}
    _slide["v"] = v
    task = _slide.get("task")
    if not task or task.done():
        _slide["task"] = spawn(_slide_apply(kind))
    return {"ok": True}


# ── inputs from the panel ────────────────────────────────────────────

def set_focus(on: bool) -> str:
    """Sleep: screens and LEDs off, Kairo quiet (no wake word, no speaking), Telegram only. The Pi stays on."""
    _save(focus=on)
    bus.publish("focus", {"on": on})
    out({"t": "sleep", "on": on})
    out({"t": "ring", "mode": "off" if on else "on"})
    out({"t": "led", "mode": "sleep" if on else "idle"})
    out({"t": "voice", "state": "sleep" if on else "idle", "level": 0})
    if on:
        menu.home()
    return "Somn: nu te deranjez, scriu doar pe Telegram." if on else "Bună. Sunt aici."


def set_presence(here: bool, cm: int | None = None) -> None:
    """The scheduler notices the change through home.presence() and announces arrive/leave."""
    _save(present=here, seen_at=clock.iso(clock.now()), distance_cm=cm)


def _send_next() -> None:
    p = _next_plan()
    out({"t": "next", "time": (p or {}).get("time") or "", "title": (p or {}).get("title") or "",
         "min": _minutes_until(p)})


async def handle(evt: dict) -> dict:
    """One input from the panel. Returns {"message": ...} when there is something to show."""
    t = evt.get("t")
    msg: str | None = None
    try:
        if t == "hello":
            st = _state()
            asleep = bool(st.get("focus"))
            if evt.get("focus") is not None and bool(evt["focus"]) != asleep:
                msg = set_focus(bool(evt["focus"]))   # the latching button is the truth after a restart
            else:
                out({"t": "sleep", "on": asleep})
                out({"t": "ring", "mode": "off" if asleep else "on"})
                out({"t": "voice", "state": "sleep" if asleep else "idle", "level": 0})
                out({"t": "led", "mode": "sleep" if asleep else "idle"})
            end = st.get("timer_end")
            left = int((datetime.fromisoformat(end) - clock.now()).total_seconds()) if end else 0
            out({"t": "timer", "left": max(0, left), "total": st.get("timer_total") or max(0, left)})
        elif t == "btn":
            i, long = int(evt.get("id", 0)), evt.get("ev") == "long"
            if long:
                if i == 1:
                    bus.publish("voice_cmd", {"cmd": "stop"})
                else:
                    menu.home()
            else:
                msg = await _do(menu.key(i - 1))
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
            elif evt.get("key") is not None:
                msg = await _do(menu.key(int(evt["key"])))
            else:
                was = menu.sel
                act = menu.action(int(evt.get("i", 0)))
                if act[0] != "plan" or menu.sel == was:   # a touch picks a plan; the second one marks it done
                    msg = await _do(act)
        elif t in ("focus", "sleep"):
            msg = set_focus(bool(evt.get("on")))
        elif t == "presence":
            set_presence(bool(evt.get("here")), evt.get("cm"))
            return {"ok": True}
        elif t == "slider":
            return _slider(float(evt.get("v", 0)))
    except ToolError as e:
        msg = str(e)
    except Exception as e:  # noqa: BLE001 – a button must never break the desk
        log.exception("desk input %s", evt)
        msg = f"N-a mers: {e}"
    show()
    if msg:
        out({"t": "toast", "text": msg})
    _send_next()
    return {"ok": True, "message": msg}


def voice_state(state: str, level: float = 0.0) -> None:
    """From the voice process: drives the round screen, the LEDs and the big screen."""
    if focus_on() and state in ("idle", "muted"):
        state = "sleep"
    out({"t": "voice", "state": state, "level": round(max(0.0, min(1.0, level)), 2)})
    if state != "speaking" or level == 0:   # level updates move only the ring, not the LED mode
        out({"t": "led", "mode": state})
    bus.publish("voice_state", {"state": state, "level": level})


def alert() -> None:
    """The LED step of the escalation ladder."""
    out({"t": "led", "mode": "alert"})


@tool("desk_status", "Terminalul de pe birou: ești la birou, modul somn, cronometru.", fast=True)
def status() -> dict:
    st = _state()
    p = present()
    where = "ești la birou" if p else ("nu ești la birou" if p is False else "senzorul de la birou nu răspunde")
    t = st.get("timer_end")
    return {"present": p, "focus": bool(st.get("focus")), "timer_end": t,
            "message": f"{where.capitalize()}, somn {'pornit' if st.get('focus') else 'oprit'}"
                       + (f", cronometru până la {t[11:16]}." if t else ".")}


@tool("desk_timer", "Pornește un cronometru pe birou (minute; 0 = oprește).", {"minutes": {"type": "integer"}},
      required=["minutes"], fast=True)
async def timer_tool(minutes: int) -> dict:
    return {"message": start_timer(int(minutes))}


@tool("desk_focus", "Modul somn al biroului (butonul metalic): ecranele și LED-urile se sting, Kairo nu vorbește "
      "neîntrebat, scrie doar pe Telegram.", {"on": {"type": "boolean"}}, required=["on"], fast=True)
def focus_tool(on: bool) -> dict:
    return {"message": set_focus(bool(on))}
