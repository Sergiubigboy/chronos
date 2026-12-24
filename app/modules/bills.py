"""Money that comes back on a schedule (rent, subscriptions, a salary) and what it means for the end of the month."""
from __future__ import annotations

import calendar
import statistics
from collections import defaultdict
from datetime import date, timedelta

from app.core import clock, prefs
from app.core.db import get_db
from app.core.match import make_key
from app.core.money import eur_to_ron_minor, fmt, to_minor
from app.core.tools import ToolError, tool
from app.core.when import ascii_, parse_day

EVERY_RO = {"week": "pe săptămână", "month": "pe lună", "year": "pe an"}


def step(d: date, every: str, anchor: int | None = None, back: bool = False) -> date:
    """The next (or previous) time it comes. A bill on the 31st goes back to the 31st after a short month."""
    n = -1 if back else 1
    if every == "week":
        return d + timedelta(days=7 * n)
    if every == "year":
        y = d.year + n
        return date(y, d.month, min(anchor or d.day, calendar.monthrange(y, d.month)[1]))
    m = d.year * 12 + d.month - 1 + n
    y, mo = divmod(m, 12)
    return date(y, mo + 1, min(anchor or d.day, calendar.monthrange(y, mo + 1)[1]))


def _lei(b: dict) -> int:
    from app.modules.finance import fx_rate_milli
    return eur_to_ron_minor(b["amount_minor"], fx_rate_milli()) if b["currency"] == "EUR" else b["amount_minor"]


def _refresh() -> None:
    """A payment that was undone puts its bill back to the day it had."""
    db = get_db()
    for b in db.all("SELECT b.* FROM bills b JOIN transactions t ON t.id = b.last_tx_id WHERE t.deleted_at IS NOT NULL AND b.prev_date IS NOT NULL"):
        db.update("bills", b["id"], {"next_date": b["prev_date"], "prev_date": None, "last_tx_id": None})


def active() -> list[dict]:
    _refresh()
    t = clock.today()
    out = []
    for b in get_db().all("SELECT * FROM bills WHERE active = 1 ORDER BY next_date, id"):
        n = (date.fromisoformat(b["next_date"]) - t).days
        out.append({**{k: b[k] for k in ("id", "name", "direction", "amount_minor", "currency", "every", "next_date", "auto")},
                    "days": n, "lei_minor": _lei(b), "every_text": EVERY_RO[b["every"]]})
    return out


def _find(id: int | None, name: str) -> dict:
    rows = get_db().all("SELECT * FROM bills WHERE active = 1")
    hit = [b for b in rows if b["id"] == id] if id is not None else \
        [b for b in rows if ascii_(b["name"]) == ascii_(name)] or [b for b in rows if name and ascii_(name) in ascii_(b["name"])]
    if len(hit) != 1:
        raise ToolError("Care? " + "; ".join(f"#{b['id']} {b['name']}" for b in hit[:6]) if hit else "Nu am plata asta printre cele care se repetă.")
    return hit[0]


@tool("bills_add", "Bani care se repetă: chirie, abonamente, telefon, rate (direction=out) sau salariu, bursă (direction=in). "
      "auto=true când se iau singuri de pe card: Kairo îi notează singur în ziua aia; altfel te întreabă. Același nume = se schimbă.",
      {"name": {"type": "string"}, "amount": {"type": "number"}, "currency": {"type": "string", "enum": ["RON", "EUR"]},
       "every": {"type": "string", "enum": ["week", "month", "year"]},
       "next": {"type": "string", "description": "următoarea dată: 'pe 5', '3 ianuarie', ISO"},
       "direction": {"type": "string", "enum": ["in", "out"]}, "auto": {"type": "boolean"},
       "account": {"type": "string"}, "project": {"type": "string"}}, required=["name", "amount", "next"])
def add(name: str, amount: float, next: str, every: str = "month", currency: str = "RON", direction: str = "out",
        auto: bool = False, account: str | None = None, project: str | None = None) -> dict:
    from app.modules.finance import _find_account, _find_project, _guess_project, infer_category
    minor = to_minor(amount)
    if minor <= 0:
        raise ToolError("Suma trebuie să fie mai mare ca zero.")
    if every not in EVERY_RO or direction not in ("in", "out"):
        raise ToolError("Nu înțeleg cât de des se repetă.")
    d, db = parse_day(next), get_db()
    anchor = d.day
    while d < clock.today():
        d = step(d, every, anchor)
    proj = _find_project(project) or _guess_project(infer_category(name, direction)[1])
    row = {"name": name.strip()[:80], "key": make_key(name), "direction": direction, "amount_minor": minor, "currency": currency,
           "every": every, "anchor_day": anchor, "next_date": d.isoformat(), "auto": int(bool(auto)),
           "account_id": _find_account(account)["id"] if account else None, "project_id": proj["id"] if proj else None}
    same = [b for b in db.all("SELECT * FROM bills WHERE active = 1") if ascii_(b["name"]) == ascii_(row["name"])]
    old = same[0] if same else None      # `next` is an argument here, so not next(…)
    if old:
        db.update("bills", old["id"], row)
    bid = old["id"] if old else db.insert("bills", {**row, "created_at": clock.iso(clock.now())})
    return {"message": f"{row['name']}: {fmt(minor, currency)} {EVERY_RO[every]}, următoarea pe {d:%d.%m}.", "id": bid}


