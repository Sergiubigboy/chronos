"""Rituals: morning briefing, evening planning (+ journal question), weekly report, money reports,
nightly housekeeping. Each uses one short LLM call when allowed, otherwise a template."""
from __future__ import annotations

import logging
from datetime import timedelta

from app.core import clock, prefs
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
    from app.modules import finance, journal
    from app.modules import plans as cm
    w = await weather.current()
    today = [p for p in cm.list_("today")["plans"] if p["mine"]]
    com = "; ".join(f"{c['time'] or 'oricând'} {c['title']}" for c in today if c["state"] in ("planned", "postponed", "active")) or "nimic fix"
    s = finance.summary("month")
    money = f"cheltuit {fmt(s['out_minor'])}, intrat {fmt(s['in_minor'])}"
    bus = "—"
    try:
        from app.modules import transit
        for c in today:
            if "sal" in c["title"].lower():
                bus = transit.next_bus("sala", c["time"])["message"] if c["time"] else "—"
                break
    except Exception:  # noqa: BLE001
        pass
    from app.modules import agenda, noticed
    events = agenda.text(agenda.events(clock.today())) or "nimic"
    notes = noticed.line() or "nimic"
    otd = journal.on_this_day()
    memory = f"Din jurnal, {otd['message'][:200]}" if otd["memories"] else ""
    days = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]
    d = clock.today()
    text = await _brain().complete(prompt("morning", date=f"{days[d.weekday()]} {d:%d.%m}", weather=weather.text(w),
                                          commitments=com, events=events, notes=notes, money=money, bus=bus, memory=memory, tone=cm.tone()))
    if not text:
        text = f"Bună dimineața. {weather.text(w).capitalize()}. Azi: {com}."
        if events != "nimic":
            text += f" În calendar: {events}."
        if notes != "nimic":
            text += f" De ținut minte: {notes}."
        if memory:
            text += f" {memory}"
    send(text, kind="briefing", voice=voice)
    return text


async def evening_planning() -> str:
    from app.modules import meals
    from app.modules import plans as cm
    db = get_db()
    t = clock.today()
    missed = [r["title"] for r in db.all("SELECT title FROM plans WHERE state='missed' AND substr(closed_at,1,10)=?", (t.isoformat(),))]
    s = cm.stats(1)
    cm.materialize()
    tomorrow = [f"{(r['at'] or '')[11:16] or 'oricând'} {r['title']}" for r in db.all(
        "SELECT title, at FROM plans WHERE day=? AND mine = 1 AND state IN ('planned','postponed') ORDER BY at IS NULL, at",
        ((t + timedelta(days=1)).isoformat(),))]
    from app.modules import agenda
    tomorrow += [f"{e['time'] or 'toată ziua'} {e['title']} (calendar)" for e in agenda.events(t + timedelta(days=1))]
    k = meals.today_kcal()
    food = f", a mâncat ~{k['kcal_mid']} kcal din {k['target']}" if prefs.get("food_tracking") else ""
    text = await _brain().complete(prompt("evening", missed=", ".join(missed) or "niciunul", done=s["done"],
                                          postponed=s["postponed"], food=food,
                                          tomorrow=", ".join(tomorrow) or "nimic încă", tone=cm.tone()))
    if not text:
        text = "Cum a fost azi? Scrie-mi câteva vorbe pentru jurnal."
        if missed:
            text += f" Am rămas cu „{missed[0]}” nefăcut – ce s-a întâmplat?"
        text += " Și ce vrei să faci mâine?"
    db.kv_set("evening.awaiting", clock.logical_day().isoformat())
    send(text, kind="evening")
    return text


async def weekly_report() -> str:
    from app.modules import finance, journal
    from app.modules import plans as cm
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
    if prefs.get("referee_enabled") and get_settings().referee_chat_id:
        from app.core.events import bus
        bus.publish("referee", {"text": parts[0]})
    return text


async def money_report(period: str) -> str:
    from app.modules import finance
    text = finance.report_text(period)
    send(text, kind="money_report")
    return text


async def year_recap() -> str:
    from app.modules import recall
    year = str(clock.today().year)
    text = f"Anul tău în cifre. {recall.recap_text(recall.recap(year))} Tot anul e în aplicație, la Tu, „{year} în cifre”."
    send(text, kind="year")
    return text


async def nightly() -> None:
    """Reads yesterday's conversation, writes down what he said and nobody noted, keeps a summary; habits learned from the last weeks, daily backup."""
    from app.integrations import fx
    from app.modules import autopilot, memory, plans, transit
    await fx.refresh()
    await transit.refresh()
    try:
        plans.learn()
        autopilot.clean()
        if clock.today().weekday() == 6:
            await learn_from_journal()
    except Exception:  # noqa: BLE001
        log.exception("habit learning failed")
    y = (clock.today() - timedelta(days=1)).isoformat()
    convo = memory.messages_for_day(y)
    if convo:
        noted, s = _split(await _brain().complete(prompt("reflect", date=y, convo=convo[-9000:]), proactive=False))
        memory.save_conversation_summary(y, s or convo[:3000])
        get_db().kv_set("reflect.last", {"day": clock.today().isoformat(), "items": noted})
    try:
        from app.core.backup import run_backup
        run_backup()
    except Exception:  # noqa: BLE001
        log.exception("backup failed")


def _split(text: str | None) -> tuple[list[str], str]:
    """The nightly answer: what was written down, then the summary."""
    head, _, summary = (text or "").partition("REZUMAT:")
    if "NOTAT:" not in head:
        return [], (text or "").strip()
    items = [x.strip(" -•*").strip() for x in head.split("NOTAT:", 1)[1].splitlines()]
    return [x[:160] for x in items if x and x.lower().strip(" .„”") != "nimic"][:5], summary.strip()


async def learn_from_journal() -> str | None:
    """Weekly: the brain reads two weeks of journal + what was done and adds the habits only text reveals."""
    from app.modules import plans
    db = get_db()
    since = (clock.today() - timedelta(days=14)).isoformat()
    entries = db.all("SELECT day, text FROM journal_entries WHERE day >= ? AND kind = 'entry' ORDER BY day", (since,))
    if len(entries) < 3:
        return None
    did = db.all("SELECT day, substr(ts, 12, 5) t, title FROM moments WHERE day >= ? ORDER BY ts", (since,))
    known = plans.habits_list()["message"]
    text = "\n".join(f"{e['day']}: {e['text'][:600]}" for e in entries)
    acts = "; ".join(f"{d['day']} {d['t']} {d['title']}" for d in did)
    return await _brain().complete(prompt("habits", journal=text[:7000], moments=acts[:3000], known=known), proactive=False)
