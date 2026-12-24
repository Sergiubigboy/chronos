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


NUMBER = r"\d{1,3}(?:[. ]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?"  # 45 · 12,50 · 1.500 · 1 500,25
AMOUNT = rf"(?P<amount>{NUMBER})(?![\d.,]*\d)\s*(?:de\s+)?(?:(?P<cur>lei|ron|euro|eur)\b|(?P<sym>€))?"
ACCOUNT = r"(?:\s+(?:de\s+pe|din|pe|cu|prin)\s+(?P<account>card(?:ul)?|cash|numerar|revolut|bt|banca|cont(?:ul)?\s+\w+))?"
PLATFORMS = ("vinted", "olx", "facebook", "marketplace", "fb", "ebay", "cardmarket", "instagram", "direct")

OUT_VERBS = r"(?:am\s+)?(?:dat|cheltuit|platit|achitat|luat|cumparat|bagat|scos)"
IN_VERBS = r"(?:am\s+)?(?:primit|incasat|castigat|luat\s+inapoi|facut)"

# only the bare word: "anulează sala de mâine" is about a plan, not about money
_UNDO = re.compile(r"^(?:anuleaza(?:-o)?|undo|sterge(?:-o| ultima)?|gresit|am gresit)"
                   r"(?:\s+(?:te rog|ultima|asta|ultima (?:tranzactie|cheltuiala|suma)|tranzactia|cheltuiala))?\s*[.!]*$")
_LIST_ADD = re.compile(r"^(?:pune|adauga|trece|noteaza)(?:-mi)?\s+(?P<what>.+?)\s+(?:pe|la|in)\s+lista(?:\s+(?:de|cu)\s+(?P<list>[a-z ]{3,30}))?\s*[.!]*$")
_LIST_SHOW = re.compile(r"^(?:ce (?:am|e|mai am|mai e)|arata-mi|zi-mi)\s*(?:ce (?:am|e)\s*)?(?:pe\s+)?lista(?:\s+(?:de|cu)\s+(?P<list>[a-z ]{3,30}))?\s*[?.!]*$")
_WEIGHT = re.compile(r"^(?:am|cantaresc|greutate(?:a)?(?: de azi)?|azi am|cantar(?:ul)?(?: arata)?)\s*:?\s*(?P<kg>\d{2,3}(?:[.,]\d)?)\s*(?:kg|kile|kilograme)?(?:\s+(?:azi|acum|dimineata|de dimineata))?\s*[.!]*$")
_JOURNAL = re.compile(r"^\s*(?:jurnal\s*[:,\-–]|(?:noteaz[aă]|scrie|pune)\s+[iî]n\s+jurnal\b(?!\s+(?:de|din)\b)\s*(?:c[aă]\b)?\s*[:,\-–]?)"
                      r"\s*(?P<text>\S.*)$", re.S | re.I)
_SELL = re.compile(r"^(?:am\s+)?vandut\s+(?P<what>.+?)\s+(?:cu|la|pe)\s+" + AMOUNT + r"(?P<rest>.*)$")
_OUT = re.compile(r"^" + OUT_VERBS + r"\s+" + AMOUNT + r"\s*(?:pe|la|pentru|in|de)?\s*(?P<what>.*?)" + ACCOUNT + r"\s*$")
_OUT_REV = re.compile(r"^(?:am\s+)?(?:cumparat|luat|platit)\s+(?P<what>.+?)\s+(?:cu|la)\s+" + AMOUNT + ACCOUNT + r"\s*$")
_IN = re.compile(r"^" + IN_VERBS + r"\s+" + AMOUNT + r"\s*(?:de\s+la|din|pe|pentru|de\s+pe)?\s*(?P<what>.*?)" + ACCOUNT + r"\s*$")
_BARE = re.compile(r"^(?P<sign>[-+−])?\s*" + AMOUNT + r"\s+(?P<what>[a-z][\w\s]{1,40}?)" + ACCOUNT + r"\s*$")


def _num(s: str) -> float:
    s = s.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", s):
        s = s.replace(".", "")
    return float(s.replace(",", "."))


def _cur(m: re.Match) -> str | None:
    """Only EUR is explicit; lei is the account default."""
    return "EUR" if m.group("cur") in ("euro", "eur") or m.group("sym") else None


def _is_money(t: str, m: re.Match, direction: str) -> bool:
    """"am luat 3 bilete" and "am făcut 10 flotări" count things. Money needs a currency, a price-like phrase
    ("45 pe filament", "50 de la Andrei") or a verb that is only used for money."""
    if m.group("cur") or m.group("sym"):
        return True
    verb = t[:m.start("amount")]
    after = t[m.end("amount"):].split()
    if direction == "out":
        if re.search(r"cheltuit|platit|achitat", verb):
            return True
        return "dat" in verb.split() and bool(after) and after[0] in ("pe", "la", "pentru")
    return bool(after) and (after[0] in ("din", "pentru") or after[:2] == ["de", "la"])


def _reverse_ok(t: str, m: re.Match) -> bool:
    """"cumpărat filament cu 89" is a price; "luat trenul la 18" is an hour, and "luat 3 cutii cu 50" needs a look."""
    if not (m.group("cur") or m.group("sym")):
        return t[:m.start("amount")].rstrip().endswith(" cu") and not re.match(r"\d", m.group("what"))
    return True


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
    m = _JOURNAL.match(text or "")
    if m:  # as written: line breaks, capitals and length included
        return "journal_add", {"text": m.group("text").strip()}
    raw = " ".join((text or "").replace("’", "'").split())
    t = norm(raw)
    if not t or len(t) > 160:
        return None
    if _UNDO.match(t):
        return "finance_undo_last", {}
    m = _LIST_ADD.match(t)
    if m:
        return "list_add", {"items": _orig(raw, t, m, "what"), **({"list": _orig(raw, t, m, "list")} if m.group("list") else {})}
    m = _LIST_SHOW.match(t)
    if m:
        return "list_show", {"list": _orig(raw, t, m, "list")} if m.group("list") else {}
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
        if m and (_is_money(t, m, direction) if rx is not _OUT_REV else _reverse_ok(t, m)):
            what = _clean_what(_orig(raw, t, m, "what"))
            if direction == "out" and not what:
                return None
            args = {"amount": _num(m.group("amount")), "direction": direction, "note": what}
            if _cur(m):
                args["currency"] = "EUR"
            if _account(m):
                args["account"] = _account(m)
            return "finance_add_transaction", args
    m = _BARE.match(t)
    if m and (m.group("cur") or m.group("sym")):
        args = {"amount": _num(m.group("amount")), "direction": "in" if m.group("sign") == "+" else "out",
                "note": _clean_what(_orig(raw, t, m, "what"))}
        if _cur(m):
            args["currency"] = "EUR"
        if _account(m):
            args["account"] = _account(m)
        return "finance_add_transaction", args
    return None
