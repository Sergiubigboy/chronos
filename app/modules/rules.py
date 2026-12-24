"""House rules, said once: "când ajung la birou după 18, pune lumina caldă". An event starts them, code runs them."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.tasks import spawn
from app.core.tools import ToolError, tool
from app.core.when import ascii_, hhmm
from app.modules import actions as house

log = logging.getLogger("kairo.rules")

EVENTS = {"arrive": "când ajungi la birou", "leave": "când pleci de la birou", "sunset": "la apus", "sunrise": "la răsărit", "time": "la ora",
          "print_done": "când e gata printul", "print_problem": "când se oprește printul", "timer": "când sună cronometrul",
          "work_start": "când te apuci de lucru", "work_stop": "când termini de lucrat"}
DAILY = ("sunset", "sunrise", "time")
COOLDOWN = timedelta(minutes=10)      # the sensor may lose him for a moment; the house should not blink with it
LATE = timedelta(minutes=20)          # after a restart, a rule that is long past waits for tomorrow


def _days(days: str | None) -> str | None:
    from app.modules.plans import normalize_repeat
    if not days:
        return None
    rep = normalize_repeat(days)
    return None if rep == "daily" else rep


def _hour(v: str | None) -> str | None:
    if not v:
        return None
    t = hhmm(v)
    if not t:
        raise ToolError(f"Ora „{v}” nu e bună.")
    return t.strftime("%H:%M")


def describe(r: dict) -> str:
    from app.modules.plans import describe_repeat
    s = EVENTS[r["event"]] + (f" {r['at']}" if r["event"] == "time" else "")
    s += f", după {r['after']}" if r["after"] else ""
    s += f", până în {r['before']}" if r["before"] else ""
    s += f", {describe_repeat(r['days'])}" if r["days"] else ""
    return s


def all_() -> list[dict]:
    return [{"id": r["id"], "title": r["title"], "event": r["event"], "when": describe(r), "does": house.summary(json.loads(r["steps_json"])),
             "active": bool(r["active"]), "last_run": r["last_run"], "runs": r["runs"]} for r in get_db().all("SELECT * FROM house_rules ORDER BY id")]


@tool("rules_add", "O regulă a casei: când se întâmplă ceva, Kairo face singur ceva. event: arrive/leave (la birou), sunset, sunrise, time (cu at), "
      "print_done, print_problem, timer, work_start, work_stop. steps ca la plans_attach_actions: "
      '[{"type":"scene","name":"seara"}], [{"type":"lights","on":false}], [{"type":"pulse","color":"verde","times":5}], '
      '[{"type":"music","query":"..."}], [{"type":"say","text":"..."}], [{"type":"ac","mode":"heat","temperature":22}], [{"type":"wait","minutes":5}].',
      {"title": {"type": "string", "description": "scurt: „Lumină caldă seara”"}, "event": {"type": "string", "enum": list(EVENTS)},
       "steps": {"type": "array", "items": {"type": "object"}}, "at": {"type": "string", "description": "HH:MM, pentru event=time"},
       "after": {"type": "string", "description": "doar după ora"}, "before": {"type": "string", "description": "doar până la ora"},
       "days": {"type": "string", "description": "'weekdays', 'weekend', 'luni, joi'"}}, required=["title", "event", "steps"])
def add(title: str, event: str, steps: list, at: str | None = None, after: str | None = None, before: str | None = None, days: str | None = None) -> dict:
    if event not in EVENTS:
        raise ToolError(f"Nu știu evenimentul „{event}”. Am: {', '.join(EVENTS)}.")
    if event == "time" and not at:
        raise ToolError("La ce oră?")
    if isinstance(steps, str):
        steps = json.loads(steps)
    house.validate(steps)
    row = {"title": title.strip()[:80], "event": event, "at": _hour(at) if event == "time" else None, "after": _hour(after), "before": _hour(before),
           "days": _days(days), "steps_json": json.dumps(steps, ensure_ascii=False), "created_at": clock.iso(clock.now())}
    db = get_db()
    old = next((r for r in db.all("SELECT * FROM house_rules") if ascii_(r["title"]) == ascii_(row["title"])), None)
    if old:
        db.update("house_rules", old["id"], {**row, "active": 1, "last_run": None})
    rid = old["id"] if old else db.insert("house_rules", row)
    r = next(x for x in all_() if x["id"] == rid)
    return {"message": f"Regulă: {r['when']} → {r['does']}.", "id": rid}


@tool("rules_list", "Regulile casei.")
def list_() -> dict:
    rows = all_()
    return {"rules": rows, "message": "\n".join(f"#{r['id']} {r['title']}: {r['when']} → {r['does']}" + ("" if r["active"] else " (oprită)") for r in rows) or "Nicio regulă încă."}


def _get(id: int) -> dict:
    r = get_db().one("SELECT * FROM house_rules WHERE id = ?", (id,))
    if not r:
        raise ToolError("Nu găsesc regula asta.")
    return r


@tool("rules_update", "Oprește, repornește sau șterge o regulă a casei.", {"id": {"type": "integer"}, "active": {"type": "boolean"}, "delete": {"type": "boolean"}}, required=["id"])
def update(id: int, active: bool | None = None, delete: bool = False) -> dict:
    r = _get(id)
    if delete:
        get_db().run("DELETE FROM house_rules WHERE id = ?", (id,))
        return {"message": f"Am șters regula „{r['title']}”."}
    get_db().update("house_rules", id, {"active": int(bool(active))})
    return {"message": f"„{r['title']}” e {'pornită' if active else 'oprită'}."}


@tool("rules_run", "Rulează acum o regulă, ca probă.", {"id": {"type": "integer"}}, required=["id"])
async def run(id: int) -> dict:
    r = _get(id)
    spawn(house.run(json.loads(r["steps_json"])))
    return {"message": f"Rulez „{r['title']}”."}


# ── running them ────────────────────────────────────────────────────

def _fits(r: dict, now: datetime) -> bool:
    from app.modules.plans import repeat_ok
    t = now.strftime("%H:%M")
    if r["days"] and not repeat_ok(r["days"], now.date()):
        return False
    a, b = r["after"], r["before"]
    if a and b and a > b:           # "între 22 și 6"
        return t >= a or t < b
    return (not a or t >= a) and (not b or t < b)


def _quiet() -> bool:
    from app.modules import desk
    paused = get_db().kv_get("paused_until")
    return desk.focus_on() or bool(paused and paused > clock.iso(clock.now()))


def _start(r: dict, now: datetime) -> str:
    get_db().update("house_rules", r["id"], {"last_run": clock.iso(now), "runs": r["runs"] + 1})
    spawn(house.run(json.loads(r["steps_json"])))
    return r["title"]


def fire(event: str) -> list[str]:
    """Something happened. Sleep mode on the desk and a paused Kairo keep the house still."""
    if _quiet():
        return []
    now = clock.now()
    return [_start(r, now) for r in get_db().all("SELECT * FROM house_rules WHERE active = 1 AND event = ?", (event,))
            if _fits(r, now) and (event not in ("arrive", "leave") or not r["last_run"] or now - datetime.fromisoformat(r["last_run"]) >= COOLDOWN)]


def tick(now: datetime) -> list[str]:
    """Rules with an hour: sunset, sunrise or a fixed one. Once a day each."""
    rows = get_db().all("SELECT * FROM house_rules WHERE active = 1 AND event IN ('sunset', 'sunrise', 'time')")
    if not rows or _quiet():
        return []
    out = []
    for r in rows:
        at = datetime.combine(now.date(), house.sun_time(now.date(), r["event"]) if r["event"] != "time" else hhmm(r["at"]))
        ran = r["last_run"] and r["last_run"] >= clock.iso(at)
        if at <= now <= at + LATE and not ran and _fits(r, now):
            out.append(_start(r, now))
    return out
