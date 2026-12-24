"""Money: accounts, transactions, transfers, stock & sales, debts, projects, goal."""
from __future__ import annotations

import json
import re
import secrets
from datetime import date, timedelta

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_db
from app.core.money import eur_to_ron_minor, fmt, ron_to_eur_minor, to_minor
from app.core.tools import ToolContext, ToolError, tool
from app.core.when import ascii_, parse_day

# kinds that are just money moving around, not income/expense
NEUTRAL_KINDS = ("transfer",)


def _norm(s: str) -> str:
    return " ".join(ascii_(s).split())


# keyword → (category, project slug)
KEYWORDS: list[tuple[tuple[str, ...], str, str | None]] = [
    (("filament", "pla", "petg", "bambu", "nozzle", "duza", "print", "imprimant"), "materiale", "print3d"),
    (("booster", "pokemon", "etb", "carti", "tcg", "pack"), "marfă", "pokemon"),
    (("haine", "geaca", "tricou", "hanorac", "blugi", "adidasi", "vinted haine"), "marfă", "haine"),
    (("moviris", "ochelari", "rame", "lentile"), "moviris", "moviris"),
    (("cycling", "spinning", "curs", "clasa", "bicicleta"), "cursuri", "cycling"),
    (("mancare", "pranz", "cina", "kebab", "pizza", "shaorma", "restaurant", "glovo", "tazz", "bolt food"), "mâncare", "personal"),
    (("film", "cinema", "concert", "teatru", "bere", "club", "steam", "joc"), "distracție", "personal"),
    (("lidl", "kaufland", "carrefour", "profi", "penny", "mega", "cumparaturi", "supermarket"), "cumpărături", "personal"),
    (("benzina", "motorina", "taxi", "uber", "bolt", "autobuz", "bilet", "transport", "parcare"), "transport", "personal"),
    (("sala", "abonament sala", "proteina", "creatina", "suplimente"), "sală", "personal"),
    (("chirie", "curent", "gaz", "internet", "telefon", "utilitati"), "casă", "personal"),
    (("netflix", "spotify", "claude", "abonament", "icloud", "youtube"), "abonamente", "personal"),
    (("ambalaj", "cutii", "plic", "curier", "fan", "sameday", "posta", "livrare"), "livrare", None),
    (("salariu", "plata", "factura"), "venit", None),
]


_ENDINGS = r"(?:a|e|i|le|lor|ei|ii|ul|ului|uri|urile|ele|elor|at|are)?"


def _mentions(text: str, keyword: str) -> bool:
    """Whole words with Romanian endings: "gaz" is not in "magazin", "pla" is not in "plata"."""
    if " " in keyword or len(keyword) <= 5:
        return re.search(rf"\b{re.escape(keyword)}{_ENDINGS}\b", text) is not None
    return re.search(rf"\b{re.escape(keyword[:-1])}", text) is not None   # proteina ~ proteine, chirie ~ chiria


def infer_category(text: str, direction: str = "out") -> tuple[str | None, str | None]:
    t = _norm(text)
    for words, cat, proj in KEYWORDS:
        if cat == "venit" and direction == "out":
            continue
        if any(_mentions(t, w) for w in words):
            return cat, proj
    return None, None


# ── lookups ──────────────────────────────────────────────────────────

def _find_account(name: str | None) -> dict:
    db = get_db()
    accounts = db.all("SELECT * FROM accounts WHERE archived = 0 ORDER BY sort, id")
    if not accounts:
        aid = db.insert("accounts", {"name": "Cash", "kind": "cash"})
        return db.one("SELECT * FROM accounts WHERE id = ?", (aid,))
    if not name:
        default = db.kv_get("finance.default_account")
        return next((a for a in accounts if a["id"] == default), accounts[0])
    n = _norm(name)
    for a in accounts:
        if _norm(a["name"]) == n:
            return a
    for a in accounts:
        if n in _norm(a["name"]) or _norm(a["name"]) in n:
            return a
    aliases = {"card": ("card", "bank", "revolut"), "cash": ("cash",), "numerar": ("cash",)}
    for key, kinds in aliases.items():
        if key in n:
            for a in accounts:
                if a["kind"] in kinds:
                    return a
    raise ToolError(f"Nu găsesc contul „{name}”. Am: {', '.join(a['name'] for a in accounts)}.")


def _find_project(slug_or_name: str | None) -> dict | None:
    if not slug_or_name:
        return None
    db = get_db()
    n = _norm(slug_or_name).replace(" ", "")
    for p in db.all("SELECT * FROM projects"):
        if n in (_norm(p["slug"]), _norm(p["name"]).replace(" ", "")):
            return p
    for p in db.all("SELECT * FROM projects"):
        if n in _norm(p["name"]).replace(" ", "") or _norm(p["slug"]) in n:
            return p
    return None


def _guess_project(slug: str | None) -> dict | None:
    """The project the words point to, unless he put that project away."""
    p = _find_project(slug)
    return p if p and not p["archived"] else None


def fx_rate_milli(day: str | None = None) -> int:
    """RON per EUR × 1000 for a date: cached BNR value or configured fallback."""
    db = get_db()
    day = day or clock.today().isoformat()
    v = db.kv_get(f"fx:{day}")
    if v:
        return int(v)
    latest = db.scalar("SELECT value FROM kv WHERE key LIKE 'fx:%' ORDER BY key DESC LIMIT 1")
    if latest:
        return int(json.loads(latest))
    return int(round(get_settings().eur_ron_fallback * 1000))


def set_fx_rate(day: str, ron_per_eur: float) -> None:
    get_db().kv_set(f"fx:{day}", int(round(ron_per_eur * 1000)))


def balance(account_id: int) -> int:
    return get_db().scalar(
        "SELECT COALESCE(SUM(CASE direction WHEN 'in' THEN amount_minor ELSE -amount_minor END), 0) "
        "FROM transactions WHERE account_id = ? AND deleted_at IS NULL", (account_id,)) or 0


def _record_undo(label: str, inverse: dict) -> None:
    get_db().insert("undo_log", {"ts": clock.iso(clock.now()), "label": label, "inverse": json.dumps(inverse)})


def _tx_line(tx: dict, account: dict, project: dict | None) -> str:
    sign = "+" if tx["direction"] == "in" else "−"
    parts = [f"{sign}{fmt(tx['amount_minor'], tx['currency'])}"]
    if tx.get("note"):
        parts.append(tx["note"])
    if project and project["slug"] != "personal":
        parts.append(project["name"])
    parts.append(account["name"])
    return " · ".join(parts)


# ── tools ────────────────────────────────────────────────────────────

@tool("finance_add_transaction",
      "Adaugă o cheltuială (direction=out) sau o încasare (direction=in). Suma în lei implicit.",
      {"amount": {"type": "number", "description": "suma, ex. 45.5"},
       "direction": {"type": "string", "enum": ["in", "out"]},
       "note": {"type": "string", "description": "pe ce / de la cine"},
       "account": {"type": "string", "description": "numele contului (Cash, Card, Revolut…)"},
       "currency": {"type": "string", "enum": ["RON", "EUR"]},
       "category": {"type": "string"},
       "project": {"type": "string", "description": "pokemon, haine, print3d, moviris, cycling, personal"},
       "date": {"type": "string", "description": "YYYY-MM-DD, implicit azi"}},
      required=["amount", "direction"], fast=True)
