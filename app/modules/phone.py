"""Payments that arrive by themselves: an iPhone automation forwards what the bank or Wallet announces.

The reader is code: it needs a sum with a currency, so codes, offers and everything else are dropped without being kept."""
from __future__ import annotations

import re
from datetime import timedelta

from app.core import clock
from app.core.db import get_db
from app.core.events import bus
from app.core.money import fmt, to_minor
from app.core.when import ascii_

SAME = timedelta(minutes=10)      # Wallet and the bank both announce the same payment
TOLD = timedelta(hours=18)        # he may say it himself, before or after

_NUM = r"(\d{1,3}(?:[. ]\d{3})+(?:,\d{1,2})?|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_CUR = r"(ron|lei|eur|euro|€)"
_SUM = re.compile(rf"(?:{_NUM}\s*{_CUR}(?![a-z])|(?<![a-z]){_CUR}\s*{_NUM})", re.I)
_NO = re.compile(r"respins|refuzat|declined|esuat|failed|insuficient|\bcod(?:ul)?\b|\bcode\b|\botp\b|parola|autoriz(?:eaza|ati)|confirm(?:a|ati)\b|oferta|reducere|cashback|dobanda|scadent")
_IN = re.compile(r"\b(?:ai primit|ati primit|incasare|incasat|received|sent you|ti-a trimis|v-a trimis|intrare|creditare|rambursare|refund|alimentare)\b")
_OUT = re.compile(r"\b(?:ai platit|ati platit|plata|platit|cumparare|cumparaturi|tranzactie|paid|spent|payment|purchase|ai trimis|ati trimis|debitare|pos)\b")
_AT = re.compile(r"(?:^|\s)(?:la|catre|at|to|de la|from|lui)\s+(.+?)(?=\s+(?:cu cardul|din contul|in data|pe data|de pe|sold|on|using|with|card)\b|\.\s|[,;\n]|\.$|$)", re.I)


def _amount(s: str) -> float:
    s = s.replace(" ", "")
    if re.search(r",\d{1,2}$", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.search(r"\.\d{1,2}$", s):
        s = s.replace(",", "")
    else:
        s = s.replace(".", "").replace(",", "")
    return float(s)


def read(title: str, text: str, merchant: str = "") -> dict | None:
    """→ {direction, amount_minor, currency, merchant} or None when this is not a payment that happened."""
    title, text, merchant = (" ".join((x or "").split())[:400] for x in (title, text, merchant))
    if merchant and re.fullmatch(_NUM, text):      # Wallet may give the bare number
        text += " RON"
    whole = f"{title}. {text}"
    plain = ascii_(whole)
    m = _SUM.search(whole)
    if not m or _NO.search(plain):
        return None
    value = _amount(m.group(1) or m.group(4))
    cur = "EUR" if (m.group(2) or m.group(3)).lower() in ("eur", "euro", "€") else "RON"
    came, went = bool(_IN.search(plain)), bool(_OUT.search(plain))
    if not (merchant or came or went) or not 0 < value < 100_000:
        return None
    if not merchant:
        rest = whole[m.end():]
        at = _AT.search(rest) or _AT.search(whole[:m.start()])
        merchant = at.group(1) if at else ""
        if not merchant and not re.search(r"plat|tranzac|card|bank|banc|payment|revolut|wallet", ascii_(title)):
            merchant = title       # many banks put the shop in the title
    merchant = re.sub(r"\s+", " ", re.sub(r"[*#]+|\b\d{4,}\b", " ", merchant)).strip(" .,:-")[:60]
    return {"direction": "in" if came and not went else "out", "amount_minor": to_minor(value), "currency": cur, "merchant": merchant}


def _account(card: str) -> str | None:
    """The account this card pays from, when a name fits. Otherwise the usual one."""
    words = ascii_(card)
    for a in get_db().all("SELECT name, kind FROM accounts WHERE archived = 0 ORDER BY sort, id"):
        if words and ascii_(a["name"]) in words:
            return a["name"]
    cards = get_db().all("SELECT name FROM accounts WHERE archived = 0 AND kind IN ('card', 'bank', 'revolut') ORDER BY sort, id")
    return cards[0]["name"] if cards else None


def receive(title: str = "", text: str = "", merchant: str = "", card: str = "") -> dict:
    from app.modules import finance
    p = read(title, text, merchant)
    if not p:
        return {"noted": False, "message": "Nu e o plată."}
    db, now = get_db(), clock.now()
    twin = db.one("SELECT * FROM phone_payments WHERE direction = ? AND amount_minor = ? AND currency = ? AND ts >= ? ORDER BY id DESC",
                  (p["direction"], p["amount_minor"], p["currency"], clock.iso(now - SAME)))
    if twin:
        return {"noted": False, "message": "O aveam deja."}
    told = db.one("SELECT t.id FROM transactions t WHERE t.deleted_at IS NULL AND t.kind = 'normal' AND t.source != 'phone' AND t.direction = ? AND t.amount_minor = ? "
                  "AND t.currency = ? AND t.date = ? AND t.id NOT IN (SELECT tx_id FROM phone_payments WHERE tx_id IS NOT NULL) ORDER BY t.id DESC",
                  (p["direction"], p["amount_minor"], p["currency"], now.date().isoformat()))
    with db.tx():
        if told:
            tid = told["id"]
        else:
            from app.core.tools import ToolContext
            tid = finance.add_transaction(p["amount_minor"] / 100, p["direction"], p["merchant"], account=_account(f"{card} {title} {text}"),
                                          currency=p["currency"], ctx=ToolContext(channel="phone"))["transaction_id"]
        db.insert("phone_payments", {**p, "ts": clock.iso(now), "tx_id": tid, "named": int(bool(told))})
    bus.publish("tool", {"name": "finance_add_transaction", "module": "finance"})
    return {"noted": not told, "message": f"{'−' if p['direction'] == 'out' else '+'}{fmt(p['amount_minor'], p['currency'])} {p['merchant']}".strip()}


def said_too(direction: str, minor: int, currency: str, day: str) -> dict | None:
    """He now says a payment the phone already reported: the same money, so his words go on that movement."""
    since = clock.iso(clock.now() - TOLD)
    return get_db().one("SELECT p.id AS pid, t.* FROM phone_payments p JOIN transactions t ON t.id = p.tx_id WHERE p.named = 0 AND t.deleted_at IS NULL "
                     "AND p.ts >= ? AND t.direction = ? AND t.amount_minor = ? AND t.currency = ? AND t.date = ? ORDER BY p.id DESC", (since, direction, minor, currency, day))


def named(pid: int) -> None:
    get_db().update("phone_payments", pid, {"named": 1})


def last() -> str | None:
    """When the phone last reported something, for the settings page."""
    return get_db().scalar("SELECT MAX(ts) FROM phone_payments")
