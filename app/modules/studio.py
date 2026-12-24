"""Things made for other people: orders, filament and what a print really costs. Works with the printer when it is linked."""
from __future__ import annotations

import math
from datetime import date, datetime

from app.core import clock, prefs
from app.core.db import get_db
from app.core.match import best, make_key
from app.core.money import fmt, to_minor
from app.core.tools import ToolError, tool
from app.core.when import ascii_, parse_day
from app.modules.dates import in_days

OPEN = ("de făcut", "gata")
LOW_PCT = 15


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


# ── filament ────────────────────────────────────────────────────────

def filament() -> list[dict]:
    """What is loaded (read from the printer) and what is on the shelf (said by him)."""
    from app.modules import printer
    out = [{"id": None, "name": t["name"], "color": t["color"], "grams_left": t["grams_left"], "pct": t["pct"], "loaded": True, "low": t["pct"] is not None and t["pct"] <= LOW_PCT}
           for t in printer.trays()]
    for s in get_db().all("SELECT * FROM spools WHERE archived = 0 ORDER BY name"):
        pct = round(100 * s["grams_left"] / s["grams"]) if s["grams"] else 0
        out.append({"id": s["id"], "name": s["name"], "color": None, "grams_left": s["grams_left"], "pct": pct, "loaded": False, "low": pct <= LOW_PCT,
                    "cost_minor": s["cost_minor"]})
    return out


@tool("filament_list", "Filamentul: ce e în imprimantă acum și ce e pe raft, câte grame mai sunt.")
def filament_list() -> dict:
    rows = filament()
    return {"spools": rows, "message": "; ".join(f"{r['name']}: " + (f"{r['grams_left']} g" if r["grams_left"] is not None else "nu știu cât mai e")
                                                  + (" (în imprimantă)" if r["loaded"] else "") for r in rows) or "Nu știu niciun filament încă."}


@tool("filament_add", "O rolă nouă de filament pe raft. Cu `cost` și `paid=true` notează și cheltuiala la Print 3D.",
      {"name": {"type": "string", "description": "material și culoare: „PETG negru”"}, "grams": {"type": "integer"}, "cost": {"type": "number"},
       "paid": {"type": "boolean"}}, required=["name"])
def filament_add(name: str, grams: int = 1000, cost: float | None = None, paid: bool = False) -> dict:
    if not 1 <= int(grams) <= 20000:
        raise ToolError("Câte grame are rola?")
    sid = get_db().insert("spools", {"name": name.strip()[:80], "grams": int(grams), "grams_left": int(grams),
                                     "cost_minor": to_minor(cost) if cost else None, "created_at": clock.iso(clock.now())})
    msg = f"Pe raft: {name.strip()}, {grams} g."
    if paid and cost:
        from app.modules.finance import add_transaction
        msg += " " + add_transaction(cost, "out", f"filament {name.strip()}", project="print3d")["message"]
    return {"message": msg, "id": sid}


@tool("filament_use", "Scade din rola de pe raft („am folosit 120 g din PETG negru”) sau spune cât mai e (left). left=0 = s-a terminat.",
      {"name": {"type": "string"}, "id": {"type": "integer"}, "grams": {"type": "integer"}, "left": {"type": "integer"}})
def filament_use(name: str = "", id: int | None = None, grams: int | None = None, left: int | None = None) -> dict:
    db = get_db()
    rows = db.all("SELECT * FROM spools WHERE archived = 0")
    words = set(ascii_(name).split())
    hit = [s for s in rows if s["id"] == id] if id is not None else [s for s in rows if words and words <= set(ascii_(s["name"]).split())]
    if len(hit) != 1:
        raise ToolError("Care rolă? " + "; ".join(f"#{s['id']} {s['name']}" for s in hit[:6]) if hit else "Nu am rola asta pe raft.")
    s = hit[0]
    if grams is None and left is None:
        raise ToolError("Câte grame?")
    now = max(0, int(left) if left is not None else s["grams_left"] - int(grams or 0))
    db.update("spools", s["id"], {"grams_left": now, "archived": int(now == 0), "grams": max(s["grams"], now)})
    return {"message": f"{s['name']}: " + (f"mai sunt {now} g." if now else "s-a terminat, am scos-o de pe raft.")}


