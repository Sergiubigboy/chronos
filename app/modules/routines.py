"""Routines: flows created by conversation ("mâine mă trezesc la 7, fă-mi trezirea obișnuită").

trigger_json:
    {"type": "time", "at": "07:00", "days": "daily" | "weekdays" | "weekly:MO,WE" | "once:2026-12-18"}
    {"type": "sun", "event": "sunrise" | "sunset", "offset_min": -15, "days": "daily"}
    {"type": "presence", "state": "arrive" | "leave"}
    {"type": "commitment", "event": "done" | "missed", "title_contains": "sală"}
    {"type": "message", "contains": "noapte bună"}
steps_json (list):
    {"type": "lights", "on": true, "brightness": 80, "color": "cald", "ramp_min": 10}
    {"type": "scene", "name": "seara"}
    {"type": "music", "query": "Morning Chill", "volume_from": 0.1, "volume_to": 0.4, "ramp_min": 5}
    {"type": "music_cmd", "action": "pause"}
    {"type": "say", "text": "..."}  |  {"type": "briefing"}
    {"type": "notify", "text": "..."}
    {"type": "wait", "minutes": 10}
    {"type": "ac", "mode": "heat", "temperature": 22}
    {"type": "if", "condition": "weekday" | "weekend" | "present" | "absent", "then": [...], "else": [...]}
"""
from __future__ import annotations

import asyncio
import json
import math
from datetime import date, datetime, time, timedelta

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_db
from app.core.events import bus
from app.core.tools import ToolContext, ToolError, tool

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
STEP_TYPES = {"lights", "scene", "music", "music_cmd", "say", "briefing", "notify", "wait", "ac", "if"}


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


# ── schedule ─────────────────────────────────────────────────────────

def _day_ok(days: str, d: date) -> bool:
    if not days or days == "daily":
        return True
    if days == "weekdays":
        return d.weekday() < 5
    if days == "weekend":
        return d.weekday() >= 5
    if days.startswith("weekly:"):
        return ["MO", "TU", "WE", "TH", "FR", "SA", "SU"][d.weekday()] in days[7:].split(",")
    if days.startswith("once:"):
        return d.isoformat() == days[5:]
    return True


def next_run(trigger: dict, after: datetime) -> datetime | None:
    if trigger.get("type") not in ("time", "sun"):
        return None
    for k in range(0, 400):
        d = after.date() + timedelta(days=k)
        if not _day_ok(trigger.get("days", "daily"), d):
            continue
        if trigger["type"] == "time":
            hh, mm = (int(x) for x in trigger["at"].split(":"))
            at = datetime.combine(d, time(hh, mm))
        else:
            at = datetime.combine(d, sun_time(d, trigger.get("event", "sunrise"))) + timedelta(minutes=trigger.get("offset_min", 0))
        if at > after:
            return at
        if trigger.get("days", "").startswith("once:") and k > 0:
            return None
    return None


def _validate_steps(steps: list) -> None:
    if not isinstance(steps, list) or not steps:
        raise ToolError("Rutina are nevoie de pași.")
    for s in steps:
        if s.get("type") not in STEP_TYPES:
            raise ToolError(f"Pas necunoscut: {s.get('type')}")
        if s["type"] == "if":
            _validate_steps(s.get("then") or [{"type": "wait", "minutes": 0}])


def _save(name: str, trigger: dict, steps: list, template: str | None = None, one_shot: bool = False) -> int:
    _validate_steps(steps)
    nxt = next_run(trigger, clock.now())
    return get_db().insert("routines", {"name": name, "trigger_json": json.dumps(trigger, ensure_ascii=False),
                                        "steps_json": json.dumps(steps, ensure_ascii=False), "template": template,
                                        "one_shot": int(one_shot), "next_at": clock.iso(nxt) if nxt else None})


def _out(r: dict) -> dict:
    r = dict(r)
    r["trigger"] = json.loads(r.pop("trigger_json"))
    r["steps"] = json.loads(r.pop("steps_json"))
    return r


# ── tools ────────────────────────────────────────────────────────────