def add_transaction(amount: float, direction: str, note: str = "", account: str | None = None,
                    currency: str | None = None, category: str | None = None, project: str | None = None,
                    date: str | None = None, kind: str = "normal", ctx: ToolContext | None = None,
                    _undo: bool = True, _bill: bool = True) -> dict:
    db = get_db()
    if direction not in ("in", "out"):
        raise ToolError("direction trebuie să fie „in” sau „out”.")
    minor = to_minor(amount)
    if minor <= 0:
        raise ToolError("Suma trebuie să fie mai mare ca zero.")
    acc = _find_account(account)
    day = _day(date)
    rate = fx_rate_milli(day)
    cur = (currency or acc["currency"]).upper()
    stored_note = (note or "").strip()
    if cur != acc["currency"]:
        orig = fmt(minor, cur)
        minor = _convert(minor, cur, acc["currency"], rate)
        stored_note = f"{stored_note} ({orig})".strip()
        cur = acc["currency"]
    g_cat, g_proj = infer_category(note or "", direction)
    proj = _find_project(project) or _guess_project(g_proj) or _find_project("personal")
    row = {
        "account_id": acc["id"], "direction": direction, "amount_minor": minor, "currency": cur,
        "fx_rate_milli": rate, "kind": kind, "category": category or g_cat, "project_id": proj["id"] if proj else None,
        "note": stored_note, "date": day, "source": (ctx.channel if ctx else "web"),
    }
    if kind == "normal" and row["source"] != "phone":
        from app.modules import phone
        same = phone.said_too(direction, minor, cur, day)
        if same:
            before = {k: same[k] for k in ("note", "category", "project_id")}
            db.update("transactions", same["id"], {"note": stored_note or same["note"], "category": row["category"] or same["category"],
                                                   "project_id": row["project_id"] if project or g_proj else same["project_id"]})
            phone.named(same["pid"])
            line = _tx_line({**row, "id": same["id"], "note": stored_note or same["note"]}, acc, proj)
            if _undo:
                _record_undo(line, {"table": "update", "id": same["id"], "before": before})
            return {"message": f"{line}. O aveam deja de pe telefon, am completat-o.", "transaction_id": same["id"],
                    "balance": fmt(balance(acc["id"]), acc["currency"])}
    tid = db.insert("transactions", row)
    row["id"] = tid
    line = _tx_line(row, acc, proj)
    if _undo:
        _record_undo(line, {"table": "transactions", "ids": [tid]})
    if _bill and kind == "normal":
        from app.modules import bills
        paid = bills.seen(tid, note or "", direction)
        line += f". Am trecut și „{paid}” ca plătit" if paid and direction == "out" else ""
    return {"message": f"{line}. Scrie „anulează” dacă am greșit.", "transaction_id": tid,
            "balance": fmt(balance(acc["id"]), acc["currency"])}


def _now() -> str:
    return clock.iso(clock.now())


def _live_tx(id: int) -> dict:
    tx = get_db().one("SELECT * FROM transactions WHERE id = ? AND deleted_at IS NULL", (id,))
    if not tx:
        raise ToolError("Nu găsesc tranzacția.")
    return tx


def _remove_sale(sale_id: int) -> dict:
    """Take a sale back: its money and the stock it used. → what undo needs to put it back."""
    db = get_db()
    sale = db.one("SELECT * FROM sales WHERE id = ?", (sale_id,))
    ids = [r["id"] for r in db.all("SELECT id FROM transactions WHERE sale_id = ? AND deleted_at IS NULL", (sale_id,))]
    for i in ids:
        db.update("transactions", i, {"deleted_at": _now()})
    taken = 0
    if sale and sale["item_id"]:
        item = db.one("SELECT * FROM items WHERE id = ?", (sale["item_id"],))
        if item:
            taken = round(sale["cost_total_minor"] / item["unit_cost_minor"]) if item["unit_cost_minor"] else sale["qty"]
            taken = min(taken, item["quantity"] - item["qty_remaining"])
            db.update("items", item["id"], {"qty_remaining": item["qty_remaining"] + taken})
    db.run("DELETE FROM sales WHERE id = ?", (sale_id,))
    from app.modules import studio
    studio.sale_removed(sale_id)
    return {"table": "restore", "ids": ids, "sale": sale, "taken": taken}


def _remove_item(item_id: int) -> dict:
    """Take a stock purchase back, unless part of it is already sold."""
    db = get_db()
    item = db.one("SELECT * FROM items WHERE id = ?", (item_id,))
    if db.scalar("SELECT COUNT(*) FROM sales WHERE item_id = ?", (item_id,)):
        raise ToolError(f"Din „{item['name']}” ai vândut deja ceva. Anulează întâi vânzarea.")
    ids = [r["id"] for r in db.all("SELECT id FROM transactions WHERE item_id = ? AND deleted_at IS NULL", (item_id,))]
    for i in ids:
        db.update("transactions", i, {"deleted_at": _now(), "item_id": None})
    db.run("DELETE FROM items WHERE id = ?", (item_id,))
    return {"table": "restore", "ids": ids, "item": item}


def _undo(inv: dict) -> None:
    db = get_db()
    kind = inv["table"]
    if kind == "transactions":
        for i in inv["ids"]:
            db.update("transactions", i, {"deleted_at": _now()})
    elif kind == "sale":
        _remove_sale(inv["sale_id"])
    elif kind == "item":
        _remove_item(inv["item_id"])
    elif kind == "settle":
        db.update("sales", inv["sale_id"], {"status": "pending", "settled_at": None})
        db.update("transactions", inv["id"], {"deleted_at": _now()})
    elif kind == "update":
        db.update("transactions", inv["id"], inv["before"])
        _follow_amount(_live_tx(inv["id"]))
    elif kind == "debt":
        if inv.get("tx"):
            db.update("transactions", inv["tx"], {"deleted_at": _now()})
        if inv.get("settled"):
            db.update("debts", inv["id"], {"settled_at": None})
        else:
            db.run("DELETE FROM debts WHERE id = ?", (inv["id"],))
    elif kind == "restore":
        if inv.get("item"):
            db.insert("items", inv["item"])
        if inv.get("sale"):
            db.insert("sales", inv["sale"])
            if inv.get("taken"):
                db.run("UPDATE items SET qty_remaining = MAX(0, qty_remaining - ?) WHERE id = ?", (inv["taken"], inv["sale"]["item_id"]))
        for i in inv["ids"]:
            db.update("transactions", i, {"deleted_at": None, **({"item_id": inv["item"]["id"]} if inv.get("item") else {})})


