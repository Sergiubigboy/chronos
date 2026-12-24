"""Days worth knowing ahead: birthdays, exams, an expiring ID card. Kairo speaks up a few days before."""
from __future__ import annotations

from datetime import date

from app.core import clock
from app.core.db import get_db
from app.core.tools import ToolError, tool
from app.core.when import DAY_NAMES, ascii_, parse_day


def _on(year: int, month: int, day: int) -> date:
    try:
        return date(year, month, day)
    except ValueError:      # 29 February in a normal year
        return date(year, 2, 28)


def _next(r: dict) -> date | None:
    t = clock.today()
    if not r["yearly"]:
        d = _on(r["year"], r["month"], r["day"])
        return d if d >= t else None
    d = _on(t.year, r["month"], r["day"])
    return d if d >= t else _on(t.year + 1, r["month"], r["day"])


def in_days(n: int) -> str:
    return "azi" if n == 0 else "mâine" if n == 1 else f"peste {n} {'de ' if n >= 20 and (n % 100 == 0 or n % 100 >= 20) else ''}zile"


def upcoming(days: int = 400) -> list[dict]:
    out = []
    for r in get_db().all("SELECT * FROM special_dates"):
        d = _next(r)
        if d and (d - clock.today()).days <= days:
            n = (d - clock.today()).days
            turns = d.year - r["year"] if r["yearly"] and r["year"] and d.year > r["year"] else None
            out.append({**{k: r[k] for k in ("id", "title", "note", "yearly", "ahead_days")}, "date": d.isoformat(), "days": n,
                        "turns": turns, "text": f"{r['title']}{f' ({turns} ani)' if turns else ''} {in_days(n)}, {DAY_NAMES[d.weekday()]} {d:%d.%m}"})
    return sorted(out, key=lambda x: x["days"])


@tool("dates_add", "Ține minte o zi importantă: zile de naștere, aniversări (yearly=true, se repetă în fiecare an) sau un termen "
      "o singură dată, ca expirarea buletinului (yearly=false). Kairo anunță cu câteva zile înainte. Pentru ceva de făcut folosește plans_add.",
      {"title": {"type": "string", "description": "„Ziua lui Andrei”, „Expiră buletinul”"},
       "date": {"type": "string", "description": "'3 mai', '2006-05-03', 'pe 15'"},
       "born_year": {"type": "integer", "description": "anul nașterii, dacă îl știi"}, "yearly": {"type": "boolean"},
       "ahead_days": {"type": "integer", "description": "cu câte zile înainte anunț, implicit 7"}, "note": {"type": "string"}},
      required=["title", "date"], fast=True)
def add(title: str, date: str, born_year: int | None = None, yearly: bool = True, ahead_days: int = 7, note: str = "") -> dict:
    d = parse_day(date)
    if not yearly and d < clock.today():
        raise ToolError("Ziua asta a trecut deja.")
    year = born_year or (d.year if not yearly or d < clock.today() else None)
    if yearly and year and not 1900 <= year <= clock.today().year:
        raise ToolError("Anul nașterii nu pare bun.")
    db = get_db()
    row = {"title": title.strip()[:120], "month": d.month, "day": d.day, "year": year, "yearly": int(bool(yearly)),
           "ahead_days": max(0, min(60, int(ahead_days))), "note": note.strip()}
    same = next((r for r in db.all("SELECT * FROM special_dates") if ascii_(r["title"]) == ascii_(row["title"])), None)
    if same:
        db.update("special_dates", same["id"], {**row, "year": year or same["year"], "note": row["note"] or same["note"]})
        rid = same["id"]
    else:
        rid = db.insert("special_dates", {**row, "created_at": clock.iso(clock.now())})
    x = next(u for u in upcoming(800) if u["id"] == rid)
    return {"message": f"Țin minte: {x['text']}.", "id": rid}


@tool("dates_list", "Zilele importante care urmează (zile de naștere, termene).", {"days": {"type": "integer"}})
def list_(days: int = 400) -> dict:
    rows = upcoming(days)
    return {"dates": rows, "message": "; ".join(r["text"] for r in rows[:12]) or "Nu știu nicio zi importantă încă."}


@tool("dates_remove", "Uită o zi importantă, după id sau nume.", {"id": {"type": "integer"}, "title": {"type": "string"}})
def remove(id: int | None = None, title: str = "") -> dict:
    db = get_db()
    rows = [r for r in db.all("SELECT * FROM special_dates") if r["id"] == id or (id is None and title and ascii_(title) in ascii_(r["title"]))]
    if len(rows) != 1:
        raise ToolError("Care? " + "; ".join(f"#{r['id']} {r['title']}" for r in rows[:6]) if rows else "Nu găsesc ziua asta.")
    db.run("DELETE FROM special_dates WHERE id = ?", (rows[0]["id"],))
    return {"message": f"Am uitat „{rows[0]['title']}”."}


def soon() -> list[dict]:
    """What is close enough to mention, each with its own notice period."""
    return [r for r in upcoming(60) if r["days"] <= r["ahead_days"]]


