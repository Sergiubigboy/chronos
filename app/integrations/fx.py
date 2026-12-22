"""The official lei/euro rate from BNR, once a day. Offline, the last known rate stays."""
from __future__ import annotations

import logging
import re

import httpx

log = logging.getLogger("kairo.fx")
URL = "https://www.bnr.ro/nbrfxrates.xml"


def parse(xml: str) -> tuple[str, float] | None:
    """→ (day, lei for one euro)"""
    day = re.search(r'<Cube date="(\d{4}-\d{2}-\d{2})"', xml)
    rate = re.search(r'<Rate currency="EUR">\s*([\d.]+)\s*</Rate>', xml)
    return (day.group(1), float(rate.group(1))) if day and rate else None


async def refresh() -> float | None:
    from app.modules.finance import set_fx_rate
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as c:
            r = await c.get(URL)
            r.raise_for_status()
        got = parse(r.text)
    except httpx.HTTPError as e:
        log.warning("BNR: %s", e)
        return None
    if not got or not 3 < got[1] < 10:   # a changed page must not touch the books
        return None
    set_fx_rate(*got)
    return got[1]