# ── what a print costs ──────────────────────────────────────────────

def lei_kg() -> float:
    """The price he really pays: the average of the spools he told the price of, else the number in Settings."""
    r = get_db().one("SELECT SUM(cost_minor) c, SUM(grams) g FROM spools WHERE cost_minor IS NOT NULL")
    return r["c"] / 100 / r["g"] * 1000 if r and r["g"] else float(prefs.get("filament_lei_kg"))


def cost_minor(grams: float, minutes: float) -> int:
    kwh = prefs.get("printer_watts") / 1000 * minutes / 60
    return to_minor(grams / 1000 * lei_kg() + kwh * prefs.get("kwh_lei"))


@tool("print_price", "Cât costă de fapt un print și cu cât să-l vândă, din grame și ore („cât cer pe un suport de 80 g, 4 ore?”).",
      {"grams": {"type": "number"}, "hours": {"type": "number"}, "pieces": {"type": "integer", "description": "câte bucăți ies din atât"},
       "extra": {"type": "number", "description": "alte costuri în lei: magneți, cutie"}}, required=["grams", "hours"])
def print_price(grams: float, hours: float, pieces: int = 1, extra: float = 0) -> dict:
    if grams <= 0 or hours < 0 or pieces < 1:
        raise ToolError("Am nevoie de grame și ore.")
    cost = (cost_minor(grams, hours * 60) + to_minor(extra)) / pieces
    ask = math.ceil(cost * prefs.get("price_markup") / 500) * 500
    return {"cost_minor": round(cost), "price_minor": ask, "profit_minor": round(ask - cost),
            "message": f"Te costă {fmt(round(cost))} bucata (filament la {lei_kg():.0f} lei/kg și curent). Aș cere {fmt(ask)}, adică {fmt(round(ask - cost), sign=True)} la fiecare."}


# ── the printer talks to the orders ─────────────────────────────────

def print_ended(job: str, result: str, ended: str, minutes: int | None, grams: int | None) -> dict:
    """Keeps the print and finds the order it was for. → {"order": …} when one fits."""
    o = best(make_key(job.replace("_", " ").replace("-", " ")), [{**o, "key": make_key(o["what"])} for o in orders() if o["status"] == "de făcut"]) if job else None
    get_db().insert("prints", {"job": job, "result": result, "ended": ended, "minutes": minutes, "grams": grams, "order_id": o["id"] if o else None})
    return {"order": o, "cost_minor": cost_minor(grams, minutes or 0) if grams else None}


def prints(limit: int = 10) -> list[dict]:
    return get_db().all("SELECT p.*, o.what AS order_what FROM prints p LEFT JOIN orders o ON o.id = p.order_id ORDER BY p.id DESC LIMIT ?", (limit,))


def print_stats(since: str, until: str = "9999") -> dict:
    r = get_db().one("SELECT COUNT(*) n, COALESCE(SUM(minutes), 0) m, COALESCE(SUM(grams), 0) g, COALESCE(SUM(result = 'gata'), 0) ok FROM prints "
                     "WHERE substr(ended, 1, 10) BETWEEN ? AND ?", (since, until))
    return {"count": r["n"], "minutes": r["m"], "grams": r["g"], "ok": r["ok"]}


def overview(project: str) -> dict:
    """For the project page. Filament and prints belong only to the printing project."""
    mine = project == "print3d"
    month = clock.today().replace(day=1).isoformat()
    return {"orders": orders(project), "closed": orders(project, closed=5), "filament": filament() if mine else [], "prints": prints(6) if mine else [],
            "print_month": print_stats(month) if mine else None}


def waiting_days(o: dict) -> int:
    since = get_db().scalar("SELECT ready_at FROM orders WHERE id = ?", (o["id"],))
    return (clock.now() - datetime.fromisoformat(since)).days if since else 0
