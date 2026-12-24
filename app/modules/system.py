"""System tools: settings, usage/costs, metrics, 'stop' switch, help."""
from __future__ import annotations

from datetime import timedelta

from app.core import clock, prefs
from app.core.db import get_db
from app.core.tools import ToolError, catalog, tool

EDITABLE = {"rituals.times", "finance.default_account", "meals.plan", "nfc_tags"}


@tool("system_set_ritual_time", "Schimbă ora unui ritual: morning, evening, weekly ('SU 19:00'), money_weekly, money_monthly.",
      {"ritual": {"type": "string", "enum": ["morning", "evening", "weekly", "money_weekly", "money_monthly"]},
       "at": {"type": "string"}}, required=["ritual", "at"])
def set_ritual_time(ritual: str, at: str) -> dict:
    from app.scheduler.rituals import DEFAULT_TIMES
    if ritual not in DEFAULT_TIMES:
        raise ToolError(f"Nu știu ritualul „{ritual}”.")
    old = DEFAULT_TIMES[ritual].split()
    parts = at.upper().split()
    try:
        hour = prefs.hhmm(parts[-1] if parts else "")
    except ValueError as e:
        raise ToolError(str(e)) from e
    day = parts[0] if len(parts) == 2 else (old[0] if len(old) == 2 else None)
    if len(old) == 2:   # weekly 'SU 19:00' or monthly '01 09:00': only the hour given keeps the day
        weekly = not old[0].isdigit()
        if (weekly and day not in ("MO", "TU", "WE", "TH", "FR", "SA", "SU")) or \
                (not weekly and not (day.isdigit() and 1 <= int(day) <= 28)):
            raise ToolError("Ziua: MO…SU pentru săptămânal, 01…28 pentru lunar.")
        at = f"{day if weekly else day.zfill(2)} {hour}"
    else:
        at = hour
    db = get_db()
    t = db.kv_get("rituals.times", {}) or {}
    t[ritual] = at
    db.kv_set("rituals.times", t)
    return {"message": f"Ritualul {ritual} e acum la {at}."}


def _k(n: int) -> str:
    return f"{n / 1000:.0f} mii" if n >= 10_000 else str(n)


@tool("system_usage", "Costuri și folosire azi: ce model Claude răspunde, câți tokeni, minute de voce, caractere TTS, limite.", fast=True)
def usage() -> dict:
    db = get_db()
    today = clock.today().isoformat()
    rows = {r["kind"]: r["amount"] for r in db.all("SELECT kind, amount FROM usage WHERE day = ?", (today,))}
    v_lim, t_lim = float(prefs.get("voice_daily_cost_limit_usd")), float(prefs.get("tts_daily_cost_limit_usd"))
    voice_usd = rows.get("cost_usd_micro:voice", 0) / 1e6
    tts_usd = rows.get("cost_usd_micro:tts", 0) / 1e6
    return {"today": rows, "voice_usd": voice_usd, "tts_usd": tts_usd, "voice_limit_usd": v_lim,
            "tts_limit_usd": t_lim, "proactive_llm": rows.get("llm_proactive", 0),
            "proactive_limit": prefs.get("proactive_max_per_day"),
            "message": f"Azi: {rows.get('llm_call', 0)} răspunsuri de la Claude"
                       + (f" ({db.kv_get('brain.model')})" if db.kv_get("brain.model") else "")
                       + (f", {_k(rows.get('tokens_in', 0))} tokeni citiți ({_k(rows.get('tokens_cached', 0))} din memorie, aproape gratis) și "
                          f"{_k(rows.get('tokens_out', 0))} scriși" if rows.get("tokens_out") else "") + f"; voce {voice_usd:.2f}$ din {v_lim:.2f}$, "
                       f"TTS {tts_usd:.2f}$ din {t_lim:.2f}$."}


USAGE_KINDS = {"cost_usd_micro:voice", "cost_usd_micro:tts", "voice_seconds", "tts_chars", "voice_sessions"}


@tool("system_usage_add", "Intern: procesul de voce raportează costuri și minute.",
      {"kind": {"type": "string", "enum": sorted(USAGE_KINDS)}, "amount": {"type": "integer"}}, required=["kind", "amount"])
