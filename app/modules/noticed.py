"""What deserves attention today, found by code in the data: a bill, a deadline, a birthday, something he always does by hand.

At most a few cards, each with the button that solves it. They wait on the Today page and in the morning briefing;
they never send messages of their own."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.money import fmt
from app.core.tools import ToolError, tool
from app.modules.dates import in_days

log = logging.getLogger("kairo.noticed")
SHOW = 3


def _card(key: str, weight: int, title: str, text: str, *buttons: dict, hide_days: int = 1) -> dict:
    return {"key": key, "weight": weight, "title": title, "text": text, "buttons": list(buttons), "hide_days": hide_days}


def _do(label: str, tool_: str, **args) -> dict:
    return {"label": label, "tool": tool_, "args": args}


def _go(label: str, page: str, sub: str | None = None) -> dict:
    return {"label": label, "go": [page, sub]}


def _orders():
    from app.modules import studio
    for o in studio.orders():
        if o["status"] == "de făcut" and o["days"] is not None and o["days"] <= 2:
            yield _card(f"order:{o['id']}", 90 - o["days"], "Comandă " + ("în urmă" if o["late"] else f"cu termen {o['when']}"),
                        o["label"] + (f", {o['when']}" if o["late"] else "") + ".", _do("E gata", "order_update", id=o["id"], status="gata"),
                        _go("Vezi", "bani", o["project"]))
        elif o["status"] == "gata" and studio.waiting_days(o) >= 3:
            yield _card(f"handover:{o['id']}", 60, "Gata, dar nedată", f"{o['label']}, de {studio.waiting_days(o)} zile.",
                        _do("Am livrat", "order_update", id=o["id"], status="livrat"), hide_days=3)


def _bills():
    from app.modules import bills
    for b in bills.active():
        if b["auto"] or b["days"] > 2:
            continue
        pay = b["direction"] == "out"
        when = in_days(b["days"]) if b["days"] >= 0 else f"trebuia acum {-b['days']} {'zi' if b['days'] == -1 else 'zile'}"
        yield _card(f"bill:{b['id']}:{b['next_date']}", 85 - max(0, b["days"]), f"{b['name']}, {fmt(b['amount_minor'], b['currency'])}",
                    f"{'De plătit' if pay else 'De primit'} {when}.", _do("Am plătit" if pay else "Au venit", "bills_paid", id=b["id"]),
                    _do("Nu de data asta", "bills_paid", id=b["id"], skip=True))
    for s in bills.suggestions()[:1]:
        yield _card(f"sub:{s['key']}", 30, "Pare un abonament", f"{s['name']}, cam {s['amount']:g} lei în fiecare lună.",
                    _do("Ține-l minte", "bills_add", name=s["name"], amount=s["amount"], next=s["next"]), hide_days=365)


def _dates():
    from app.modules import dates
    for d in dates.soon():
        close = d["days"] <= 1
        yield _card(f"date:{d['id']}:{d['date']}:{'now' if close else 'soon'}", 88 if close else 55, d["title"] + (f", {d['turns']} ani" if d["turns"] else ""),
                    f"{in_days(d['days']).capitalize()}." + (f" {d['note']}" if d["note"] else ""), hide_days=30)


def _house():
    from app.modules import autopilot
    for s in autopilot.suggestions():
        yield _card(f"auto:{s['key']}", 65, s["title"], s["text"], _do("Da, fă-o singur", "rules_add", **s["rule"]),
                    _do("Nu", "noticed_hide", key=f"auto:{s['key']}"), hide_days=365)


def _tomorrow():
    """Something in the calendar tomorrow morning, and no alarm that leaves time for it."""
    from app.modules import agenda, plans
    now = clock.now()
    if now.hour < 17:
        return
    day = clock.today() + timedelta(days=1)
    first = next((e for e in agenda.events(day) if e["time"]), None)
    if not first or first["time"] > "11:00":
        return
    start = datetime.fromisoformat(f"{day}T{first['time']}")
    plans.materialize()
    wake = get_db().scalar("SELECT at FROM plans WHERE title = 'Trezire' AND day = ? AND state IN ('planned', 'postponed') ORDER BY at LIMIT 1", (day.isoformat(),))
    if wake and datetime.fromisoformat(wake) <= start - timedelta(minutes=45):
        return
    good = (start - timedelta(minutes=90)).strftime("%H:%M")
    yield _card(f"wake:{day}", 92, f"Mâine începi la {first['time']}", f"{first['title']}. " + (f"Trezirea e la {wake[11:16]}." if wake else "N-ai nicio trezire pusă."),
                _do(f"Trezește-mă la {good}", "plans_wake", at=good, when="mâine"))


def _written():
    """What Kairo wrote down by himself last night, so nothing happens behind his back."""
    r = get_db().kv_get("reflect.last") or {}
    if r.get("day") == clock.today().isoformat() and r.get("items"):
        yield _card(f"reflect:{r['day']}", 45, "Am notat din ce am vorbit", " ".join(r["items"]), hide_days=30)


def _money():
    db, t = get_db(), clock.today()
    old = (t - timedelta(days=7)).isoformat()
    for s in db.all("SELECT * FROM sales WHERE status = 'pending' AND date_sold <= ? ORDER BY date_sold LIMIT 2", (old,)):
        yield _card(f"sale:{s['id']}", 70, "Au venit banii?", f"{s['name']}, {fmt(s['total_minor'] - s['fees_minor'])}, vândut pe {date.fromisoformat(s['date_sold'][:10]):%d.%m}.",
                    _do("Au venit", "finance_settle_sale", sale_id=s["id"]), hide_days=4)
    for d in db.all("SELECT * FROM debts WHERE settled_at IS NULL AND direction = 'owed_to_me' AND date <= ? ORDER BY date LIMIT 1",
                    ((t - timedelta(days=14)).isoformat(),)):
        yield _card(f"debt:{d['id']}", 40, f"{d['person']} îți dă {fmt(d['amount_minor'], d['currency'])}", f"Din {date.fromisoformat(d['date'][:10]):%d.%m}" + (f", {d['reason']}." if d["reason"] else "."),
                    _do("Mi-a dat", "finance_settle_debt", id=d["id"]), hide_days=7)
    s = db.one("""SELECT i.*, p.slug, p.name pname FROM items i JOIN projects p ON p.id = i.project_id WHERE i.qty_remaining > 0 AND p.archived = 0
                  AND i.date_bought <= ? ORDER BY i.unit_cost_minor * i.qty_remaining DESC LIMIT 1""", ((t - timedelta(days=60)).isoformat(),))
    if s:
        days = (t - date.fromisoformat(s["date_bought"][:10])).days
        yield _card(f"stock:{s['id']}", 20, f"{s['name']} stă de {days} de zile" if days % 100 >= 20 or days % 100 == 0 else f"{s['name']} stă de {days} zile",
                    f"Ai {fmt(s['unit_cost_minor'] * s['qty_remaining'])} blocați acolo.", _go("Vezi stocul", "bani", s["slug"]), hide_days=14)


def _spending():
    """One kind of spending far above its usual month, once the month is old enough to tell."""
    from app.modules.finance import _lei
    db, t = get_db(), clock.today()
    if t.day < 8:
        return
    first = t.replace(day=1)
    since = (first - timedelta(days=80)).replace(day=1)
    rows = db.all(f"""SELECT COALESCE(category, 'altele') c, substr(date, 1, 7) m, SUM({_lei()}) s FROM transactions
        WHERE deleted_at IS NULL AND direction = 'out' AND kind = 'normal' AND date >= ? GROUP BY c, m""", (since.isoformat(),))
    past_months = len({r["m"] for r in rows if r["m"] < f"{t:%Y-%m}"})
    if past_months < 2:
        return
    for r in sorted((r for r in rows if r["m"] == f"{t:%Y-%m}" and r["c"] != "altele"), key=lambda r: -r["s"]):
        usual = sum(x["s"] for x in rows if x["c"] == r["c"] and x["m"] < r["m"]) / past_months
        if usual > 5000 and r["s"] > 1.6 * usual and r["s"] - usual > 10000:
            yield _card(f"spend:{r['c']}:{r['m']}", 35, f"Mai mult pe {r['c']} luna asta", f"{fmt(r['s'])}, iar de obicei e cam {fmt(round(usual))} pe toată luna.",
                        _go("Vezi", "bani"), hide_days=31)
            return


def cards(limit: int | None = None) -> list[dict]:
    hidden = get_db().kv_get("noticed.hidden") or {}
    today = clock.today().isoformat()
    out = []
    for source in (_tomorrow, _orders, _bills, _dates, _house, _written, _money, _spending):
        try:
            out += [c for c in source() if hidden.get(c["key"], "") <= today]
        except Exception:  # noqa: BLE001 - one broken check must not empty the page
            log.exception("check %s failed", source.__name__)
    out.sort(key=lambda c: -c["weight"])
    return out[:limit] if limit else out


def line(limit: int = 3) -> str:
    return "; ".join(f"{c['title']}: {c['text'].rstrip('.')}" for c in cards(limit) if c["weight"] >= 50)


@tool("noticed_list", "Ce merită atenție acum: plăți, comenzi cu termen, zile de naștere, automatizări propuse, bani neîncasați.", fast=True)
def list_() -> dict:
    rows = cards()
    return {"cards": rows, "message": "\n".join(f"{c['title']}. {c['text']}" for c in rows) or "Nimic care să nu poată aștepta."}


@tool("noticed_hide", "Ascunde un lucru observat; revine peste câteva zile dacă tot e valabil.", {"key": {"type": "string"}}, required=["key"])
def hide(key: str) -> dict:
    c = next((c for c in cards() if c["key"] == key), None)
    if not c:
        raise ToolError("Nu mai e valabil.")
    db, t = get_db(), clock.today()
    keep = {k: v for k, v in (db.kv_get("noticed.hidden") or {}).items() if v > t.isoformat()}
    keep[key] = (t + timedelta(days=c["hide_days"])).isoformat()
    db.kv_set("noticed.hidden", keep)
    return {"message": "Bine, l-am ascuns."}
