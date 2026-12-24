"""Hours worked on each project, said out loud ("mă apuc de Moviris", "gata"), and what an hour brings in."""
from __future__ import annotations

from datetime import datetime, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.money import fmt
from app.core.tools import ToolError, tool
from app.core.when import parse_when

FORGOTTEN_H = 5


def _mins(s: dict, now: datetime | None = None) -> int:
    end = datetime.fromisoformat(s["end"]) if s["end"] else (now or clock.now())
    return max(0, round((end - datetime.fromisoformat(s["start"])).total_seconds() / 60))


def span(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return " ".join(x for x in (f"{h} h" if h else "", f"{m} min" if m or not h else "") if x)


def current() -> dict | None:
    s = get_db().one("SELECT w.*, p.name, p.slug FROM work_sessions w LEFT JOIN projects p ON p.id = w.project_id WHERE w.end IS NULL ORDER BY w.id DESC LIMIT 1")
    return {"id": s["id"], "project": s["name"], "slug": s["slug"], "what": s["what"], "start": s["start"], "minutes": _mins(s)} if s else None


def _project(name: str | None, what: str = "") -> dict:
    from app.modules.finance import _find_project, _guess_project, infer_category
    p = _find_project(name) or _guess_project(infer_category(f"{name or ''} {what}")[1])
    if name and not p:
        raise ToolError(f"Nu am proiectul „{name}”. Îl adaug cu finance_add_project?")
    return p or _find_project("personal")


@tool("work_start", "Pornește ceasul de lucru pe un proiect: „mă apuc de site”, „lucrez la Moviris”. Dacă mergea altul, îl oprește.",
      {"project": {"type": "string"}, "what": {"type": "string", "description": "la ce anume"}, "since": {"type": "string", "description": "dacă a început mai devreme: 'la 14'"}}, fast=True)
def start(project: str | None = None, what: str = "", since: str | None = None) -> dict:
    db, now = get_db(), clock.now()
    p = _project(project, what)
    begin = parse_when(since, past=True)[1] if since else now
    if not begin or begin > now or now - begin > timedelta(hours=16):
        raise ToolError("Ora de început nu e bună.")
    old = current()
    note = ""
    if old:
        db.update("work_sessions", old["id"], {"end": clock.iso(max(begin, datetime.fromisoformat(old["start"])))})
        note = f" Am oprit {old['project']} după {span(old['minutes'])}."
    db.insert("work_sessions", {"project_id": p["id"], "what": what.strip()[:200], "start": clock.iso(begin)})
    if not since:
        from app.modules import rules
        rules.fire("work_start")
    return {"message": f"Merge ceasul pe {p['name']}{f' ({what.strip()})' if what.strip() else ''}.{note}"}


@tool("work_stop", "Oprește ceasul de lucru („gata”, „am terminat de lucrat”). `at` dacă s-a oprit mai devreme; discard=true îl șterge.",
      {"at": {"type": "string", "description": "'la 18:30'"}, "discard": {"type": "boolean"}}, fast=True)
def stop(at: str | None = None, discard: bool = False) -> dict:
    db, s = get_db(), current()
    if not s:
        raise ToolError("Nu mergea niciun ceas de lucru.")
    if discard:
        db.run("DELETE FROM work_sessions WHERE id = ?", (s["id"],))
        return {"message": "L-am șters, nu se pune."}
    end = parse_when(at, past=True)[1] if at else clock.now()
    if not end or end > clock.now() or end < datetime.fromisoformat(s["start"]):
        raise ToolError("Ora de final nu e bună.")
    db.update("work_sessions", s["id"], {"end": clock.iso(end)})
    if not at:
        from app.modules import rules
        rules.fire("work_stop")
    today = sum(_mins(r) for r in db.all("SELECT * FROM work_sessions WHERE project_id IS (SELECT project_id FROM work_sessions WHERE id = ?) AND substr(start,1,10) = ?",
                                         (s["id"], clock.today().isoformat())))
    mins = _mins({"start": s["start"], "end": clock.iso(end)})
    return {"message": f"{s['project']}: {span(mins)}." + (f" Azi în total {span(today)}." if today > mins else ""), "minutes": mins}


@tool("work_log", "Notează ore deja lucrate: „ieri am lucrat 3 ore la site”.",
      {"hours": {"type": "number"}, "project": {"type": "string"}, "what": {"type": "string"}, "when": {"type": "string", "description": "'ieri', 'azi'"}},
      required=["hours"])
def log(hours: float, project: str | None = None, what: str = "", when: str | None = None) -> dict:
    if not 0 < hours <= 16:
        raise ToolError("Câte ore?")
    p = _project(project, what)
    d, at, _ = parse_when(when, past=True) if when else (clock.today(), None, None)
    if d > clock.today():
        raise ToolError("Ziua asta n-a venit încă.")
    begin = at or min(datetime(d.year, d.month, d.day, 12), clock.now() - timedelta(hours=hours))
    get_db().insert("work_sessions", {"project_id": p["id"], "what": what.strip()[:200], "start": clock.iso(begin), "end": clock.iso(begin + timedelta(hours=hours))})
    return {"message": f"Notat: {span(round(hours * 60))} la {p['name']}."}


def by_project(start: str, end: str) -> list[dict]:
    """Hours and what an hour brought in, per project, for a period."""
    from app.modules.finance import project_profit
    mins: dict[int, int] = {}
    for s in get_db().all("SELECT * FROM work_sessions WHERE substr(start,1,10) BETWEEN ? AND ?", (start, end)):
        mins[s["project_id"]] = mins.get(s["project_id"], 0) + _mins(s)
    first = {r["project_id"]: r["d"][:8] + "01" for r in get_db().all("SELECT project_id, MIN(substr(start,1,10)) d FROM work_sessions GROUP BY project_id")}
    out = []
    for p in project_profit(start, end):
        m = mins.get(p["id"], 0)
        if m:
            if first[p["id"]] > start:      # money from before the first noted hour says nothing about an hour
                p = next(x for x in project_profit(first[p["id"]], end) if x["id"] == p["id"])
            out.append({"slug": p["slug"], "name": p["name"], "minutes": m, "profit_minor": p["profit_minor"],
                        "hour_minor": round(p["profit_minor"] / (m / 60)) if p["slug"] != "personal" and m >= 60 else None})
    return sorted(out, key=lambda x: -x["minutes"])


@tool("work_report", "Câte ore a lucrat pe fiecare proiect și câți lei îi iese ora.",
      {"period": {"type": "string", "enum": ["today", "week", "last_week", "month", "last_month", "year", "all"]}})
def report(period: str = "month") -> dict:
    from app.modules.finance import _period_bounds
    a, b, label = _period_bounds(period)
    rows = by_project(a, b)
    return {"projects": rows, "current": current(),
            "message": f"{label.capitalize()}: " + "; ".join(f"{r['name']} {span(r['minutes'])}" + (f", {fmt(r['hour_minor'])} pe oră" if r["hour_minor"] is not None else "")
                                                             for r in rows) + "." if rows else f"Nicio oră notată {label}."}
