"""Deterministic fast path for the most common Romanian quick-adds.

Runs before the LLM: instant, offline, free. Returns (tool_name, args) or None when unsure –
then the message goes to Claude. Keep it conservative: a wrong guess costs more than a miss.
"""
from __future__ import annotations

import re
import unicodedata


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("’", "'").split())


AMOUNT = r"(?P<amount>\d+(?:[.,]\d{1,2})?)\s*(?:de\s+)?(?P<cur>lei|ron|euro|eur|€)?"
ACCOUNT = r"(?:\s+(?:de\s+pe|din|pe|cu|prin)\s+(?P<account>card(?:ul)?|cash|numerar|revolut|bt|banca|cont(?:ul)?\s+\w+))?"
PLATFORMS = ("vinted", "olx", "facebook", "marketplace", "fb", "ebay", "cardmarket", "instagram", "direct")

OUT_VERBS = r"(?:am\s+)?(?:dat|cheltuit|platit|achitat|luat|cumparat|bagat|scos)"
IN_VERBS = r"(?:am\s+)?(?:primit|incasat|castigat|luat\s+inapoi|facut)"

_UNDO = re.compile(r"^(?:anuleaza|undo|sterge ultima|sterge-o|gresit|am gresit)\b")
_WEIGHT = re.compile(r"^(?:am|cantaresc|greutate(?:a)?(?: de azi)?|azi am|cantar(?:ul)?(?: arata)?)\s*:?\s*(?P<kg>\d{2,3}(?:[.,]\d)?)\s*(?:kg|kile|kilograme)?\b")
_JOURNAL = re.compile(r"^(?:jurnal|noteaza in jurnal|scrie in jurnal|pune in jurnal)\s*[:,-]?\s*(?P<text>.+)$", re.S)
_SELL = re.compile(r"^(?:am\s+)?vandut\s+(?P<what>.+?)\s+(?:cu|la|pe)\s+" + AMOUNT + r"(?P<rest>.*)$")
_OUT = re.compile(r"^" + OUT_VERBS + r"\s+" + AMOUNT + r"\s*(?:pe|la|pentru|in|de)?\s*(?P<what>.*?)" + ACCOUNT + r"\s*$")
_OUT_REV = re.compile(r"^(?:am\s+)?(?:cumparat|luat|platit)\s+(?P<what>.+?)\s+(?:cu|la)\s+" + AMOUNT + ACCOUNT + r"\s*$")
_IN = re.compile(r"^" + IN_VERBS + r"\s+" + AMOUNT + r"\s*(?:de\s+la|din|pe|pentru|de\s+pe)?\s*(?P<what>.*?)" + ACCOUNT + r"\s*$")
_BARE = re.compile(r"^(?P<sign>[-+−])?\s*" + AMOUNT + r"\s+(?P<what>[a-z][\w\s]{1,40}?)" + ACCOUNT + r"\s*$")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _cur(c: str | None) -> str | None:
    """Only EUR is explicit; lei is the account default."""
    return "EUR" if c in ("euro", "eur", "€") else None


def _clean_what(w: str) -> str:
    w = re.sub(r"^(?:pe|la|pentru|în|in|de|niște|niste|un|o)\s+", "", w.strip(), flags=re.I)
    return w.strip(" .,!")


def _account(m: re.Match) -> str | None:
    a = m.groupdict().get("account")
    if not a:
        return None
    a = re.sub(r"(?:ul)$", "", a)
    return a.replace("contul ", "").replace("cont ", "")


def _orig(raw: str, t: str, m: re.Match, group: str) -> str:
    """Return the group's text from the original message (keeps diacritics and capitals)."""
    a, b = m.span(group)
    if len(raw) == len(t) and a >= 0:
        return raw[a:b]
    return m.group(group)


def parse(text: str) -> tuple[str, dict] | None:
    raw = " ".join((text or "").replace("’", "'").split())
    t = norm(raw)
    if not t or len(t) > 160:
        return None
    if _UNDO.match(t):
        return "finance_undo_last", {}
    m = _JOURNAL.match(t)
    if m:
        # keep the original diacritics: cut the same prefix length from the raw text
        body = raw[len(raw) - len(m.group("text")):].strip()
        return "journal_add", {"text": body}
    m = _WEIGHT.match(t)
    if m and 35 <= _num(m.group("kg")) <= 250 and ("kg" in t or "cantar" in t or "greutate" in t or "cantaresc" in t):
        return "health_log_weight", {"kg": _num(m.group("kg"))}
    m = _SELL.match(t)
    if m:
        rest = m.group("rest") or ""
        platform = next((p for p in PLATFORMS if p in rest), "")
        args = {"name": _clean_what(_orig(raw, t, m, "what")), "price": _num(m.group("amount")),
                "platform": platform.capitalize() if platform else ""}
        acc = re.search(r"(?:pe|in|din)\s+(card|cash|revolut)", rest)
        if acc:
            args["account"] = acc.group(1)
        if "astept" in rest or "nu am primit" in rest:
            args["pending"] = True
        return "finance_sell", args
    for rx, direction in ((_OUT, "out"), (_OUT_REV, "out"), (_IN, "in")):
        m = rx.match(t)
        if m:
            what = _clean_what(_orig(raw, t, m, "what"))
            if direction == "out" and not what:
                return None
            args = {"amount": _num(m.group("amount")), "direction": direction, "note": what}
            if _cur(m.group("cur")):
                args["currency"] = _cur(m.group("cur"))
            if _account(m):
                args["account"] = _account(m)
            return "finance_add_transaction", args
    m = _BARE.match(t)
    if m and m.group("cur"):
        args = {"amount": _num(m.group("amount")), "direction": "in" if m.group("sign") == "+" else "out",
                "note": _clean_what(_orig(raw, t, m, "what"))}
        if _cur(m.group("cur")):
            args["currency"] = "EUR"
        if _account(m):
            args["account"] = _account(m)
        return "finance_add_transaction", args
    return None
