"""Automations Kairo offers by himself: what he sees done by hand again and again, at the same hour or right after he arrives.

Nothing runs before he says yes. A yes becomes an ordinary house rule (rules.py), which he can stop or delete."""
from __future__ import annotations

import json
import logging
import statistics
from datetime import datetime, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.when import ascii_

log = logging.getLogger("kairo.autopilot")

WINDOW_DAYS = 14        # what he does now, not what he did last season
KEEP_DAYS = 42
MIN_DAYS = 5            # different days with the same gesture at about the same hour
MIN_ARRIVALS = 4        # the same, right after arriving or leaving
SPREAD_MIN = 25
SOON = timedelta(minutes=10)


def _step(tool: str, a: dict) -> tuple[str, dict] | None:
    """The same gesture is one key, however it was said. Dimming and one-off effects are not gestures worth learning."""
    a = {k: v for k, v in a.items() if v is not None and k != "ctx"}
    if tool == "home_scene" or tool == "home_lights_mood":
        name = ascii_(str(a.get("name") or a.get("mood") or "")).strip()
        return (f"scene:{name}", {"type": "scene", "name": name}) if name else None
    if tool == "home_lights":
        if a.get("on") is False:
            return "lights:off", {"type": "lights", "on": False}
        if a == {"on": True}:
            return "lights:on", {"type": "lights", "on": True}
        if a.get("color") and set(a) <= {"on", "color", "brightness"}:
            color = ascii_(str(a["color"]))
            return f"lights:{color}", {"type": "lights", "on": True, "color": a["color"], "brightness": a.get("brightness") or 60}
        return None
    if tool == "home_music_play":
        q = " ".join(str(a.get("query", "")).split())
        return (f"music:{ascii_(q)}", {"type": "music", "query": q}) if q else None
    if tool == "home_music" and a.get("action") in ("pause", "stop"):
        return "music:stop", {"type": "music_cmd", "action": "stop"}
    if tool == "home_ac":
        s = {"type": "ac", "mode": a.get("mode")}
        if a.get("temperature"):
            s["temperature"] = a["temperature"]
        return f"ac:{a.get('mode')}:{a.get('temperature') or ''}", s
    return None


def saw(tool: str, args: dict, channel: str) -> None:
    """Called after every house tool that worked. Rules and wake-ups don't pass here, so Kairo never learns from himself."""
    try:
        got = _step(tool, args)
        if got:
            get_db().insert("home_log", {"ts": clock.iso(clock.now()), "key": got[0], "step_json": json.dumps(got[1], ensure_ascii=False)})
    except Exception:  # noqa: BLE001 - learning must never break a light switch
        log.exception("could not note %s from %s", tool, channel)


def presence(state: str) -> None:
    get_db().insert("home_log", {"ts": clock.iso(clock.now()), "key": state, "step_json": None})


def clean() -> None:
    get_db().run("DELETE FROM home_log WHERE ts < ?", (clock.iso(clock.now() - timedelta(days=KEEP_DAYS)),))


def _minute(t: datetime) -> int:
    """Minutes since 05:00, so that 23:50 and 00:10 are neighbours."""
    return (t.hour * 60 + t.minute - 300) % 1440


def _hour(m: float) -> str:
    m = (round(m / 5) * 5 + 300) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _says(step: dict) -> str:
    t = step["type"]
    if t == "scene":
        return f"pui lumina „{step['name']}”"
    if t == "lights":
        return "stingi lumina" if step.get("on") is False else f"pui lumina {step['color']}" if step.get("color") else "aprinzi lumina"
    if t == "music":
        return f"pui {step['query']}"
    if t == "music_cmd":
        return "oprești muzica"
    return "oprești aerul" if step.get("mode") == "off" else "pornești aerul"


def _title(step: dict) -> str:
    from app.modules.actions import step_label
    return {"off": "Stinge lumina"}.get("off" if step["type"] == "lights" and step.get("on") is False else "", step_label(step))


def suggestions() -> list[dict]:
    """At most one offer per gesture: {key, title, text, rule: arguments for rules_add}."""
    db, now = get_db(), clock.now()
    rows = [{**r, "at": datetime.fromisoformat(r["ts"])} for r in
            db.all("SELECT ts, key, step_json FROM home_log WHERE ts >= ? ORDER BY ts", (clock.iso(now - timedelta(days=WINDOW_DAYS)),))]
    day = lambda t: (t - timedelta(hours=5)).date()  # noqa: E731
    moves = [r for r in rows if r["step_json"] is None]
    have = {json.dumps(s, sort_keys=True) for r in db.all("SELECT steps_json FROM house_rules") for s in json.loads(r["steps_json"])}
    out = []
    for key in dict.fromkeys(r["key"] for r in rows if r["step_json"]):
        mine = [r for r in rows if r["key"] == key]
        step = json.loads(mine[-1]["step_json"])
        if json.dumps(step, sort_keys=True) in have:
            continue
        says, title = _says(step), _title(step)
        offer = None
        for move, words in (("arrive", "ajungi la birou"), ("leave", "pleci de la birou")):
            after = [r["at"] for r in mine if any(m["key"] == move and timedelta(0) <= r["at"] - m["at"] <= SOON for m in moves)]
            n = len({day(t) for t in after})
            if n >= MIN_ARRIVALS:
                ms = [_minute(t) for t in after]
                rule = {"title": f"{title}, când {words}"[:80], "event": move, "steps": [step]}
                if max(ms) - min(ms) <= 6 * 60:     # always in the same part of the day: only then
                    rule |= {"after": _hour(max(0, min(ms) - 30)), "before": _hour(min(1435, max(ms) + 30))}
                offer = (n, f"Când {words}, {says}", rule)
                break
        if not offer:
            best = max(([r["at"] for r in mine if abs(_minute(r["at"]) - _minute(c["at"])) <= SPREAD_MIN] for c in mine), key=lambda ts: len({day(t) for t in ts}))
            days = {day(t) for t in best}
            if len(days) < MIN_DAYS:
                continue
            at = _hour(statistics.median(_minute(t) for t in best))
            rule = {"title": f"{title}, la {at}"[:80], "event": "time", "at": at, "steps": [step]}
            if all(d.weekday() < 5 for d in days):
                rule["days"] = "weekdays"
            offer = (len(days), f"Pe la {at} {says}", rule)
        n, text, rule = offer
        out.append({"key": key, "title": text, "text": f"În {n} din ultimele {WINDOW_DAYS} zile. O fac eu de acum?", "rule": rule})
    return out
