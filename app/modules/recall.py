"""Looking back: one search over everything Kairo keeps, and a month or a year told in numbers."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.money import fmt
from app.core.tools import ToolError, tool
from app.core.when import ascii_

MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"]


def find(q: str, journal: bool = False, limit: int = 8) -> list[dict]:
    """Groups of hits: {kind, title, hits: [{title, sub, day, go}]}. The journal only when its lock is open."""
    words = ascii_(q).split()
    if not words or len("".join(words)) < 2:
        return []
    db = get_db()

    def rows(select: str, col: str, tail: str) -> list[dict]:
        cond = " AND ".join([f"instr(plain({col}), ?) > 0"] * len(words))
        return db.all(f"{select} AND {cond} {tail} LIMIT {int(limit)}", tuple(words))

    out = [
        ("Planuri", [{"title": r["title"], "sub": {"done": "făcut", "missed": "ratat", "cancelled": "anulat", "skipped": "sărit"}.get(r["state"], ""), "day": r["day"], "go": ["azi", None]}
                     for r in rows("SELECT title, day, state FROM plans WHERE mine = 1", "title || ' ' || notes", "ORDER BY day DESC")]),
        ("Ce ai făcut", [{"title": r["title"], "sub": "", "day": r["day"], "go": ["tu", None]}
                         for r in rows("SELECT title, day FROM moments WHERE source != 'plan'", "title", "ORDER BY day DESC")]),
        ("Bani", [{"title": r["note"] or r["category"], "sub": f"{fmt(r['amount_minor'] * (1 if r['direction'] == 'in' else -1), r['currency'], sign=True)}, {r['name'] or ''}".rstrip(", "),
                   "day": r["date"], "go": ["bani", r["slug"]]}
                  for r in rows("SELECT t.*, p.name, p.slug FROM transactions t LEFT JOIN projects p ON p.id = t.project_id WHERE t.deleted_at IS NULL",
                                "t.note || ' ' || COALESCE(t.category, '')", "ORDER BY t.date DESC, t.id DESC")]),
        ("Stoc", [{"title": r["name"], "sub": f"{r['qty_remaining']} pe raft", "day": r["date_bought"], "go": ["bani", r["slug"]]}
                  for r in rows("SELECT i.*, p.slug FROM items i JOIN projects p ON p.id = i.project_id WHERE i.qty_remaining > 0", "i.name || ' ' || i.note", "ORDER BY i.id DESC")]),
        ("Comenzi", [{"title": r["what"] + (f" pentru {r['customer']}" if r["customer"] else ""), "sub": r["status"], "day": r["created_at"][:10], "go": ["bani", r["slug"]]}
                     for r in rows("SELECT o.*, p.slug FROM orders o LEFT JOIN projects p ON p.id = o.project_id WHERE 1", "o.what || ' ' || o.customer || ' ' || o.note", "ORDER BY o.id DESC")]),
        ("Liste", [{"title": r["text"], "sub": r["list"] + (", bifat" if r["done_at"] else ""), "day": r["created_at"][:10], "go": ["azi", "liste"]}
                   for r in rows("SELECT * FROM list_items WHERE 1", "text", "ORDER BY done_at IS NOT NULL, id DESC")]),
        ("Calendar", [{"title": r["title"], "sub": (r["start"] or "")[11:16], "day": r["day"], "go": ["azi", None]}
                      for r in rows("SELECT title, day, start FROM calendar_events WHERE 1", "title || ' ' || place", "ORDER BY day")]),
        ("Zile importante", [{"title": r["title"], "sub": f"{r['day']} {MONTHS[r['month'] - 1]}", "day": None, "go": ["tu", None]}
                             for r in rows("SELECT * FROM special_dates WHERE 1", "title || ' ' || note", "ORDER BY month, day")]),
        ("Ce știe despre tine", [{"title": r["text"], "sub": "", "day": None, "go": ["tu", None]} for r in rows("SELECT text FROM facts WHERE 1", "text", "ORDER BY id DESC")]),
        ("Conversații", [{"title": r["text"][:220], "sub": "tu" if r["role"] == "user" else "Kairo", "day": r["ts"][:10], "go": None}
                         for r in rows("SELECT * FROM messages WHERE 1", "text", "ORDER BY id DESC")]),
    ]
    if journal:
        out.insert(1, ("Jurnal", [{"title": r["text"][:220], "sub": "", "day": r["day"], "go": ["jurnal", r["day"]]}
                                  for r in rows("SELECT day, text FROM journal_entries WHERE kind = 'entry'", "text", "ORDER BY day DESC")]))
    return [{"title": t, "hits": h} for t, h in out if h]


@tool("search_all", "Caută un cuvânt peste tot: planuri, ce a făcut, bani, stoc, comenzi, liste, calendar, conversații. „Când am schimbat uleiul?”, "
      "„cât am dat pe magneți?”. Jurnalul are journal_search.", {"query": {"type": "string"}}, required=["query"])
def search_all(query: str) -> dict:
    g = find(query)
    return {"groups": g, "message": "\n".join(f"{x['title']}: " + "; ".join(" ".join(p for p in (h["day"], h["title"][:120], f"({h['sub']})" if h["sub"] else "") if p) for h in x["hits"][:5]) for x in g)
            or f"N-am găsit nimic cu „{query}”."}


# ── a month or a year in numbers ────────────────────────────────────

def _bounds(period: str) -> tuple[date, date, str]:
    """'2026' or '2026-12' → first day, last day, name."""
    try:
        y = int(period[:4])
        if len(period) == 4:
            return date(y, 1, 1), date(y, 12, 31), str(y)
        m = int(period[5:7])
        return date(y, m, 1), date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1), f"{MONTHS[m - 1]} {y}"
    except (ValueError, IndexError) as e:
        raise ToolError("Perioada arată ca 2026 sau 2026-12.") from e


def _streak(days: list[str]) -> int:
    best = run = 0
    prev = None
    for d in sorted({date.fromisoformat(x) for x in days}):
        run = run + 1 if prev and (d - prev).days == 1 else 1
        best, prev = max(best, run), d
    return best


def recap(period: str | None = None) -> dict:
    from app.modules import finance, health, studio, work
    t = clock.today()
    a, b, name = _bounds(period or f"{t:%Y-%m}")
    s, e = a.isoformat(), min(b, t).isoformat()
    db = get_db()
    span = (s, e)
    f = finance.flows(s, e)
    done = db.all("SELECT day, title, key FROM moments WHERE day BETWEEN ? AND ?", span)
    closed = {r["state"]: r["n"] for r in db.all("SELECT state, COUNT(*) n FROM plans WHERE mine = 1 AND day BETWEEN ? AND ? GROUP BY state", span)}
    top = Counter(m["key"] for m in done if m["key"]).most_common(1)
    fav = next((m["title"] for m in reversed(done) if top and m["key"] == top[0][0]), None) if top and top[0][1] > 1 else None
    busiest = Counter(m["day"] for m in done).most_common(1)
    journal = db.all("SELECT day, text FROM journal_entries WHERE kind = 'entry' AND day BETWEEN ? AND ?", span)
    projects = [p for p in finance.project_profit(s, e) if p["slug"] != "personal" and (p["income"] or p["spent"])]
    best = max(projects, key=lambda p: p["profit_minor"], default=None)
    lei = finance._lei()
    cats = db.all(f"""SELECT COALESCE(category, 'altele') c, SUM({lei}) s FROM transactions WHERE deleted_at IS NULL AND direction = 'out' AND kind = 'normal'
        AND date BETWEEN ? AND ? GROUP BY c ORDER BY s DESC LIMIT 5""", span)
    big = db.one(f"SELECT note, date, {lei} s FROM transactions WHERE deleted_at IS NULL AND direction = 'out' AND kind = 'normal' AND date BETWEEN ? AND ? ORDER BY s DESC LIMIT 1", span)
    sales = db.one("SELECT COUNT(*) n, COALESCE(SUM(total_minor), 0) s FROM sales WHERE date_sold BETWEEN ? AND ?", span)
    months = []
    if len(name) == 4:
        for m in range(1, 13):
            x, y, _ = _bounds(f"{name}-{m:02d}")
            if x <= t:
                g = finance.flows(x.isoformat(), y.isoformat())
                months.append({"month": m, "in_minor": g["in_minor"], "out_minor": g["out_minor"],
                               "done": sum(1 for d in done if d["day"][:7] == f"{name}-{m:02d}")})
    w = db.all("SELECT date, grams FROM weights WHERE date BETWEEN ? AND ? ORDER BY date", span)
    hours = work.by_project(s, e)
    return {
        "period": f"{a:%Y}" if len(name) == 4 else f"{a:%Y-%m}", "name": name, "start": s, "end": e, "running": b > t,
        "money": {**f, "best": {"name": best["name"], "profit_minor": best["profit_minor"]} if best and best["profit_minor"] > 0 else None,
                  "categories": cats, "biggest": big, "sales": sales["n"], "sales_minor": sales["s"]},
        "done": {"count": len(done), "favourite": {"title": fav, "times": top[0][1]} if fav else None,
                 "busiest": {"day": busiest[0][0], "count": busiest[0][1]} if busiest and busiest[0][1] > 1 else None,
                 "kept": closed.get("done", 0), "missed": closed.get("missed", 0)},
        "journal": {"days": len({j["day"] for j in journal}), "words": sum(len(j["text"].split()) for j in journal), "streak": _streak([j["day"] for j in journal])},
        "gym": len([d for d in health.gym_days(s) if d <= e]), "prints": studio.print_stats(s, e),
        "work": {"minutes": sum(h["minutes"] for h in hours), "projects": hours},
        "weight": {"from": w[0]["grams"], "to": w[-1]["grams"]} if len(w) > 1 else None, "months": months,
    }


def recap_text(r: dict) -> str:
    m, d = r["money"], r["done"]
    bits = [f"au intrat {fmt(m['in_minor'])} și au ieșit {fmt(m['out_minor'])}"]
    if m["best"]:
        bits.append(f"cel mai bine a mers {m['best']['name']} ({fmt(m['best']['profit_minor'], sign=True)})")
    if d["count"]:
        bits.append(f"ai făcut {d['count']} lucruri" + (f", cel mai des „{d['favourite']['title']}”" if d["favourite"] else ""))
    if r["gym"]:
        bits.append(f"sală în {r['gym']} zile")
    if r["prints"]["count"]:
        bits.append(f"{r['prints']['count']} printuri în {r['prints']['minutes'] // 60} ore")
    if r["work"]["minutes"]:
        bits.append(f"{r['work']['minutes'] // 60} ore lucrate")
    if r["journal"]["days"]:
        bits.append(f"jurnal în {r['journal']['days']} zile, {r['journal']['words']} cuvinte")
    return f"{r['name'].capitalize()}: " + "; ".join(bits) + "."


@tool("recap", "O lună sau un an în cifre: bani, ce a făcut, sală, jurnal, printuri, ore lucrate.",
      {"period": {"type": "string", "description": "'2026' sau '2026-12'; gol = luna asta"}})
def recap_tool(period: str | None = None) -> dict:
    r = recap(period)
    return {**r, "message": recap_text(r)}