@tool("finance_undo_last", "Anulează ultima acțiune de bani (tranzacție, transfer, vânzare, ștergere, modificare).", fast=True)
def undo_last() -> dict:
    db = get_db()
    u = db.one("SELECT * FROM undo_log WHERE undone = 0 ORDER BY id DESC LIMIT 1")
    if not u:
        raise ToolError("Nu am nimic de anulat.")
    with db.tx():
        _undo(json.loads(u["inverse"]))
        db.run("UPDATE undo_log SET undone = 1 WHERE id = ?", (u["id"],))
    return {"message": f"Am anulat: {u['label']}."}


@tool("finance_delete_transaction", "Șterge o mișcare de bani după id. Un transfer dispare din ambele conturi; o vânzare pune "
      "produsul înapoi în stoc. Se poate anula.", {"id": {"type": "integer"}}, required=["id"])
def delete_transaction(id: int) -> dict:
    db = get_db()
    tx = _live_tx(id)
    label = f"{fmt(tx['amount_minor'], tx['currency'])} {tx['note']}".strip()
    with db.tx():
        if tx["sale_id"]:
            inverse = _remove_sale(tx["sale_id"])
        elif tx["kind"] == "invest" and tx["item_id"]:
            inverse = _remove_item(tx["item_id"])
        else:
            ids = [tx["id"]]
            if tx["transfer_ref"]:
                ids = [r["id"] for r in db.all("SELECT id FROM transactions WHERE transfer_ref = ? AND deleted_at IS NULL",
                                               (tx["transfer_ref"],))]
            for i in ids:
                db.update("transactions", i, {"deleted_at": _now()})
            inverse = {"table": "restore", "ids": ids}
        _record_undo(f"ștergerea „{label}”", inverse)
    return {"message": f"Am șters {label}."}


def _follow_amount(tx: dict) -> None:
    """The sale or the stock behind a transaction keeps the same numbers."""
    db = get_db()
    if tx["sale_id"]:
        s = db.one("SELECT * FROM sales WHERE id = ?", (tx["sale_id"],))
        if s:
            total = tx["amount_minor"] + s["fees_minor"]
            db.update("sales", s["id"], {"total_minor": total, "unit_price_minor": total // max(1, s["qty"]),
                                         "profit_minor": tx["amount_minor"] - s["cost_total_minor"]})
    elif tx["kind"] == "invest" and tx["item_id"]:
        item = db.one("SELECT * FROM items WHERE id = ?", (tx["item_id"],))
        if item:
            db.update("items", item["id"], {"unit_cost_minor": tx["amount_minor"] // max(1, item["quantity"]),
                                            "project_id": tx["project_id"]})


@tool("finance_update_transaction", "Modifică o tranzacție (sumă, notă, categorie, proiect, dată, cont, intrare/ieșire).",
      {"id": {"type": "integer"}, "amount": {"type": "number"}, "note": {"type": "string"},
       "category": {"type": "string"}, "project": {"type": "string"}, "date": {"type": "string"},
       "account": {"type": "string"}, "direction": {"type": "string", "enum": ["in", "out"]}}, required=["id"])
def update_transaction(id: int, amount: float | None = None, note: str | None = None, category: str | None = None,
                       project: str | None = None, date: str | None = None, account: str | None = None,
                       direction: str | None = None) -> dict:
    db = get_db()
    tx = _live_tx(id)
    ch: dict = {}
    if amount is not None:
        ch["amount_minor"] = to_minor(amount)
        if ch["amount_minor"] <= 0:
            raise ToolError("Suma trebuie să fie mai mare ca zero.")
    if note is not None:
        ch["note"] = note.strip()
    if category is not None:
        ch["category"] = category or None
    if project is not None:
        p = _find_project(project)
        if not p:
            raise ToolError(f"Nu știu proiectul „{project}”.")
        ch["project_id"] = p["id"]
    if date is not None:
        ch["date"] = _day(date)
    if direction is not None and direction != tx["direction"]:
        if direction not in ("in", "out") or tx["kind"] != "normal":
            raise ToolError("La mișcarea asta nu pot schimba sensul.")
        ch["direction"] = direction
    if account is not None:
        acc = _find_account(account)
        if acc["id"] != tx["account_id"]:
            ch["account_id"] = acc["id"]
            if acc["currency"] != tx["currency"]:
                ch["currency"] = acc["currency"]
                ch.setdefault("amount_minor", _convert(tx["amount_minor"], tx["currency"], acc["currency"],
                                                       tx["fx_rate_milli"] or fx_rate_milli(tx["date"])))
    ch = {k: v for k, v in ch.items() if v != tx[k]}
    if tx["transfer_ref"] and ch.keys() & {"amount_minor", "account_id", "date"}:
        raise ToolError("E un transfer între două conturi: șterge-l și fă-l din nou.")
    if not ch:
        return {"message": "Nu era nimic de schimbat."}
    with db.tx():
        db.update("transactions", id, ch)
        _follow_amount({**tx, **ch})
        _record_undo(f"modificarea la {tx['note'] or fmt(tx['amount_minor'], tx['currency'])}",
                     {"table": "update", "id": id, "before": {k: tx[k] for k in ch}})
    return {"message": "Am modificat tranzacția."}


def _day(d: str | None) -> str:
    """'ieri', '15.12', ISO → YYYY-MM-DD"""
    return parse_day(d).isoformat() if d else clock.today().isoformat()


def _convert(minor: int, src: str, dst: str, rate: int) -> int:
    if src == dst:
        return minor
    return eur_to_ron_minor(minor, rate) if src == "EUR" else ron_to_eur_minor(minor, rate)


@tool("finance_transfer", "Mută bani între conturi (nu e cheltuială). Suma e în moneda contului din care pleacă; "
      "între lei și euro se schimbă la cursul zilei, sau dă `received` cu suma care a ajuns.",
      {"amount": {"type": "number"}, "from_account": {"type": "string"}, "to_account": {"type": "string"},
       "received": {"type": "number", "description": "suma ajunsă, dacă monedele diferă și o știi"},
       "note": {"type": "string"}, "date": {"type": "string"}},
      required=["amount", "from_account", "to_account"])
def transfer(amount: float, from_account: str, to_account: str, note: str = "", date: str | None = None,
             received: float | None = None) -> dict:
    db = get_db()
    src, dst = _find_account(from_account), _find_account(to_account)
    if src["id"] == dst["id"]:
        raise ToolError("Conturile sunt identice.")
    minor = to_minor(amount)
    day = _day(date)
    rate = fx_rate_milli(day)
    arrived = to_minor(received) if received and src["currency"] != dst["currency"] else \
        _convert(minor, src["currency"], dst["currency"], rate)
    if minor <= 0 or arrived <= 0:
        raise ToolError("Suma trebuie să fie mai mare ca zero.")
    ref = f"tr_{clock.now():%Y%m%d%H%M%S}_{secrets.token_hex(4)}"
    common = {"kind": "transfer", "date": day, "transfer_ref": ref, "fx_rate_milli": rate}
    with db.tx():
        a = db.insert("transactions", {"account_id": src["id"], "direction": "out", "amount_minor": minor,
                                       "currency": src["currency"], "note": note or f"→ {dst['name']}", **common})
        b = db.insert("transactions", {"account_id": dst["id"], "direction": "in", "amount_minor": arrived,
                                       "currency": dst["currency"], "note": note or f"← {src['name']}", **common})
        text = fmt(minor, src["currency"]) + (f" ({fmt(arrived, dst['currency'])})" if src["currency"] != dst["currency"] else "")
        _record_undo(f"transfer {text} {src['name']} → {dst['name']}", {"table": "transactions", "ids": [a, b]})
    return {"message": f"Am mutat {text} din {src['name']} în {dst['name']}."}


