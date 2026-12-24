"""Health (small): weight, measurements, gym sessions. No medical advice."""
from __future__ import annotations

import json
from datetime import timedelta

from app.core import clock
from app.core.db import get_db
from app.core.tools import ToolError, tool


@tool("health_log_weight", "Notează greutatea de azi (kg).", {"kg": {"type": "number"}, "note": {"type": "string"},
      "date": {"type": "string"}}, required=["kg"], fast=True)
def log_weight(kg: float, note: str = "", date: str | None = None) -> dict:
    if not 30 <= kg <= 300:
        raise ToolError(f"{kg} kg nu pare o valoare reală.")
    db = get_db()
    d = date or clock.today().isoformat()
    prev = db.one("SELECT grams, date FROM weights WHERE date < ? ORDER BY date DESC LIMIT 1", (d,))
    db.run("INSERT INTO weights(date, grams, note) VALUES (?, ?, ?) ON CONFLICT(date) DO UPDATE SET grams = excluded.grams, "
           "note = excluded.note", (d, int(round(kg * 1000)), note))
    msg = f"Am notat {kg:g} kg."
    if prev:
        diff = (kg * 1000 - prev["grams"]) / 1000
        msg += f" Față de {prev['date']}: {diff:+.1f} kg."
    goal = db.kv_get("health.goal_kg") or (db.kv_get("health.legacy_profile") or {}).get("goal_weight")
    if goal:
        msg += f" Ținta: {goal} kg."
    return {"message": msg}


@tool("health_log_measurements", "Notează măsurători corporale în cm (piept, talie, braț, coapsă…).",
      {"values": {"type": "object", "description": "ex. {\"piept\": 100, \"talie\": 80}"}, "date": {"type": "string"}},
      required=["values"])
def log_measurements(values: dict, date: str | None = None) -> dict:
    d = date or clock.today().isoformat()
    clean = {k: float(v) for k, v in (values or {}).items() if v not in (None, "")}
    if not clean:
        raise ToolError("Nicio valoare.")
    get_db().run("INSERT INTO measurements(date, data_json) VALUES (?, ?) ON CONFLICT(date) DO UPDATE SET data_json = excluded.data_json",
                 (d, json.dumps(clean, ensure_ascii=False)))
    return {"message": "Am notat măsurătorile: " + ", ".join(f"{k} {v:g}" for k, v in clean.items()) + "."}


def gym_days(since: str) -> list[str]:
    """Days with training, wherever he said it: the gym tool, "am fost la sală", a done plan."""
    db = get_db()
    days = {r["date"] for r in db.all("SELECT date FROM gym_sessions WHERE date >= ?", (since,))}
    days |= {r["day"] for r in db.all("SELECT day, key FROM moments WHERE day >= ?", (since,)) if "sala" in r["key"].split()}
    return sorted(days)


@tool("health_log_gym", "Notează o sesiune de sală / antrenament.", {"kind": {"type": "string"}, "note": {"type": "string"},
      "date": {"type": "string"}}, fast=True)
def log_gym(kind: str = "sala", note: str = "", date: str | None = None) -> dict:
    db = get_db()
    d = date or clock.today().isoformat()
    db.insert("gym_sessions", {"date": d, "kind": kind, "note": note})
    from app.modules.plans import life_log
    r = life_log("Sală" if kind in ("sala", "sală", "gym") else kind.capitalize(), when=d if d != clock.today().isoformat() else None,
                 source="sală")
    n = len(gym_days((clock.today() - timedelta(days=6)).isoformat()))
    tail = f" ✓ {r['closed']}" if r.get("closed") else ""
    return {"message": f"Bravo. {n} {'antrenament' if n == 1 else 'antrenamente'} în ultimele 7 zile.{tail}"}


@tool("health_set_goal", "Setează greutatea țintă (kg).", {"kg": {"type": "number"}}, required=["kg"])
def set_goal(kg: float) -> dict:
    get_db().kv_set("health.goal_kg", kg)
    return {"message": f"Ținta e {kg:g} kg."}


@tool("health_overview", "Greutatea (ultimele 120 de zile), măsurători și sesiuni de sală.", fast=True)
def overview() -> dict:
    db = get_db()
    since = (clock.today() - timedelta(days=120)).isoformat()
    weights = db.all("SELECT date, grams FROM weights WHERE date >= ? ORDER BY date", (since,))
    meas = db.all("SELECT date, data_json FROM measurements ORDER BY date DESC LIMIT 6")
    for m in meas:
        m["data"] = json.loads(m.pop("data_json"))
    gym = db.all("SELECT date, kind, note FROM gym_sessions WHERE date >= ? ORDER BY date DESC", (since,))
    last = weights[-1] if weights else db.one("SELECT date, grams FROM weights ORDER BY date DESC LIMIT 1")
    week = (clock.today() - timedelta(days=6)).isoformat()
    msg = f"Ultima greutate: {last['grams'] / 1000:g} kg ({last['date']})." if last else "Nicio greutate notată."
    msg += f" Sală în ultimele 7 zile: {len(gym_days(week))}."
    return {"weights": weights, "measurements": meas, "gym": gym, "gym_days": gym_days(since),
            "goal_kg": db.kv_get("health.goal_kg") or (db.kv_get("health.legacy_profile") or {}).get("goal_weight"),
            "message": msg}