@tool("bills_list", "Plățile și încasările care se repetă, cu următoarea dată și cât fac pe lună.")
def list_() -> dict:
    rows = active()
    month = sum(per_month(b) for b in rows if b["direction"] == "out")
    return {"bills": rows, "month_minor": month,
            "message": ("; ".join(f"{b['name']} {fmt(b['amount_minor'], b['currency'])}, pe {b['next_date'][8:]}.{b['next_date'][5:7]}" for b in rows)
                        + f". În total cam {fmt(month)} pe lună.") if rows else "Nu știu încă nicio plată care se repetă."}


def per_month(b: dict) -> int:
    return round(b["lei_minor"] * {"week": 52 / 12, "month": 1, "year": 1 / 12}[b["every"]])


def _advance(b: dict, tx_id: int | None) -> date:
    d = step(date.fromisoformat(b["next_date"]), b["every"], b["anchor_day"])
    while d <= clock.today() - timedelta(days=20 if b["every"] != "week" else 3):   # several were missed: catch up in one go
        d = step(d, b["every"], b["anchor_day"])
    get_db().update("bills", b["id"], {"next_date": d.isoformat(), "prev_date": b["next_date"], "last_tx_id": tx_id})
    return d


@tool("bills_paid", "Am plătit (sau am primit) o plată care se repetă: o notează la bani și trece la următoarea. "
      "skip=true: de data asta nu se plătește.", {"id": {"type": "integer"}, "name": {"type": "string"}, "amount": {"type": "number"},
                                                  "account": {"type": "string"}, "skip": {"type": "boolean"}}, fast=True)
def paid(id: int | None = None, name: str = "", amount: float | None = None, account: str | None = None, skip: bool = False) -> dict:
    from app.modules import finance
    db, b = get_db(), _find(id, name)
    if skip:
        return {"message": f"{b['name']}: o sar. Următoarea pe {_advance(b, None):%d.%m}."}
    acc = account or (db.scalar("SELECT name FROM accounts WHERE id = ?", (b["account_id"],)) if b["account_id"] else None)
    proj = db.scalar("SELECT slug FROM projects WHERE id = ?", (b["project_id"],)) if b["project_id"] else None
    r = finance.add_transaction(amount or b["amount_minor"] / 100, b["direction"], b["name"], account=acc,
                                currency=b["currency"], project=proj, _bill=False)
    d = _advance(b, r["transaction_id"])
    return {"message": f"Notat: {b['name']}, {fmt(to_minor(amount) if amount else b['amount_minor'], b['currency'])}. Următoarea pe {d:%d.%m}.",
            "transaction_id": r["transaction_id"]}


@tool("bills_stop", "O plată care se repetă s-a oprit (am renunțat la abonament). Ce s-a plătit rămâne notat.",
      {"id": {"type": "integer"}, "name": {"type": "string"}})
def stop(id: int | None = None, name: str = "") -> dict:
    b = _find(id, name)
    get_db().update("bills", b["id"], {"active": 0})
    return {"message": f"„{b['name']}” nu se mai repetă."}


def seen(tx_id: int, note: str, direction: str) -> str | None:
    """He said "am dat 40 pe Netflix" by himself: that is this month's Netflix, so nothing asks about it again."""
    key = set(make_key(note).split())
    for b in active():
        name = set(make_key(b["name"]).split())
        if b["direction"] == direction and name and name <= key and b["days"] <= (3 if b["every"] == "week" else 10):
            row = get_db().one("SELECT * FROM bills WHERE id = ?", (b["id"],))
            _advance(row, tx_id)
            return b["name"]
    return None


def note_automatic() -> list[str]:
    """Bills taken from the card by themselves: written down on their day, with a message he can undo."""
    out = []
    for b in active():
        if b["auto"] and b["days"] <= 0:
            out.append(paid(id=b["id"])["message"])
    return out


# ── looking ahead ───────────────────────────────────────────────────

