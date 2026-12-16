"""Meals are part of the conversation, not a separate app: a photo or a sentence logs a meal
(with a calorie *range*), and daily meal windows are ordinary commitments in the same
negotiation engine. Today's total shows as one line on the Today screen."""
from __future__ import annotations

from app.core import clock
from app.core import prefs
from app.core.db import get_db
from app.core.tools import ToolContext, ToolError, tool

DEFAULT_PLAN = [
    {"title": "Mănâncă: mic dejun", "from": "09:00", "until": "11:00"},
    {"title": "Mănâncă: prânz", "from": "13:00", "until": "15:00"},
    {"title": "Mănâncă: cină", "from": "19:00", "until": "21:00"},
]
MEAL_WORDS = ("manan", "mănân", "masa", "masă", "pranz", "prânz", "cina", "cină", "mic dejun", "gustare")


def today_kcal(day: str | None = None) -> dict:
    d = day or clock.logical_day().isoformat()
    r = get_db().one("SELECT COALESCE(SUM(kcal_low),0) lo, COALESCE(SUM(kcal_high),0) hi, COUNT(*) n, "
                     "COALESCE(SUM(protein_g),0) p FROM meals WHERE day = ?", (d,))
    target = prefs.get("kcal_target")
    mid = (r["lo"] + r["hi"]) // 2
    return {"day": d, "kcal_low": r["lo"], "kcal_high": r["hi"], "kcal_mid": mid, "meals": r["n"], "protein_g": r["p"],
            "target": target, "pct": round(100 * mid / target) if target else 0}


@tool("meals_log", "Notează o masă cu o estimare de calorii (interval). Închide angajamentul de masă deschis, dacă e.",
      {"description": {"type": "string"}, "kcal_low": {"type": "integer"}, "kcal_high": {"type": "integer"},
       "protein_g": {"type": "integer"}, "photo": {"type": "string", "description": "numele fișierului pozei, dacă e"}},
      required=["description", "kcal_low", "kcal_high"], fast=True)
def log(description: str, kcal_low: int, kcal_high: int, protein_g: int | None = None, photo: str | None = None,
        ctx: ToolContext | None = None) -> dict:
    lo, hi = sorted((int(kcal_low), int(kcal_high)))
    if hi <= 0 or hi > 5000:
        raise ToolError("Estimarea de calorii nu pare reală.")
    now = clock.now()
    get_db().insert("meals", {"ts": clock.iso(now), "day": clock.logical_day().isoformat(), "description": description,
                              "kcal_low": lo, "kcal_high": hi, "protein_g": protein_g, "photo": photo,
                              "source": ctx.channel if ctx else "web"})
    closed = _close_open_meal_commitment(photo is not None)
    t = today_kcal()
    msg = f"{description}: ~{lo}–{hi} kcal. Azi ~{t['kcal_mid']} din {t['target']} ({t['pct']}%)."
    if closed:
        msg += f" ✓ {closed}"
    return {"message": msg, "today": t}


def _close_open_meal_commitment(with_photo: bool) -> str | None:
    from app.modules import commitments as cm
    db = get_db()
    rows = db.all("SELECT * FROM commitments WHERE state IN ('active','postponed','planned') "
                  "AND due_at <= ? ORDER BY CASE state WHEN 'active' THEN 0 ELSE 1 END, due_at",
                  (clock.iso(clock.now().replace(hour=23, minute=59)),))
    for c in rows:
        if any(w in c["title"].lower() for w in MEAL_WORDS):
            start = c["due_at"]
            # only meals whose window has started (or starts within the hour)
            if start <= clock.iso(clock.now().replace(microsecond=0)) or c["state"] == "active" or \
                    (clock.now() - cm._dt(start)).total_seconds() > -3600:
                try:
                    cm._move(c, "done")
                    cm._event(c["id"], "evidence", "photo" if with_photo else "reply")
                    return c["title"]
                except cm.TransitionError:
                    continue
    return None


@tool("meals_today", "Caloriile de azi față de țintă și mesele notate.", fast=True)
def today() -> dict:
    t = today_kcal()
    meals = get_db().all("SELECT id, ts, description, kcal_low, kcal_high, photo FROM meals WHERE day = ? ORDER BY ts",
                         (t["day"],))
    return {**t, "list": meals,
            "message": f"Azi ~{t['kcal_mid']} kcal din {t['target']} ({t['meals']} {'masă' if t['meals'] == 1 else 'mese'})."}


@tool("meals_setup_daily", "Pornește (sau oprește) mesele zilnice ca angajamente cu fereastră (mic dejun, prânz, cină).",
      {"enabled": {"type": "boolean"}, "importance": {"type": "integer", "description": "1 = doar mesaj, 2 = insistă normal"}})
def setup_daily(enabled: bool = True, importance: int = 2) -> dict:
    from app.modules import commitments as cm
    db = get_db()
    if not enabled:
        n = 0
        for c in db.all("SELECT * FROM commitments WHERE state = 'planned' AND recurrence IS NOT NULL AND title LIKE 'Mănâncă:%'"):
            cm._move(c, "cancelled")
            n += 1
        return {"message": f"Am oprit mesele zilnice ({n})."}
    created = 0
    plan = db.kv_get("meals.plan", DEFAULT_PLAN)
    for p in plan:
        if db.one("SELECT id FROM commitments WHERE title = ? AND state IN ('planned','active','postponed')", (p["title"],)):
            continue
        cm.add(p["title"], p["from"], kind="window", until=p["until"], importance=importance, recurrence="daily",
               ctx=ToolContext(channel="agent"))
        created += 1
    return {"message": f"Mesele zilnice sunt pornite ({created} ferestre noi): " +
                       ", ".join(f"{p['title'][10:]} {p['from']}–{p['until']}" for p in plan) + "."}
