"""Orders from people, and what the printer finished. Filament stays in the Bambu app: nobody keeps it twice."""
from __future__ import annotations

from datetime import date, datetime

from app.core import clock
from app.core.db import get_db
from app.core.match import best, make_key
from app.core.money import fmt, to_minor
from app.core.tools import ToolError, tool
from app.core.when import ascii_, parse_day
from app.modules.dates import in_days

OPEN = ("de făcut", "gata")


# ── orders ──────────────────────────────────────────────────────────

def _out(o: dict) -> dict:
    days = (date.fromisoformat(o["due"]) - clock.today()).days if o["due"] else None
    late = days is not None and days < 0 and o["status"] in OPEN
    when = "" if days is None else f"întârziată {-days} {'zi' if days == -1 else 'zile'}" if late else in_days(days)
    return {**{k: o[k] for k in ("id", "customer", "what", "qty", "price_minor", "due", "status", "platform", "note", "created_at")},
            "days": days, "late": late, "when": when, "project": o.get("slug"),
            "label": (f"{o['qty']} × " if o["qty"] > 1 else "") + o["what"] + (f" pentru {o['customer']}" if o["customer"] else "")}


def orders(project: str | None = None, closed: int = 0) -> list[dict]:
    where, args = "o.status IN ('de făcut', 'gata')", []
    if closed:
        where = "o.status IN ('livrat', 'anulat')"
    if project:
        where += " AND p.slug = ?"
        args.append(project)
    order = "o.closed_at DESC LIMIT " + str(int(closed)) if closed else "o.due IS NULL, o.due, o.id"
    return [_out(o) for o in get_db().all(f"SELECT o.*, p.slug FROM orders o LEFT JOIN projects p ON p.id = o.project_id WHERE {where} ORDER BY {order}", args)]


def _find(id: int | None, name: str, states=OPEN) -> dict:
    rows = [o for o in get_db().all("SELECT * FROM orders") if o["status"] in states]
    if id is not None:
        hit = [o for o in rows if o["id"] == id]
    else:
        n = ascii_(name)
        hit = [o for o in rows if n and (n in ascii_(f"{o['customer']} {o['what']}") or (o["customer"] and ascii_(o["customer"]) in n))]
    if len(hit) != 1:
        raise ToolError("Care comandă? " + "; ".join(f"#{o['id']} {_out(o)['label']}" for o in hit[:6]) if hit else "Nu găsesc comanda asta.")
    return hit[0]


@tool("order_add", "O comandă de la cineva: „Andrei vrea 2 suporturi de căști cu 120 de lei, până vineri”. Prețul e total. "
      "Proiectul îl deduci (implicit Print 3D). Banii intră abia la livrare (order_update status=livrat).",
      {"what": {"type": "string"}, "customer": {"type": "string"}, "qty": {"type": "integer"},
       "price": {"type": "number", "description": "prețul total, lei"}, "due": {"type": "string", "description": "'vineri', 'pe 28'"},
       "platform": {"type": "string", "description": "instagram, olx, vinted, direct"}, "project": {"type": "string"},
       "note": {"type": "string", "description": "culoare, mărime, adresă, avans primit"}}, required=["what"], fast=True)
def order_add(what: str, customer: str = "", qty: int = 1, price: float = 0, due: str | None = None, platform: str = "",
              project: str | None = None, note: str = "") -> dict:
    from app.modules.finance import _find_project
    proj = _find_project(project or "print3d")
    if not proj:
        raise ToolError(f"Nu găsesc proiectul „{project}”.")
    if price < 0 or int(qty) < 1:
        raise ToolError("Prețul sau numărul de bucăți nu e bun.")
    row = {"what": what.strip()[:200], "customer": customer.strip()[:80], "qty": int(qty), "price_minor": to_minor(price or 0),
           "due": parse_day(due).isoformat() if due else None, "platform": platform.strip(), "note": note.strip(),
           "project_id": proj["id"], "created_at": clock.iso(clock.now())}
    oid = get_db().insert("orders", row)
    o = _out(get_db().one("SELECT * FROM orders WHERE id = ?", (oid,)))
    return {"message": f"Comandă: {o['label']}" + (f", {fmt(o['price_minor'])}" if o["price_minor"] else "") + (f", {o['when']}" if o["when"] else "") + ".", "id": oid}


@tool("order_list", "Comenzile deschise, cu termen și preț.", {"project": {"type": "string"}})
def order_list(project: str | None = None) -> dict:
    rows = orders(project)
    total = sum(o["price_minor"] for o in rows)
    return {"orders": rows, "message": ("; ".join(f"#{o['id']} {o['label']}" + (f", {fmt(o['price_minor'])}" if o["price_minor"] else "")
                                                   + (f", {o['when']}" if o["when"] else "") + (" (gata)" if o["status"] == "gata" else "") for o in rows)
                                         + f". În total {fmt(total)}.") if rows else "Nicio comandă deschisă."}


