"""Money helpers: integer minor units everywhere, formatting in Romanian style."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

CURRENCIES = ("RON", "EUR")


def to_minor(value: float | int | str | Decimal) -> int:
    if isinstance(value, str):
        value = value.strip().replace(" ", "")
        # "1.234,50" or "1234,5" → Romanian decimal comma
        if "," in value and value.count(",") == 1:
            value = value.replace(".", "").replace(",", ".")
    d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(d * 100)


def from_minor(minor: int) -> float:
    return minor / 100


def fmt(minor: int, currency: str = "RON", sign: bool = False) -> str:
    neg = minor < 0
    v = abs(minor)
    whole, cents = divmod(v, 100)
    whole_s = f"{whole:,}".replace(",", ".")
    s = whole_s if cents == 0 else f"{whole_s},{cents:02d}"
    unit = "lei" if currency == "RON" else "€"
    prefix = "−" if neg else ("+" if sign and minor > 0 else "")
    return f"{prefix}{s} {unit}"


def ron_to_eur_minor(ron_minor: int, rate_milli: int) -> int:
    return int((Decimal(ron_minor) * 1000 / Decimal(rate_milli)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def eur_to_ron_minor(eur_minor: int, rate_milli: int) -> int:
    return int((Decimal(eur_minor) * Decimal(rate_milli) / 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


_NUM = re.compile(r"(\d+(?:[.,]\d{1,2})?)")


def parse_amount(text: str) -> int | None:
    m = _NUM.search(text)
    return to_minor(m.group(1)) if m else None