@tool("routines_wake", "Trezirea: rutina obișnuită (LED-uri care cresc încet, muzică, briefing) la o oră. "
      "Ex: mâine la 7 → at='07:00', when='mâine'.",
      {"at": {"type": "string", "description": "HH:MM"}, "when": {"type": "string", "description": "mâine | azi | daily | weekdays | YYYY-MM-DD"},
       "light_minutes": {"type": "integer"}, "playlist": {"type": "string"}}, required=["at"], fast=True)
def wake(at: str, when: str = "mâine", light_minutes: int | None = None, playlist: str | None = None,
         ctx: ToolContext | None = None) -> dict:
    db = get_db()
    tpl = json.loads(json.dumps(db.kv_get("routines.template.trezire") or TEMPLATES["trezire"]))
    steps = tpl["steps"]
    for s in steps:
        if light_minutes and s["type"] == "lights":
            s["ramp_min"] = light_minutes
        if light_minutes and s["type"] == "wait" and steps.index(s) == 1:
            s["minutes"] = light_minutes
        if playlist and s["type"] == "music":
            s["query"] = playlist
    w = (when or "mâine").lower()
    today = clock.today()
    if w in ("maine", "mâine"):
        days = f"once:{(today + timedelta(days=1)).isoformat()}"
    elif w in ("azi", "astazi", "astăzi"):
        days = f"once:{today.isoformat()}"
    elif w in ("daily", "zilnic", "weekdays", "weekend") or w.startswith("weekly:"):
        days = {"zilnic": "daily"}.get(w, w)
    else:
        date.fromisoformat(w)
        days = f"once:{w}"
    hh, mm = (int(x) for x in at.replace(".", ":").split(":"))
    # light starts so that it is fully on at the wake time
    ramp = next((s["ramp_min"] for s in steps if s["type"] == "lights"), 0)
    start = (datetime.combine(today, time(hh, mm)) - timedelta(minutes=ramp)).strftime("%H:%M")
    if days.startswith("once:"):
        db.run("UPDATE routines SET enabled = 0 WHERE template = 'trezire' AND one_shot = 1 AND trigger_json LIKE ?",
               (f'%{days}%',))
    rid = _save(f"Trezire {at}", {"type": "time", "at": start, "days": days, "wake_at": f"{hh:02d}:{mm:02d}"}, steps,
                template="trezire", one_shot=days.startswith("once:"))
    r = db.one("SELECT next_at FROM routines WHERE id = ?", (rid,))
    when_txt = {"once": f"pe {days[5:]}"}.get(days.split(":")[0], days)
    return {"message": f"Trezirea e setată {when_txt.replace('pe ' + (today + timedelta(days=1)).isoformat(), 'mâine')} la "
                       f"{hh:02d}:{mm:02d}: lumina pornește de la {start}, apoi muzica și briefing-ul.",
            "id": rid, "next_at": r["next_at"]}


@tool("routines_create", "Creează o rutină din declanșator + pași (vezi formatele). Pentru trezire folosește routines_wake.",
      {"name": {"type": "string"}, "trigger": {"type": "object"}, "steps": {"type": "array", "items": {"type": "object"}},
       "template": {"type": "string", "description": "trezire | seara | noapte (pașii vin din șablon)"}},
      required=["name", "trigger"])
def create(name: str, trigger: dict, steps: list | None = None, template: str | None = None) -> dict:
    if template:
        if template not in TEMPLATES:
            raise ToolError(f"Șablon necunoscut. Am: {', '.join(TEMPLATES)}.")
        steps = steps or TEMPLATES[template]["steps"]
    if trigger.get("type") not in ("time", "sun", "presence", "commitment", "message"):
        raise ToolError("Declanșator necunoscut.")
    rid = _save(name, trigger, steps or [], template, one_shot=str(trigger.get("days", "")).startswith("once:"))
    r = get_db().one("SELECT next_at FROM routines WHERE id = ?", (rid,))
    return {"message": f"Rutina „{name}” e gata" + (f", prima rulare {r['next_at'][:16].replace('T', ' ')}." if r["next_at"] else "."),
            "id": rid}