@tool("finance_accounts", "Listează conturile cu soldurile lor.", fast=True)
def accounts() -> dict:
    db = get_db()
    rows = db.all("SELECT * FROM accounts WHERE archived = 0 ORDER BY sort, id")
    out = [{"id": a["id"], "name": a["name"], "kind": a["kind"], "currency": a["currency"],
            "color": a["color"], "balance_minor": balance(a["id"])} for a in rows]
    rate = fx_rate_milli()
    total = sum(_convert(a["balance_minor"], a["currency"], "RON", rate) for a in out)
    return {"accounts": out, "total_minor": total,
            "message": "; ".join(f"{a['name']} {fmt(a['balance_minor'], a['currency'])}" for a in out) or "Niciun cont."}


@tool("finance_add_account", "Creează un cont nou (cash, card, revolut…).",
      {"name": {"type": "string"}, "kind": {"type": "string"}, "currency": {"type": "string"},
       "opening_balance": {"type": "number"}}, required=["name"])
def add_account(name: str, kind: str = "cash", currency: str = "RON", opening_balance: float = 0) -> dict:
    db = get_db()
    if db.one("SELECT id FROM accounts WHERE name = ?", (name,)):
        raise ToolError("Există deja un cont cu numele ăsta.")
    aid = db.insert("accounts", {"name": name, "kind": kind, "currency": currency.upper()})
    if opening_balance:
        db.insert("transactions", {"account_id": aid, "direction": "in" if opening_balance > 0 else "out",
                                   "amount_minor": abs(to_minor(opening_balance)), "currency": currency.upper(),
                                   "kind": "adjust", "note": "sold inițial", "date": clock.today().isoformat()})
    return {"message": f"Am creat contul {name}.", "id": aid}


@tool("finance_adjust_balance", "Corectează soldul unui cont la o valoare reală (creează o ajustare).",
      {"account": {"type": "string"}, "actual_balance": {"type": "number"}}, required=["account", "actual_balance"])
def adjust_balance(account: str, actual_balance: float) -> dict:
    db = get_db()
    acc = _find_account(account)
    diff = to_minor(actual_balance) - balance(acc["id"])
    if diff == 0:
        return {"message": f"{acc['name']} e deja la {fmt(balance(acc['id']), acc['currency'])}."}
    tid = db.insert("transactions", {"account_id": acc["id"], "direction": "in" if diff > 0 else "out",
                                     "amount_minor": abs(diff), "currency": acc["currency"], "kind": "adjust",
                                     "note": "ajustare sold", "date": clock.today().isoformat()})
    _record_undo(f"ajustare {acc['name']}", {"table": "transactions", "ids": [tid]})
    return {"message": f"Am corectat {acc['name']} la {fmt(to_minor(actual_balance), acc['currency'])} "
                       f"({fmt(diff, acc['currency'], sign=True)})."}


@tool("finance_list_transactions", "Listează tranzacții (filtre opționale).",
      {"days": {"type": "integer"}, "project": {"type": "string"}, "account": {"type": "string"},
       "query": {"type": "string"}, "limit": {"type": "integer"}})