@tool("order_update", "Schimbă o comandă: gata, livrat (notează și vânzarea, deci nu mai chema finance_sell), anulat, sau alt termen, preț, "
      "detalii. paid=false la livrare dacă banii încă n-au venit.",
      {"id": {"type": "integer"}, "name": {"type": "string", "description": "clientul sau produsul"},
       "status": {"type": "string", "enum": ["de făcut", "gata", "livrat", "anulat"]}, "due": {"type": "string"}, "price": {"type": "number"},
       "qty": {"type": "integer"}, "what": {"type": "string"}, "note": {"type": "string"}, "account": {"type": "string"},
       "paid": {"type": "boolean"}, "fees": {"type": "number", "description": "comision sau livrare plătite de el"}}, fast=True)
def order_update(id: int | None = None, name: str = "", status: str | None = None, due: str | None = None, price: float | None = None,
                 qty: int | None = None, what: str | None = None, note: str | None = None, account: str | None = None, paid: bool = True,
                 fees: float = 0) -> dict:
    from app.modules import finance
    db, o = get_db(), _find(id, name)
    ch: dict = {}
    if due is not None:
        ch["due"] = parse_day(due).isoformat() if due else None
    if price is not None:
        ch["price_minor"] = to_minor(price)
    if qty is not None:
        ch["qty"] = max(1, int(qty))
    if what:
        ch["what"] = what.strip()[:200]
    if note is not None:
        ch["note"] = note.strip()
    now = clock.iso(clock.now())
    o = {**o, **ch}
    label = _out(o)["label"]
    msg = f"Am schimbat: {label}" + (f", {_out(o)['when']}" if due else "") + "."
    with db.tx():
        if status == "gata":
            ch |= {"status": "gata", "ready_at": now}
            msg = f"Gata: {label}. Mai rămâne de dat."
        elif status == "de făcut":
            ch |= {"status": status, "ready_at": None}
            msg = f"Înapoi la făcut: {label}."
        elif status == "anulat":
            ch |= {"status": status, "closed_at": now}
            msg = f"Am anulat comanda: {label}."
        elif status == "livrat":
            ch |= {"status": status, "closed_at": now}
            msg = f"Livrat: {label}."
            if o["price_minor"]:
                slug = db.scalar("SELECT slug FROM projects WHERE id = ?", (o["project_id"],))
                r = finance.sell(o["what"], o["price_minor"] / 100, quantity=o["qty"], fees=fees, platform=o["platform"], account=account,
                                 pending=not paid, project=slug, buyer=o["customer"])
                ch["sale_id"] = r["sale_id"]
                msg += f" {fmt(o['price_minor'])}" + (" au intrat." if paid else " pe drum.")
        db.update("orders", o["id"], ch)
    return {"message": msg, "id": o["id"]}


def sale_removed(sale_id: int) -> None:
    """The sale of a delivered order was undone: the order is open again."""
    get_db().run("UPDATE orders SET status = 'gata', closed_at = NULL, sale_id = NULL WHERE sale_id = ?", (sale_id,))


# ── prints, reported by the printer itself ───────────────────────────

def print_ended(job: str, result: str, ended: str, minutes: int | None, grams: int | None) -> dict:
    """Keeps the print and finds the order it was for. → {"order": …} when one fits."""
    o = best(make_key(job.replace("_", " ").replace("-", " ")), [{**o, "key": make_key(o["what"])} for o in orders() if o["status"] == "de făcut"]) if job else None
    get_db().insert("prints", {"job": job, "result": result, "ended": ended, "minutes": minutes, "grams": grams, "order_id": o["id"] if o else None})
    return {"order": o}


def prints(limit: int = 10) -> list[dict]:
    return get_db().all("SELECT p.*, o.what AS order_what FROM prints p LEFT JOIN orders o ON o.id = p.order_id ORDER BY p.id DESC LIMIT ?", (limit,))


def print_stats(since: str, until: str = "9999") -> dict:
    r = get_db().one("SELECT COUNT(*) n, COALESCE(SUM(minutes), 0) m, COALESCE(SUM(grams), 0) g, COALESCE(SUM(result = 'gata'), 0) ok FROM prints "
                     "WHERE substr(ended, 1, 10) BETWEEN ? AND ?", (since, until))
    return {"count": r["n"], "minutes": r["m"], "grams": r["g"], "ok": r["ok"]}


def overview(project: str) -> dict:
    """For the project page: only what somebody is waiting for."""
    return {"orders": orders(project), "closed": orders(project, closed=5)}


def waiting_days(o: dict) -> int:
    since = get_db().scalar("SELECT ready_at FROM orders WHERE id = ?", (o["id"],))
    return (clock.now() - datetime.fromisoformat(since)).days if since else 0