@tool("routines_list", "Rutinele existente.", fast=True)
def list_() -> dict:
    rows = [_out(r) for r in get_db().all("SELECT * FROM routines WHERE enabled = 1 ORDER BY next_at IS NULL, next_at")]
    return {"routines": rows, "message": "; ".join(f"{r['name']} ({(r['next_at'] or '—')[:16].replace('T', ' ')})" for r in rows)
            or "Nicio rutină."}


@tool("routines_delete", "Șterge (dezactivează) o rutină.", {"id": {"type": "integer"}, "name": {"type": "string"}})
def delete(id: int | None = None, name: str | None = None) -> dict:
    db = get_db()
    r = db.one("SELECT * FROM routines WHERE id = ?", (id,)) if id else \
        db.one("SELECT * FROM routines WHERE enabled = 1 AND lower(name) LIKE ? ORDER BY id DESC", (f"%{(name or '').lower()}%",))
    if not r:
        raise ToolError("Nu găsesc rutina.")
    db.run("UPDATE routines SET enabled = 0 WHERE id = ?", (r["id"],))
    return {"message": f"Am oprit rutina „{r['name']}”."}


@tool("routines_shift", "Mută o rutină cu un număr de minute (ajustare fină din linia de timp).",
      {"id": {"type": "integer"}, "minutes": {"type": "integer"}}, required=["id", "minutes"])
def shift(id: int, minutes: int) -> dict:
    db = get_db()
    r = db.one("SELECT * FROM routines WHERE id = ?", (id,))
    if not r:
        raise ToolError("Nu găsesc rutina.")
    trig = json.loads(r["trigger_json"])
    if trig["type"] == "time":
        hh, mm = (int(x) for x in trig["at"].split(":"))
        t = (datetime.combine(clock.today(), time(hh, mm)) + timedelta(minutes=minutes)).time()
        trig["at"] = t.strftime("%H:%M")
        if trig.get("wake_at"):
            wh, wm = (int(x) for x in trig["wake_at"].split(":"))
            trig["wake_at"] = (datetime.combine(clock.today(), time(wh, wm)) + timedelta(minutes=minutes)).strftime("%H:%M")
    elif trig["type"] == "sun":
        trig["offset_min"] = trig.get("offset_min", 0) + minutes
    else:
        raise ToolError("Rutina asta nu are oră.")
    nxt = next_run(trig, clock.now())
    db.run("UPDATE routines SET trigger_json = ?, next_at = ? WHERE id = ?",
           (json.dumps(trig, ensure_ascii=False), clock.iso(nxt) if nxt else None, id))
    return {"message": f"Mutat cu {minutes:+d} min.", "next_at": clock.iso(nxt) if nxt else None}


@tool("routines_timeline", "Linia de timp a unei zile: rutinele, pașii lor și angajamentele, cu ore.",
      {"day": {"type": "string"}})
def timeline(day: str | None = None) -> dict:
    d = date.fromisoformat(day) if day else clock.today()
    start = datetime.combine(d, time(0))
    items = []
    for r in get_db().all("SELECT * FROM routines WHERE enabled = 1"):
        trig = json.loads(r["trigger_json"])
        at = next_run(trig, start - timedelta(seconds=1))
        if not at or at.date() != d:
            continue
        t = at
        steps = []
        for s in json.loads(r["steps_json"]):
            dur = s.get("ramp_min") or s.get("minutes") or 0
            steps.append({"type": s["type"], "at": t.strftime("%H:%M"), "minutes": dur if s["type"] != "wait" else 0,
                          "label": step_label(s)})
            if s["type"] == "wait":
                t += timedelta(minutes=s["minutes"])
        items.append({"kind": "routine", "id": r["id"], "name": r["name"], "start": at.strftime("%H:%M"),
                      "end": max(t, at + timedelta(minutes=5)).strftime("%H:%M"), "steps": steps,
                      "draggable": trig["type"] in ("time", "sun")})
    for c in get_db().all("SELECT id, title, due_at, window_end, state FROM commitments WHERE substr(due_at,1,10) = ?",
                          (d.isoformat(),)):
        items.append({"kind": "commitment", "id": c["id"], "name": c["title"], "start": c["due_at"][11:16],
                      "end": (c["window_end"] or c["due_at"])[11:16], "state": c["state"], "draggable": False})
    items.sort(key=lambda x: x["start"])
    return {"day": d.isoformat(), "sunrise": sun_time(d).strftime("%H:%M"), "sunset": sun_time(d, "sunset").strftime("%H:%M"),
            "items": items, "message": "; ".join(f"{i['start']} {i['name']}" for i in items) or "Zi liberă."}