def _until(end: date) -> list[dict]:
    """Every bill date from today to `end`, a weekly one as many times as it comes."""
    out = []
    rows = {r["id"]: r for r in get_db().all("SELECT id, anchor_day FROM bills")}
    for b in active():
        d = date.fromisoformat(b["next_date"])
        while d <= end:
            out.append({**b, "date": d.isoformat()})
            d = step(d, b["every"], rows[b["id"]]["anchor_day"])
    return out


def usual_day() -> int:
    """What an ordinary day costs, in lei bani: 60 days of small spending, without bills and without the rare big purchase."""
    from app.modules.finance import _lei as lei
    db, t = get_db(), clock.today()
    first = db.scalar("SELECT MIN(date) FROM transactions WHERE deleted_at IS NULL AND direction = 'out' AND kind = 'normal'")
    if not first:
        return 0
    start = max(date.fromisoformat(first[:10]), t - timedelta(days=60))
    names = [set(b["key"].split()) for b in db.all("SELECT key FROM bills") if b["key"]]
    rows = [r for r in db.all(f"SELECT note, {lei()} s FROM transactions WHERE deleted_at IS NULL AND direction = 'out' AND kind = 'normal' "
                              "AND date BETWEEN ? AND ?", (start.isoformat(), t.isoformat()))
            if not any(n <= set(make_key(r["note"]).split()) for n in names)]
    if not rows:
        return 0
    sums = sorted(r["s"] for r in rows)
    cap = max(20000, statistics.median(sums) * 8)
    return round(sum(s for s in sums if s <= cap) / max(7, (t - start).days + 1))


@tool("finance_forecast", "Banii înainte: cu cât rămâne la finalul lunii după plățile care vin și cheltuiala obișnuită, "
      "și cât poate cheltui pe zi („îmi permit?”, „cu cât termin luna?”).", fast=True)
def forecast() -> dict:
    from app.modules import finance
    t = clock.today()
    end = date(t.year, t.month, calendar.monthrange(t.year, t.month)[1])
    left = (end - t).days
    coming = _until(end)
    out = sum(b["lei_minor"] for b in coming if b["direction"] == "out")
    inc = sum(b["lei_minor"] for b in coming if b["direction"] == "in")
    have = finance.net_worth()["liquid_minor"]
    usual = usual_day()
    at_end = have + inc - out - usual * left
    budget = to_minor(prefs.get("month_budget") or 0)
    per_day = None
    if budget:
        spent = finance.flows(t.replace(day=1).isoformat(), t.isoformat())["out_minor"]
        per_day = round((budget - spent - out) / (left + 1))
    known = " și ".join(x for x in (f"plăți de {fmt(out)}" if out else "", f"încasări de {fmt(inc)}" if inc else "") if x)
    msg = f"Ai {fmt(have)}." + (f" Până la finalul lunii mai vin {known}." if known else "") + \
        f" O zi obișnuită te costă cam {fmt(usual)}. Termini luna cu aproximativ {fmt(at_end)}."
    if per_day is not None:
        msg += f" Din bugetul de {fmt(budget)} îți rămân {fmt(per_day)} pe zi." if per_day > 0 else f" Bugetul de {fmt(budget)} e deja depășit."
    return {"have_minor": have, "bills_out_minor": out, "bills_in_minor": inc, "usual_day_minor": usual, "end_minor": at_end,
            "days_left": left, "budget_minor": budget or None, "per_day_minor": per_day, "coming": coming, "message": msg}


def suggestions() -> list[dict]:
    """Payments that look like a subscription: the same name in at least three different months, about the same sum."""
    from app.modules.finance import _lei as lei
    db, t = get_db(), clock.today()
    known = [set(b["key"].split()) for b in db.all("SELECT key FROM bills") if b["key"]]
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in db.all(f"SELECT date, note, {lei()} s FROM transactions WHERE deleted_at IS NULL AND direction = 'out' AND kind = 'normal' "
                    "AND date >= ? AND note != '' ORDER BY date", ((t - timedelta(days=150)).isoformat(),)):
        groups[make_key(r["note"])].append(r)
    out = []
    for key, rows in groups.items():
        months = {r["date"][:7] for r in rows}
        if not key or len(months) < 3 or len(rows) > len(months) + 1 or any(k <= set(key.split()) for k in known):
            continue
        mid = statistics.median(r["s"] for r in rows)
        if any(abs(r["s"] - mid) > 0.12 * mid for r in rows):
            continue
        last = date.fromisoformat(rows[-1]["date"])
        gaps = [(date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days for a, b in zip(rows, rows[1:])]
        if (t - last).days > 45 or not 25 <= statistics.median(gaps) <= 35:
            continue
        out.append({"key": key, "name": rows[-1]["note"], "amount": round(mid / 100, 2), "next": step(last, "month", last.day).isoformat()})
    return out
