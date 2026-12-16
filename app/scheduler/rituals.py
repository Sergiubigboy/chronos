"""Rituals: morning briefing, evening planning (+ journal question), weekly report, money reports,
nightly housekeeping. Each uses one short LLM call when allowed, otherwise a template."""
from __future__ import annotations

import logging
from datetime import timedelta

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_db
from app.core.money import fmt
from app.core.notify import prompt, send

log = logging.getLogger("kairo.rituals")

DEFAULT_TIMES = {"morning": "08:00", "evening": "21:30", "weekly": "SU 19:00", "money_weekly": "MO 09:00",
                 "money_monthly": "01 09:00", "nightly": "03:30"}


def ritual_times() -> dict:
    return {**DEFAULT_TIMES, **(get_db().kv_get("rituals.times", {}) or {})}


def _brain():
    from app.agent.brain import brain
    return brain


async def morning_briefing(voice: bool = False) -> str:
    from app.integrations import weather
    from app.modules import commitments as cm
    from app.modules import finance, journal
    w = await weather.current()
    today = cm.list_("today")["commitments"]
    com = "; ".join(f"{c['due_at'][11:16]} {c['title']}" for c in today if c["state"] in ("planned", "postponed", "active")) or "nimic fix"
    s = finance.summary("month")
    money = f"cheltuit {fmt(s['out_minor'])}, intrat {fmt(s['in_minor'])}"
    bus = "—"
    try:
        from app.modules import transit
        for c in today:
            if "sal" in c["title"].lower():
                bus = transit.next_bus("sala", c["due_at"][11:16])["message"]
                break
    except Exception:  # noqa: BLE001
        pass
    otd = journal.on_this_day()
    memory = f"Acum un an a scris: {otd['message'][:200]}" if otd["memories"] else ""
    days = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]
    d = clock.today()
    text = await _brain().complete(prompt("morning", date=f"{days[d.weekday()]} {d:%d.%m}", weather=weather.text(w),
                                          commitments=com, money=money, bus=bus, memory=memory, tone=cm.tone()))
    if not text:
        text = f"Bună dimineața. {weather.text(w).capitalize()}. Azi: {com}."
        if memory:
            text += f" {memory}"
    send(text, kind="briefing", voice=voice)
    return text


async def evening_planning() -> str:
    from app.modules import commitments as cm
    from app.modules import meals
    db = get_db()
    t = clock.today()
    missed = [r["title"] for r in db.all("SELECT title FROM commitments WHERE state='missed' AND substr(closed_at,1,10)=?", (t.isoformat(),))]
    s = cm.stats(1)
    tomorrow = [f"{r['due_at'][11:16]} {r['title']}" for r in db.all(
        "SELECT title, due_at FROM commitments WHERE substr(due_at,1,10)=? AND state IN ('planned','postponed') ORDER BY due_at",
        ((t + timedelta(days=1)).isoformat(),))]
    k = meals.today_kcal()
    text = await _brain().complete(prompt("evening", missed=", ".join(missed) or "niciunul", done=s["done"],
                                          postponed=s["postponed"], kcal=k["kcal_mid"], kcal_target=k["target"],
                                          tomorrow=", ".join(tomorrow) or "nimic încă", tone=cm.tone()))
    if not text:
        text = "Cum a fost azi? Scrie-mi câteva vorbe pentru jurnal."
        if missed:
            text += f" Am rămas cu „{missed[0]}” nefăcut – ce s-a întâmplat?"
        text += " Și ce faci mâine, cu ore?"
    db.kv_set("evening.awaiting", t.isoformat())
    send(text, kind="evening")
    return text


async def weekly_report() -> str:
    from app.modules import commitments as cm
    from app.modules import finance, journal
    parts = [cm.report()["message"]]
    wm = journal.week_material()
    if wm["days_written"]:
        summ = await _brain().complete(prompt("journal_week", start=wm["start"], end=wm["end"], text=wm["message"][:6000]))
        if summ:
            journal.save_summary(wm["end"], summ, kind="period_summary")
            parts.append("📓 " + summ)
        else:
            parts.append(f"📓 Ai scris în jurnal {wm['days_written']} zile din 7.")
    parts.append(finance.report_text("week"))
    text = "\n\n".join(parts)
    send(text, kind="weekly")
    from app.core import prefs
    if prefs.get("referee_enabled") and get_settings().referee_chat_id:
        from app.core.events import bus
        bus.publish("referee", {"text": parts[0]})
    return text


async def money_report(period: str) -> str:
    from app.modules import finance
    text = finance.report_text(period)
    send(text, kind="money_report")
    return text


async def nightly() -> None:
    """Conversation summary of yesterday into the vault + daily backup."""
    from app.modules import memory
    y = (clock.today() - timedelta(days=1)).isoformat()
    convo = memory.messages_for_day(y)
    if convo:
        s = await _brain().complete(f"Rezumă în 3–6 rânduri conversația de ieri ({y}) cu {get_settings().owner_name}: "
                                    f"decizii, promisiuni, lucruri de ținut minte. Doar rezumatul.\n\n{convo[:8000]}",
                                    proactive=False)
        memory.save_conversation_summary(y, s or convo[:3000])
    try:
        from app.core.backup import run_backup
        run_backup()
    except Exception:  # noqa: BLE001
        log.exception("backup failed")