def list_transactions(days: int | None = None, project: str | None = None, account: str | None = None,
                      query: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    db = get_db()
    where, params = ["t.deleted_at IS NULL"], []
    if days:
        where.append("t.date >= ?")
        params.append((clock.today() - timedelta(days=days)).isoformat())
    if project:
        p = _find_project(project)
        if p:
            where.append("t.project_id = ?")
            params.append(p["id"])
    if account:
        where.append("t.account_id = ?")
        params.append(_find_account(account)["id"])
    if query:
        where.append("(plain(t.note) LIKE ? OR plain(t.category) LIKE ? OR plain(p.name) LIKE ?)")
        params += [f"%{_norm(query)}%"] * 3
    rows = db.all(
        f"""SELECT t.id, t.date, t.direction, t.amount_minor, t.currency, t.kind, t.category, t.note,
                   t.source, t.sale_id, t.item_id, t.transfer_ref, a.name AS account, p.slug AS project, p.name AS project_name
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            LEFT JOIN projects p ON p.id = t.project_id
            WHERE {' AND '.join(where)} ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?""",
        (*params, limit, offset))
    return {"transactions": rows, "message": f"{len(rows)} tranzacții."}


# ── stock & sales ───────────────────────────────────────────────────

@tool("finance_buy_stock", "Notează marfă cumpărată pentru revânzare. Stocul stă mereu într-un proiect (Pokémon, Haine…). "
      "Scade banii din cont.",
      {"name": {"type": "string"}, "total_cost": {"type": "number"}, "quantity": {"type": "integer"},
       "project": {"type": "string"}, "account": {"type": "string"}, "estimated_unit_value": {"type": "number"},
       "date": {"type": "string"}}, required=["name", "total_cost"])
def buy_stock(name: str, total_cost: float, quantity: int = 1, project: str | None = None, account: str | None = None,
              estimated_unit_value: float | None = None, date: str | None = None) -> dict:
    db = get_db()
    qty = max(1, int(quantity))
    cost = to_minor(total_cost)
    unit = cost // qty
    _, g_proj = infer_category(name)
    proj = _find_project(project) or _guess_project(g_proj)
    if not proj or proj.get("kind") == "personal":
        names = ", ".join(p["name"] for p in business_projects())
        raise ToolError(f"Pentru ce proiect e marfa „{name}”? Am: {names}.")
    if cost <= 0:
        raise ToolError("Cât a costat? Suma trebuie să fie mai mare ca zero.")
    acc = _find_account(account)
    day = _day(date)
    with db.tx():
        iid = db.insert("items", {"name": name, "project_id": proj["id"], "quantity": qty, "qty_remaining": qty,
                                  "unit_cost_minor": unit,
                                  "estimated_value_minor": to_minor(estimated_unit_value) if estimated_unit_value else unit,
                                  "date_bought": day})
        db.insert("transactions", {"account_id": acc["id"], "direction": "out", "amount_minor": cost,
                                   "currency": acc["currency"], "kind": "invest", "category": "marfă",
                                   "project_id": proj["id"], "note": name, "date": day, "item_id": iid,
                                   "fx_rate_milli": fx_rate_milli(day)})
    _record_undo(f"stoc {name}", {"table": "item", "item_id": iid})
    return {"message": f"Stoc: {qty}× {name}, {fmt(cost, acc['currency'])} din {acc['name']}.", "item_id": iid}


def _find_item(name: str | None, item_id: int | None) -> dict | None:
    db = get_db()
    if item_id:
        return db.one("SELECT * FROM items WHERE id = ?", (item_id,))
    if not name:
        return None
    n = _norm(name)
    words = [w for w in n.split() if len(w) >= 3]

    def same(a: str, b: str) -> bool:  # Romanian articles: booster ~ boosterul ~ boosterele
        k = min(len(a), len(b))
        return k >= 4 and a[:k] == b[:k] and max(len(a), len(b)) - k <= 5

    best, best_score = None, 0.0
    for it in db.all("SELECT * FROM items WHERE qty_remaining > 0 ORDER BY date_bought DESC"):
        iname = _norm(it["name"])
        inames = iname.split()
        score = sum(1 for w in words if any(same(w, x) for x in inames)) / max(1, len(words))
        if n in iname or iname in n:
            score = max(score, 0.9)
        if score > best_score:
            best, best_score = it, score
    return best if best_score >= 0.5 else None


@tool("finance_sell", "Notează o vânzare. Leagă de produsul din stoc dacă există; calculează profitul.",
      {"name": {"type": "string", "description": "ce ai vândut"}, "price": {"type": "number", "description": "preț total încasat"},
       "quantity": {"type": "integer"}, "fees": {"type": "number", "description": "comisioane / livrare plătite de tine"},
       "platform": {"type": "string"}, "account": {"type": "string"}, "pending": {"type": "boolean"},
       "item_id": {"type": "integer"}, "project": {"type": "string"}, "date": {"type": "string"}},
      required=["name", "price"], fast=True)
def sell(name: str, price: float, quantity: int = 1, fees: float = 0, platform: str = "", account: str | None = None,
         pending: bool = False, item_id: int | None = None, project: str | None = None, date: str | None = None, buyer: str = "") -> dict:
    db = get_db()
    qty = max(1, int(quantity))
    total = to_minor(price)
    fee = to_minor(fees or 0)
    item = _find_item(name, item_id)
    taken = min(qty, item["qty_remaining"]) if item else 0
    cost = item["unit_cost_minor"] * taken if item else 0
    if total <= 0:
        raise ToolError("Cu cât ai vândut? Prețul trebuie să fie mai mare ca zero.")
    profit = total - fee - cost
    _, g_proj = infer_category(name)
    proj = (_find_project(project) or (db.one("SELECT * FROM projects WHERE id = ?", (item["project_id"],)) if item else None)
            or _guess_project(g_proj) or _find_project("personal"))
    acc = _find_account(account)
    day = _day(date)
    with db.tx():
        sid = db.insert("sales", {"project_id": proj["id"] if proj else None, "item_id": item["id"] if item else None, "name": item["name"] if item else name,
                                  "qty": qty, "unit_price_minor": total // qty, "total_minor": total, "fees_minor": fee,
                                  "cost_total_minor": cost, "profit_minor": profit,
                                  "status": "pending" if pending else "settled", "platform": platform or "", "buyer": buyer,
                                  "date_sold": day, "account_id": acc["id"],
                                  "settled_at": None if pending else day})
        if item:
            db.run("UPDATE items SET qty_remaining = qty_remaining - ? WHERE id = ?", (taken, item["id"]))
        if not pending:
            db.insert("transactions", {"account_id": acc["id"], "direction": "in", "amount_minor": total - fee,
                                       "currency": acc["currency"], "kind": "sale", "category": "vânzări",
                                       "project_id": proj["id"], "note": f"{name}" + (f" ({platform})" if platform else ""),
                                       "date": day, "sale_id": sid, "item_id": item["id"] if item else None,
                                       "fx_rate_milli": fx_rate_milli(day)})
    _record_undo(f"vânzare {name}", {"table": "sale", "sale_id": sid})
    msg = f"Vândut {name} cu {fmt(total)}"
    if platform:
        msg += f" pe {platform}"
    if item:
        msg += f", profit {fmt(profit, sign=True)}"
        if taken < qty:
            msg += f" (în stoc mai erau doar {taken})"
    else:
        msg += " (nu l-am găsit în stoc, deci profitul e tot prețul)"
    if pending:
        msg += ", aștept banii"
    return {"message": msg + ".", "sale_id": sid}


@tool("finance_settle_sale", "Marchează banii unei vânzări ca încasați.", {"sale_id": {"type": "integer"},
      "account": {"type": "string"}}, required=["sale_id"])
def settle_sale(sale_id: int, account: str | None = None) -> dict:
    db = get_db()
    s = db.one("SELECT * FROM sales WHERE id = ?", (sale_id,))
    if not s or s["status"] != "pending":
        raise ToolError("Nu găsesc o vânzare în așteptare cu id-ul ăsta.")
    acc = _find_account(account) if account else db.one("SELECT * FROM accounts WHERE id = ?", (s["account_id"],))
    item = db.one("SELECT * FROM items WHERE id = ?", (s["item_id"],)) if s["item_id"] else None
    day = clock.today().isoformat()
    with db.tx():
        db.run("UPDATE sales SET status = 'settled', settled_at = ? WHERE id = ?", (day, sale_id))
        tid = db.insert("transactions", {"account_id": acc["id"], "direction": "in", "amount_minor": s["total_minor"] - s["fees_minor"],
                                   "currency": acc["currency"], "kind": "sale", "category": "vânzări",
                                   "project_id": s["project_id"] or (item["project_id"] if item else None), "note": s["name"],
                                   "date": day, "sale_id": sale_id, "fx_rate_milli": fx_rate_milli(day)})
        _record_undo(f"încasarea pentru {s['name']}", {"table": "settle", "sale_id": sale_id, "id": tid})
    return {"message": f"Am încasat {fmt(s['total_minor'] - s['fees_minor'])} pentru {s['name']}."}


@tool("finance_stock", "Stocul: ce ai pe raft, pe proiecte, cât te-a costat și de câte zile stă.",
      {"project": {"type": "string"}}, fast=True)
def stock(project: str | None = None) -> dict:
    db = get_db()
    p = _find_project(project) if project else None
    rows = db.all("""SELECT i.*, p.name AS project_name, p.slug AS project FROM items i LEFT JOIN projects p ON p.id = i.project_id
                     WHERE qty_remaining > 0 AND (? IS NULL OR i.project_id = ?) ORDER BY date_bought""",
                  (p["id"] if p else None, p["id"] if p else None))
    today = clock.today()
    for r in rows:
        try:
            r["days_in_stock"] = (today - date.fromisoformat(r["date_bought"][:10])).days
        except (TypeError, ValueError):
            r["days_in_stock"] = None
        r.pop("legacy_json", None)
    cost = sum(r["unit_cost_minor"] * r["qty_remaining"] for r in rows)
    value = sum(r["estimated_value_minor"] * r["qty_remaining"] for r in rows)
    sales = db.all("""SELECT s.id, s.name, s.qty, s.total_minor, s.fees_minor, s.profit_minor, s.status, s.platform, s.date_sold
                      FROM sales s LEFT JOIN items i ON i.id = s.item_id
                      LEFT JOIN transactions t ON t.sale_id = s.id
                      WHERE ? IS NULL OR s.project_id = ? OR (s.project_id IS NULL AND (i.project_id = ? OR t.project_id = ?))
                      GROUP BY s.id ORDER BY s.date_sold DESC, s.id DESC LIMIT 100""",
                   (p["id"] if p else None,) * 4)
    pending = sum(s["total_minor"] for s in sales if s["status"] == "pending")
    return {"items": rows, "sales": sales, "stock_cost_minor": cost, "stock_value_minor": value,
            "pending_minor": pending,
            "message": f"{sum(r['qty_remaining'] for r in rows)} bucăți pe stoc, {fmt(cost)} la cost."}


# ── debts ───────────────────────────────────────────────────────────

@tool("finance_add_debt", "Notează o datorie: cineva îmi datorează (owed_to_me) sau datorez eu (i_owe).",
      {"person": {"type": "string"}, "amount": {"type": "number"}, "direction": {"type": "string", "enum": ["owed_to_me", "i_owe"]},
       "reason": {"type": "string"},
       "account": {"type": "string", "description": "contul din care au plecat / în care au intrat banii acum, dacă s-au mutat bani"}},
      required=["person", "amount", "direction"], fast=True)
def add_debt(person: str, amount: float, direction: str, reason: str = "", account: str | None = None) -> dict:
    if direction not in ("owed_to_me", "i_owe"):
        raise ToolError("direction trebuie să fie „owed_to_me” sau „i_owe”.")
    if to_minor(amount) <= 0:
        raise ToolError("Suma trebuie să fie mai mare ca zero.")
    db = get_db()
    with db.tx():
        did = db.insert("debts", {"person": person, "direction": direction, "amount_minor": to_minor(amount),
                                  "reason": reason, "date": clock.today().isoformat()})
        tid = _debt_money(account, "out" if direction == "owed_to_me" else "in", to_minor(amount), f"împrumut {person}")
        _record_undo(f"datoria {person}", {"table": "debt", "id": did, "tx": tid})
    who = f"{person} îți datorează" if direction == "owed_to_me" else f"Îi datorezi lui {person}"
    return {"message": f"{who} {fmt(to_minor(amount))}.", "id": did}


def _debt_money(account: str | None, direction: str, ron_minor: int, note: str) -> int | None:
    """Money that moved with a debt. Not income, not spending: it changes the account, not the wealth."""
    if not account:
        return None
    acc = _find_account(account)
    rate = fx_rate_milli()
    return get_db().insert("transactions", {
        "account_id": acc["id"], "direction": direction, "amount_minor": _convert(ron_minor, "RON", acc["currency"], rate),
        "currency": acc["currency"], "kind": "transfer", "note": note, "date": clock.today().isoformat(), "fx_rate_milli": rate})


@tool("finance_settle_debt", "Marchează o datorie ca rezolvată (după id sau persoană). Cu `account`, banii intră/ies din cont.",
      {"id": {"type": "integer"}, "person": {"type": "string"},
       "account": {"type": "string", "description": "contul în care au intrat / din care au plecat banii"}})
def settle_debt(id: int | None = None, person: str | None = None, account: str | None = None) -> dict:
    db = get_db()
    if id:
        d = db.one("SELECT * FROM debts WHERE id = ? AND settled_at IS NULL", (id,))
    else:
        d = db.one("SELECT * FROM debts WHERE settled_at IS NULL AND plain(person) LIKE ? ORDER BY date LIMIT 1",
                   (f"%{_norm(person)}%",)) if person else None
    if not d:
        raise ToolError("Nu găsesc datoria.")
    with db.tx():
        db.run("UPDATE debts SET settled_at = ? WHERE id = ?", (clock.today().isoformat(), d["id"]))
        tid = _debt_money(account, "in" if d["direction"] == "owed_to_me" else "out", d["amount_minor"], f"datorie {d['person']}")
        _record_undo(f"achitarea datoriei {d['person']}", {"table": "debt", "id": d["id"], "tx": tid, "settled": True})
    return {"message": f"Rezolvat: {d['person']} {fmt(d['amount_minor'])}."}


@tool("finance_debts", "Datoriile deschise.", fast=True)
def debts() -> dict:
    rows = get_db().all("SELECT id, person, direction, amount_minor, reason, date FROM debts WHERE settled_at IS NULL ORDER BY date")
    owed = sum(r["amount_minor"] for r in rows if r["direction"] == "owed_to_me")
    owe = sum(r["amount_minor"] for r in rows if r["direction"] == "i_owe")
    return {"debts": rows, "owed_to_me_minor": owed, "i_owe_minor": owe,
            "message": f"Îți datorează alții {fmt(owed)}; datorezi {fmt(owe)}."}


# ── reports ─────────────────────────────────────────────────────────

def _period_bounds(period: str) -> tuple[str, str, str]:
    t = clock.today()
    if period == "today":
        return t.isoformat(), t.isoformat(), "azi"
    if period == "week":
        start = t - timedelta(days=t.weekday())
        return start.isoformat(), t.isoformat(), "săptămâna asta"
    if period == "last_week":
        end = t - timedelta(days=t.weekday() + 1)
        return (end - timedelta(days=6)).isoformat(), end.isoformat(), "săptămâna trecută"
    if period == "last_month":
        first = t.replace(day=1)
        end = first - timedelta(days=1)
        return end.replace(day=1).isoformat(), end.isoformat(), "luna trecută"
    if period == "year":
        return t.replace(month=1, day=1).isoformat(), t.isoformat(), "anul ăsta"
    if period == "all":
        return "0000-01-01", "9999-12-31", "de la început"
    return t.replace(day=1).isoformat(), t.isoformat(), "luna asta"


def _lei(t: str = "") -> str:
    """SQL: a transaction's amount in lei, euro ones at the rate of their day."""
    return (f"CASE {t}currency WHEN 'EUR' THEN CAST(ROUND({t}amount_minor * COALESCE({t}fx_rate_milli, {fx_rate_milli()}) "
            f"/ 1000.0) AS INTEGER) ELSE {t}amount_minor END")


def flows(start: str, end: str) -> dict:
    db = get_db()
    rows = db.all(f"""SELECT direction, kind, SUM({_lei()}) s FROM transactions
                     WHERE deleted_at IS NULL AND date BETWEEN ? AND ?
                     GROUP BY direction, kind""", (start, end))
    # same rule as the old app: income ignores transfers; spending ignores transfers and stock purchases
    inc = sum(r["s"] for r in rows if r["direction"] == "in" and r["kind"] not in NEUTRAL_KINDS + ("adjust",))
    out = sum(r["s"] for r in rows if r["direction"] == "out" and r["kind"] not in NEUTRAL_KINDS + ("invest", "adjust"))
    return {"in_minor": inc, "out_minor": out, "net_minor": inc - out}


def project_profit(start: str | None = None, end: str | None = None) -> list[dict]:
    """Profit per project. Buying inventory is not a loss: it becomes stock, and counts when it is sold.

    all time:  income − everything spent + what is still on the shelf, at cost
    a period:  income − expenses − the cost of what was sold in it"""
    db = get_db()
    whole = start is None
    span = (start or "0000-01-01", end or "9999-12-31")
    lei = _lei("t.")
    rows = db.all(f"""SELECT p.id, p.slug, p.name,
            COALESCE(SUM(CASE WHEN t.direction='in' AND t.kind NOT IN ('transfer','adjust') THEN {lei} END),0) AS income,
            COALESCE(SUM(CASE WHEN t.direction='out' AND t.kind NOT IN ('transfer','adjust') THEN {lei} END),0) AS spent,
            COALESCE(SUM(CASE WHEN t.direction='out' AND t.kind = 'invest' THEN {lei} END),0) AS invested
        FROM projects p LEFT JOIN transactions t ON t.project_id = p.id AND t.deleted_at IS NULL
             AND t.date BETWEEN ? AND ?
        GROUP BY p.id ORDER BY p.id""", span)
    sold = {r["pid"]: r["c"] for r in db.all(
        """SELECT COALESCE(s.project_id, i.project_id) pid, SUM(s.cost_total_minor) c FROM sales s LEFT JOIN items i ON i.id = s.item_id
           WHERE s.status = 'settled' AND COALESCE(s.settled_at, s.date_sold) BETWEEN ? AND ? GROUP BY pid""", span)}
    for r in rows:
        r["stock_minor"] = db.scalar("SELECT COALESCE(SUM(unit_cost_minor*qty_remaining),0) FROM items WHERE project_id = ?",
                                     (r["id"],)) or 0
        r["profit_minor"] = r["income"] - r["spent"] + (r["stock_minor"] if whole else r["invested"] - sold.get(r["id"], 0))
    return rows


def net_worth() -> dict:
    db = get_db()
    liquid = sum(balance(a["id"]) for a in db.all("SELECT id FROM accounts WHERE archived = 0 AND currency = 'RON'"))
    eur_liquid = sum(balance(a["id"]) for a in db.all("SELECT id FROM accounts WHERE archived = 0 AND currency = 'EUR'"))
    rate = fx_rate_milli()
    liquid += eur_to_ron_minor(eur_liquid, rate)
    stock = db.scalar("SELECT COALESCE(SUM(unit_cost_minor*qty_remaining),0) FROM items") or 0
    pending = db.scalar("SELECT COALESCE(SUM(total_minor - fees_minor),0) FROM sales WHERE status='pending'") or 0
    owed = db.scalar("SELECT COALESCE(SUM(amount_minor),0) FROM debts WHERE settled_at IS NULL AND direction='owed_to_me'") or 0
    owe = db.scalar("SELECT COALESCE(SUM(amount_minor),0) FROM debts WHERE settled_at IS NULL AND direction='i_owe'") or 0
    total = liquid + stock + pending + owed - owe
    return {"liquid_minor": liquid, "stock_minor": stock, "pending_minor": pending, "owed_minor": owed,
            "owe_minor": owe, "total_minor": total, "total_eur_minor": ron_to_eur_minor(total, rate), "rate_milli": rate}


def pace(days: int = 90) -> int | None:
    """Euro cents he really adds per month lately: income − spending − cost of goods sold. None = too little history."""
    db = get_db()
    t = clock.today()
    first = db.scalar("SELECT MIN(date) FROM transactions WHERE deleted_at IS NULL AND kind NOT IN ('transfer','adjust')")
    if not first:
        return None
    start = max(t - timedelta(days=days), date.fromisoformat(first[:10]))
    n = (t - start).days
    if n < 14:
        return None
    f = flows(start.isoformat(), t.isoformat())
    cost = db.scalar("SELECT COALESCE(SUM(cost_total_minor), 0) FROM sales WHERE status = 'settled' AND "
                     "COALESCE(settled_at, date_sold) BETWEEN ? AND ?", (start.isoformat(), t.isoformat())) or 0
    return ron_to_eur_minor(round((f["net_minor"] - cost) / n * 30.44), fx_rate_milli())


def goal_text() -> str:
    return fmt(get_settings().savings_goal_eur * 100, "EUR")


def goal_progress() -> dict:
    s = get_settings()
    nw = net_worth()
    goal = s.savings_goal_eur * 100
    deadline = date.fromisoformat(s.savings_goal_date)
    days_left = (deadline - clock.today()).days
    have = nw["total_eur_minor"]
    need = max(0, goal - have)
    per_month = need / max(1, days_left / 30.44)
    return {"goal_eur_minor": goal, "pace_per_month_eur_minor": pace(), "have_eur_minor": have, "pct": round(100 * have / goal, 1) if goal else 0,
            "deadline": s.savings_goal_date, "days_left": days_left, "needed_per_month_eur_minor": int(per_month)}


@tool("finance_summary", "Rezumat bani: solduri, intrat/ieșit pe perioadă, profit pe proiecte, progres spre 30.000 €.",
      {"period": {"type": "string", "enum": ["today", "week", "last_week", "month", "last_month", "year", "all"]}},
      fast=True)
def summary(period: str = "month") -> dict:
    start, end, label = _period_bounds(period)
    f = flows(start, end)
    acc = accounts()
    proj = [p for p in project_profit(start, end) if p["income"] or p["spent"] or p["stock_minor"]]
    nw = net_worth()
    g = goal_progress()
    top = get_db().all(f"""SELECT COALESCE(category,'altele') c, SUM({_lei()}) s FROM transactions
        WHERE deleted_at IS NULL AND direction='out' AND kind='normal' AND date BETWEEN ? AND ?
        GROUP BY c ORDER BY s DESC LIMIT 5""", (start, end))
    msg = (f"{label.capitalize()}: intrat {fmt(f['in_minor'])}, ieșit {fmt(f['out_minor'])}. "
           f"Total în conturi {fmt(acc['total_minor'])}. Spre {goal_text()}: {g['pct']}%.")
    return {"period": period, "label": label, "start": start, "end": end, **f, "accounts": acc["accounts"],
            "total_minor": acc["total_minor"], "projects": proj, "net_worth": nw, "goal": g,
            "top_categories": top, "message": msg}


def report_text(period: str) -> str:
    s = summary(period)
    lines = [f"💰 Raport bani – {s['label']}",
             f"Intrat: {fmt(s['in_minor'])}  ·  Ieșit: {fmt(s['out_minor'])}  ·  Net: {fmt(s['net_minor'], sign=True)}"]
    if s["top_categories"]:
        lines.append("Cele mai mari cheltuieli: " + ", ".join(f"{c['c']} {fmt(c['s'])}" for c in s["top_categories"]))
    if s["projects"]:
        lines.append("Proiecte: " + ", ".join(f"{p['name']} {fmt(p['profit_minor'], sign=True)}" for p in s["projects"]
                                              if p["slug"] != "personal"))
    g = s["goal"]
    lines.append(f"Avere: {fmt(s['net_worth']['total_minor'])} ≈ {fmt(g['have_eur_minor'], 'EUR')} "
                 f"({g['pct']}% din {goal_text()}). Ritm necesar: {fmt(g['needed_per_month_eur_minor'], 'EUR')}/lună.")
    return "\n".join(lines)


@tool("finance_report", "Textul raportului de bani (săptămânal sau lunar).",
      {"period": {"type": "string", "enum": ["week", "last_week", "month", "last_month"]}})
def report(period: str = "last_week") -> dict:
    return {"message": report_text(period)}


@tool("finance_projects", "Lista proiectelor (Pokémon, haine, print 3D…) cu profitul lor.")
def projects() -> dict:
    rows = project_profit()
    return {"projects": rows, "message": ", ".join(f"{p['name']} {fmt(p['profit_minor'], sign=True)}" for p in rows)}


@tool("finance_add_project", "Adaugă un proiect nou (o afacere, un hobby care costă/aduce bani). Banii și stocul lui stau acolo.",
      {"name": {"type": "string"}, "note": {"type": "string", "description": "o propoziție: ce e"}}, required=["name"])
def add_project(name: str, note: str = "") -> dict:
    slug = re.sub(r"[^a-z0-9]", "", _norm(name))[:20]
    if not slug:
        raise ToolError("Dă-i un nume.")
    if not get_db().insert("projects", {"slug": slug, "name": name.strip(), "note": note}, or_ignore=True):
        raise ToolError(f"Am deja un proiect „{name}”.")
    return {"message": f"Proiect nou: {name}."}


@tool("finance_archive_project", "Scoate din listă un proiect care nu e al lui sau s-a terminat (back=true îl aduce înapoi). "
      "Mișcările de bani rămân notate.", {"project": {"type": "string"}, "back": {"type": "boolean"}}, required=["project"])
def archive_project(project: str, back: bool = False) -> dict:
    p = _find_project(project)
    if not p:
        raise ToolError(f"Nu găsesc proiectul „{project}”.")
    if p["kind"] == "personal":
        raise ToolError("Personal rămâne; acolo merg banii care nu țin de o afacere.")
    get_db().update("projects", p["id"], {"archived": int(not back)})
    return {"message": f"„{p['name']}” e din nou în listă." if back else f"Am scos „{p['name']}” din listă. Banii notați acolo rămân în total."}


def business_projects() -> list[dict]:
    return get_db().all("SELECT * FROM projects WHERE archived = 0 AND kind = 'business' ORDER BY id")


def projects_overview() -> list[dict]:
    """Every project as one card: this month's money, all-time profit, stock on the shelf."""
    db = get_db()
    t = clock.today()
    m_start = t.replace(day=1).isoformat()
    month = {p["id"]: p for p in project_profit(m_start, t.isoformat())}
    out = []
    for p in project_profit():
        meta = db.one("SELECT kind, note, archived, color FROM projects WHERE id = ?", (p["id"],))
        if meta["archived"]:
            continue
        mo = month.get(p["id"], {})
        items = db.one("SELECT COUNT(*) n, COALESCE(SUM(qty_remaining),0) q FROM items WHERE project_id = ? AND qty_remaining > 0",
                       (p["id"],))
        last = db.scalar("SELECT MAX(date) FROM transactions WHERE project_id = ? AND deleted_at IS NULL", (p["id"],))
        out.append({**p, **meta, "month_in": mo.get("income", 0), "month_out": mo.get("spent", 0),
                    "month_profit": mo.get("profit_minor", 0), "stock_items": items["n"],
                    "stock_qty": items["q"], "last_date": last})
    out.sort(key=lambda x: (x["kind"] != "personal", -(x["month_in"] + x["month_out"]), -(x["income"] + x["spent"])))
    return out


@tool("finance_project", "Un proiect în detaliu: bani luna asta și de la început, profit, stoc, vânzări, ultimele mișcări.",
      {"project": {"type": "string"}}, required=["project"], fast=True)
def project_detail(project: str) -> dict:
    p = _find_project(project)
    if not p:
        raise ToolError(f"Nu găsesc proiectul „{project}”.")
    card = next(x for x in projects_overview() if x["id"] == p["id"]) if not p["archived"] else {**p}
    st = stock(p["slug"])
    tx = list_transactions(project=p["slug"], limit=40)["transactions"]
    t = clock.today()
    cats = get_db().all(f"""SELECT COALESCE(category,'altele') c, SUM({_lei()}) s FROM transactions
        WHERE deleted_at IS NULL AND direction='out' AND kind NOT IN ('transfer','adjust') AND project_id = ? AND date >= ?
        GROUP BY c ORDER BY s DESC LIMIT 6""", (p["id"], t.replace(day=1).isoformat()))
    msg = (f"{p['name']}: luna asta intrat {fmt(card.get('month_in', 0))}, ieșit {fmt(card.get('month_out', 0))}; "
           f"profit de la început {fmt(card.get('profit_minor', 0), sign=True)}; stoc {fmt(st['stock_cost_minor'])} la cost.")
    return {"project": card, "items": st["items"], "sales": st["sales"][:30], "stock_cost_minor": st["stock_cost_minor"],
            "stock_value_minor": st["stock_value_minor"], "pending_minor": st["pending_minor"], "transactions": tx,
            "categories": cats, "message": msg}


@tool("finance_add_category", "Adaugă o categorie nouă de cheltuieli, cu cuvinte cheie care o recunosc.",
      {"name": {"type": "string"}, "keywords": {"type": "string", "description": "cuvinte separate prin virgulă"},
       "project": {"type": "string"}}, required=["name"])
def add_category(name: str, keywords: str = "", project: str | None = None) -> dict:
    db = get_db()
    cats = db.kv_get("finance.custom_categories", [])
    cats = [c for c in cats if c["name"] != name]
    cats.append({"name": name, "keywords": [k.strip() for k in keywords.split(",") if k.strip()], "project": project})
    db.kv_set("finance.custom_categories", cats)
    _load_custom_categories()
    return {"message": f"Categoria „{name}” e gata."}


def _load_custom_categories() -> None:
    try:
        cats = get_db().kv_get("finance.custom_categories", [])
    except Exception:
        return
    for c in cats:
        words = tuple(_norm(k) for k in c.get("keywords", []))
        if words and not any(k[1] == c["name"] for k in KEYWORDS):
            KEYWORDS.insert(0, (words, c["name"], c.get("project")))


def categories() -> list[str]:
    base = sorted({k[1] for k in KEYWORDS})
    used = [r["category"] for r in get_db().all("SELECT DISTINCT category FROM transactions WHERE category IS NOT NULL")]
    return sorted(set(base) | set(used))


def daily_series(days: int = 90) -> list[dict]:
    """Money in all accounts at the end of each day, in lei (euro at today's rate, so the line only moves with money)."""
    db = get_db()
    start = clock.today() - timedelta(days=days)
    rate = fx_rate_milli()
    rows = db.all("""SELECT MAX(date, ?) d, currency, SUM(CASE direction WHEN 'in' THEN amount_minor ELSE -amount_minor END) s
        FROM transactions WHERE deleted_at IS NULL AND account_id IN (SELECT id FROM accounts WHERE archived = 0)
        GROUP BY MAX(date, ?), currency""", (start.isoformat(),) * 2)
    change = {(r["d"], r["currency"]): r["s"] for r in rows}
    out, held = [], {"RON": 0, "EUR": 0}
    for i in range(days + 1):
        d = (start + timedelta(days=i)).isoformat()
        for cur in held:
            held[cur] += change.get((d, cur), 0)
        out.append({"date": d, "total_minor": held["RON"] + eur_to_ron_minor(held["EUR"], rate)})
    return out