def usage_add(kind: str, amount: int) -> dict:
    if kind not in USAGE_KINDS or not 0 <= amount <= 10_000_000:
        raise ToolError("Tip sau valoare greșită.")
    from app.agent.brain import usage_add as add
    add(kind, amount)
    return {"message": "notat"}


@tool("system_set_limit", "Schimbă limita zilnică de cost pentru voce sau TTS (dolari).",
      {"what": {"type": "string", "enum": ["voice", "tts"]}, "usd": {"type": "number"}}, required=["what", "usd"])
def set_limit(what: str, usd: float) -> dict:
    if usd < 0 or usd > 10:
        raise ToolError("Între 0 și 10 $.")
    prefs.set_pref(f"{what}_daily_cost_limit_usd", usd)
    return {"message": f"Limita pentru {what}: {usd:.2f}$/zi."}


@tool("system_metrics", "Măsurători de folosire pentru ideea de produs: planuri făcute/amânate/ratate, opriri.",
      {"days": {"type": "integer"}})
def metrics(days: int = 30) -> dict:
    from app.modules.plans import stats
    s = stats(days)
    return {"stats": s, "message": f"Ultimele {days} zile: {s['done']} făcute, {s['postponed']} amânări, {s['missed']} ratate, "
                                   f"rată {s['rate']}%, oprit de {s['assistant_stopped']} ori."}


@tool("system_pause", "Oprește asistentul (fără mesaje proactive) pentru X ore (0 = reia acum). Se contorizează.",
      {"hours": {"type": "number"}}, required=["hours"])
def pause(hours: float) -> dict:
    db = get_db()
    if hours <= 0:
        db.kv_set("paused_until", None)
        return {"message": "Bine, reiau."}
    until = clock.now() + timedelta(hours=min(hours, 24))
    db.kv_set("paused_until", clock.iso(until))
    db.run("INSERT INTO usage(day, kind, amount) VALUES (?, 'assistant_stopped', 1) ON CONFLICT(day, kind) DO UPDATE SET amount = amount + 1",
           (clock.today().isoformat(),))
    return {"message": f"Tac până la {until:%H:%M}. (Apare în raport.)"}


@tool("system_tools", "Lista tuturor uneltelor (ce pot face).")
def tools_list() -> dict:
    c = catalog()
    return {"tools": c, "message": ", ".join(t["name"] for t in c)}


@tool("system_set_pref", "Schimbă o setare (amânări, pașii de insistență, ton, ritualuri, mese, limite, arbitru…). "
      "Chei: " + "; ".join(f"{k} = {v['label']}" + (f" ({'/'.join(v['choices'])})" if v["type"] == "choice" else "")
                           for k, v in prefs.SCHEMA.items()) + ".",
      {"key": {"type": "string"}, "value": {"type": "string"}}, required=["key", "value"])
def set_pref(key: str, value: str) -> dict:
    if key not in prefs.SCHEMA:
        raise ToolError(f"Nu știu setarea „{key}”.")
    try:
        v = prefs.set_pref(key, value)
    except ValueError as e:
        raise ToolError(str(e)) from e
    if key == "meals_enabled" or key == "meals_importance":
        from app.modules.meals import setup_daily
        p = prefs.all_prefs()
        setup_daily(enabled=False)
        if p["meals_enabled"]:
            setup_daily(enabled=True, importance=int(p["meals_importance"]))
    return {"message": f"{prefs.SCHEMA[key]['label']}: {v}."}


@tool("system_prefs", "Toate setările ajustabile cu valorile lor.")
def prefs_list() -> dict:
    items = prefs.schema_with_values()
    return {"prefs": items, "message": "; ".join(f"{i['label']}: {i['value']}" for i in items)}


@tool("system_diagnose", "Verifică tot ce folosesc: LED-uri, Home Assistant, muzica, Gemini, Claude, Telegram, imprimanta. "
      "Folosește-o când ceva nu merge, înainte să ghicești.", fast=True)
async def diagnose() -> dict:
    from app import diag
    rows = await diag.run()
    return {"checks": rows, "message": diag.text(rows)}
