"""What Kairo does by itself at a plan's time: lights, music, the briefing, the AC.

actions (list of steps):
    {"type": "lights", "on": true, "brightness": 80, "color": "cald", "ramp_min": 10}
    {"type": "scene", "name": "seara"}
    {"type": "music", "query": "Morning Chill", "volume_from": 0.1, "volume_to": 0.4, "ramp_min": 5}
    {"type": "music_cmd", "action": "pause"}
    {"type": "say", "text": "..."}  |  {"type": "briefing"}  |  {"type": "notify", "text": "..."}
    {"type": "wait", "minutes": 10}  |  {"type": "pulse", "color": "verde", "times": 4}
    {"type": "ac", "mode": "heat", "temperature": 22}
    {"type": "if", "condition": "weekday" | "weekend" | "present" | "absent", "then": [...], "else": [...]}
"""
from __future__ import annotations

import asyncio
import math
from datetime import date, datetime, time, timedelta

from app.core import clock
from app.core.config import get_settings
from app.core.tools import ToolError

TEMPLATES = {
    "trezire": {
        "name": "Trezirea",
        "steps": [
            {"type": "lights", "on": True, "brightness": 85, "color": "răsărit", "ramp_min": 10},
            {"type": "wait", "minutes": 10},
            {"type": "music", "query": "Morning Chill", "volume_from": 0.08, "volume_to": 0.35, "ramp_min": 5},
            {"type": "wait", "minutes": 4},
            {"type": "briefing"},
        ],
    },
    "seara": {
        "name": "Seara liniștită",
        "steps": [{"type": "scene", "name": "seara"}, {"type": "music", "query": "Evening Jazz", "volume_from": 0.2, "volume_to": 0.2}],
    },
    "noapte": {
        "name": "Noapte bună",
        "steps": [{"type": "music_cmd", "action": "stop"}, {"type": "lights", "on": True, "brightness": 5, "color": "roșu"},
                  {"type": "wait", "minutes": 5}, {"type": "lights", "on": False}],
    },
}
STEP_TYPES = {"lights", "scene", "music", "music_cmd", "say", "briefing", "notify", "wait", "ac", "if", "pulse"}


# ── sun (NOAA approximation, offline) ────────────────────────────────

def sun_time(d: date, event: str = "sunrise") -> time:
    s = get_settings()
    lat, lon = s.latitude, s.longitude
    n = d.timetuple().tm_yday
    gamma = 2 * math.pi / 365 * (n - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma) - 0.006758 * math.cos(2 * gamma)
            + 0.000907 * math.sin(2 * gamma) - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(math.radians(lat)) * math.cos(decl))
                                - math.tan(math.radians(lat)) * math.tan(decl)))
    minutes_utc = 720 - 4 * (lon + (ha if event == "sunrise" else -ha)) - eqtime
    from zoneinfo import ZoneInfo
    utc = datetime.combine(d, time(0), tzinfo=ZoneInfo("UTC")) + timedelta(minutes=minutes_utc)
    return utc.astimezone(ZoneInfo(s.timezone)).time().replace(second=0, microsecond=0)


def step_label(s: dict) -> str:
    t = s["type"]
    if t == "lights":
        if s.get("on") is False:
            return "Stinge lumina"
        return f"Lumină {s.get('brightness', '')}%" + (f" în {s['ramp_min']} min" if s.get("ramp_min") else "")
    return {"scene": f"Scena {s.get('name')}", "music": f"Muzică: {s.get('query')}", "music_cmd": f"Muzică: {s.get('action')}",
            "say": f"Spune: {s.get('text', '')[:40]}", "briefing": "Briefing-ul zilei", "notify": "Mesaj",
            "wait": f"Așteaptă {s.get('minutes')} min", "ac": f"Aer {s.get('mode')}", "if": "Condiție", "pulse": "Clipește ușor lumina"}.get(t, t)


# ── runner ───────────────────────────────────────────────────────────

class Runner:
    """Executes steps. `speed` > 1 compresses waits (simulation); speed=0 skips waits entirely."""

    def __init__(self, speed: float = 1.0) -> None:
        self.speed = speed
        self.log: list[str] = []

    async def _sleep(self, minutes: float) -> None:
        if self.speed and minutes:
            await asyncio.sleep(minutes * 60 / self.speed)

    async def run_steps(self, steps: list) -> None:
        from app.integrations import music, wled
        from app.modules import home
        for s in steps:
            t = s["type"]
            self.log.append(f"{clock.now():%H:%M:%S} {step_label(s)}")
            try:
                if t == "lights":
                    if s.get("ramp_min"):
                        await wled.ramp(s["ramp_min"], round(s.get("brightness", 80) * 2.55), s.get("color", "răsărit"))
                    else:
                        await home.lights(on=s.get("on", True), brightness=s.get("brightness"), color=s.get("color"))
                elif t == "scene":
                    await home.scene(s["name"])
                elif t == "music":
                    vf, vt = s.get("volume_from"), s.get("volume_to")
                    if vf is not None:
                        await music.volume(vf)
                    r = await music.play(s["query"])
                    if not r["ok"]:
                        self.log.append("  muzica a eșuat: " + "; ".join(r["errors"]))
                    if vt is not None and vf is not None and s.get("ramp_min"):
                        steps_n = 5
                        for i in range(1, steps_n + 1):
                            await self._sleep(s["ramp_min"] / steps_n)
                            await music.volume(vf + (vt - vf) * i / steps_n)
                elif t == "music_cmd":
                    await music.command(s["action"])
                elif t == "say":
                    from app.core.notify import send, speak
                    if not speak(s["text"]):
                        send(s["text"])
                elif t == "briefing":
                    from app.scheduler.rituals import morning_briefing
                    await morning_briefing(voice=True)
                elif t == "notify":
                    from app.core.notify import send
                    send(s["text"])
                elif t == "pulse":
                    await wled.pulse(s.get("color", "verde"), times=max(1, min(10, int(s.get("times", 4)))))
                elif t == "wait":
                    await self._sleep(s["minutes"])
                elif t == "ac":
                    await home.ac(s["mode"], s.get("temperature"))
                elif t == "if":
                    ok = await self._cond(s.get("condition", ""))
                    await self.run_steps(s.get("then", []) if ok else s.get("else", []))
            except Exception as e:  # noqa: BLE001 – one failing step must not kill the routine
                self.log.append(f"  eroare: {e}")

    async def _cond(self, c: str) -> bool:
        if c == "weekday":
            return clock.today().weekday() < 5
        if c == "weekend":
            return clock.today().weekday() >= 5
        if c in ("present", "absent"):
            from app.modules.home import presence
            p = await presence()
            return bool(p) if c == "present" else p is False
        return True


def validate(steps: list) -> None:
    if not isinstance(steps, list) or not steps:
        raise ToolError("Acțiunile au nevoie de pași.")
    for s in steps:
        if s.get("type") not in STEP_TYPES:
            raise ToolError(f"Pas necunoscut: {s.get('type')}")
        if s["type"] == "if":
            validate(s.get("then") or [{"type": "wait", "minutes": 0}])


def summary(steps: list | None) -> str:
    if not steps:
        return ""
    return " · ".join(step_label(s) for s in steps if s["type"] != "wait")


async def run(steps: list, speed: float = 1.0) -> list[str]:
    r = Runner(speed)
    await r.run_steps(steps)
    return r.log