def step_label(s: dict) -> str:
    t = s["type"]
    if t == "lights":
        if s.get("on") is False:
            return "Stinge lumina"
        return f"Lumină {s.get('brightness', '')}%" + (f" în {s['ramp_min']} min" if s.get("ramp_min") else "")
    return {"scene": f"Scena {s.get('name')}", "music": f"Muzică: {s.get('query')}", "music_cmd": f"Muzică: {s.get('action')}",
            "say": f"Spune: {s.get('text', '')[:40]}", "briefing": "Briefing-ul zilei", "notify": "Mesaj",
            "wait": f"Așteaptă {s.get('minutes')} min", "ac": f"Aer {s.get('mode')}", "if": "Condiție"}.get(t, t)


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
                    from app.core.notify import speak
                    speak(s["text"])
                elif t == "briefing":
                    from app.scheduler.rituals import morning_briefing
                    await morning_briefing(voice=True)
                elif t == "notify":
                    from app.core.notify import send
                    send(s["text"])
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


async def run_routine(rid: int, speed: float = 1.0) -> dict:
    db = get_db()
    r = db.one("SELECT * FROM routines WHERE id = ?", (rid,))
    if not r:
        raise ToolError("Nu găsesc rutina.")
    run_id = db.insert("routine_runs", {"routine_id": rid, "started_at": clock.iso(clock.now())})
    bus.publish("routine", {"id": rid, "state": "running"})
    runner = Runner(speed)
    await runner.run_steps(json.loads(r["steps_json"]))
    db.run("UPDATE routine_runs SET finished_at = ?, status = 'done', log = ? WHERE id = ?",
           (clock.iso(clock.now()), "\n".join(runner.log), run_id))
    bus.publish("routine", {"id": rid, "state": "done"})
    return {"log": runner.log}


@tool("routines_run", "Rulează acum o rutină (simulate=true sare peste așteptări).",
      {"id": {"type": "integer"}, "simulate": {"type": "boolean"}}, required=["id"])
async def run_now(id: int, simulate: bool = False) -> dict:
    res = await run_routine(id, speed=0 if simulate else 1)
    return {"message": "Am rulat rutina.", "log": res["log"]}


def due(now: datetime) -> list[int]:
    """Routines whose time came; advances next_at. Called by the scheduler."""
    db = get_db()
    out = []
    for r in db.all("SELECT * FROM routines WHERE enabled = 1 AND next_at IS NOT NULL AND next_at <= ?", (clock.iso(now),)):
        trig = json.loads(r["trigger_json"])
        nxt = next_run(trig, now)
        db.run("UPDATE routines SET last_run_at = ?, next_at = ?, enabled = ? WHERE id = ?",
               (clock.iso(now), clock.iso(nxt) if nxt else None, 0 if (r["one_shot"] and not nxt) else 1, r["id"]))
        # skip runs missed by more than 30 min (e.g. Pi was off) – don't blast music at noon
        if now - datetime.fromisoformat(r["next_at"]) <= timedelta(minutes=30):
            out.append(r["id"])
    return out


def event_routines(kind: str, **match) -> list[int]:
    rows = get_db().all("SELECT id, trigger_json FROM routines WHERE enabled = 1")
    out = []
    for r in rows:
        t = json.loads(r["trigger_json"])
        if t.get("type") != kind:
            continue
        if kind == "presence" and t.get("state") != match.get("state"):
            continue
        if kind == "commitment" and (t.get("event") != match.get("event") or
                                     t.get("title_contains", "").lower() not in match.get("title", "").lower()):
            continue
        if kind == "message" and t.get("contains", "").lower() not in match.get("text", "").lower():
            continue
        out.append(r["id"])
    return out
