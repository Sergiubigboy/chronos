"""His calendars, read only. He pastes the secret iCal link of a Google, Apple or Outlook calendar once; Kairo keeps a copy."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import time as clock_time
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urlparse

import httpx

from app.core import clock
from app.core.db import get_db
from app.core.events import bus
from app.core.tools import ToolError, tool
from app.core.when import DAY_NAMES, parse_day

log = logging.getLogger("kairo.agenda")

AHEAD_DAYS = 45
EVERY_S = 1800
MAX_BYTES = 8_000_000
_last = 0.0


def feeds() -> list[dict]:
    return get_db().kv_get("agenda.feeds") or []


def clean_url(url: str) -> str:
    url = url.strip()
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    p = urlparse(url)
    if p.scheme != "https" or not p.hostname:
        raise ToolError("Am nevoie de linkul calendarului, cel care începe cu https:// sau webcal://.")
    return url


def _public(host: str) -> bool:
    """A calendar lives on the internet. A link into the house network is a mistake or a trick."""
    try:
        return all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(host, 443))
    except (OSError, ValueError):
        return False


async def _download(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=20) as c:
        for _ in range(4):
            if not await asyncio.to_thread(_public, urlparse(url).hostname or ""):
                raise ToolError("Nu ajung la linkul ăsta.")
            async with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = clean_url(urljoin(url, r.headers.get("location", "")))
                    continue
                if r.status_code != 200:
                    raise ToolError(f"Calendarul a răspuns cu eroare ({r.status_code}). Verifică linkul.")
                data = b""
                async for chunk in r.aiter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise ToolError("Calendarul e prea mare.")
                return data
    raise ToolError("Linkul trimite în cerc.")


def _local(v) -> datetime:
    if v.tzinfo:
        v = v.astimezone(clock.tz())
    return v.replace(tzinfo=None, microsecond=0)


def parse(data: bytes, start: date, end: date) -> list[dict]:
    """Every event between two days, repeats opened up, in local time. A day-long one appears on each of its days."""
    import icalendar
    import recurring_ical_events
    try:
        cal = icalendar.Calendar.from_ical(data)
    except (ValueError, IndexError) as e:
        raise ToolError("Linkul nu duce la un calendar.") from e
    out = []
    for e in recurring_ical_events.of(cal, skip_bad_series=True).between(start, end + timedelta(days=1)):
        if str(e.get("STATUS", "")).upper() == "CANCELLED":
            continue
        a, title = e["DTSTART"].dt, str(e.get("SUMMARY", "")).strip()[:200] or "fără titlu"
        b = e["DTEND"].dt if e.get("DTEND") else a
        place = " ".join(str(e.get("LOCATION", "")).split())[:120]
        if isinstance(a, datetime):
            s, f = _local(a), _local(b)
            if start <= s.date() <= end:
                out.append({"title": title, "day": s.date().isoformat(), "start": clock.iso(s), "end": clock.iso(f), "place": place})
        else:
            d = max(a, start)
            while d <= end and (d < b or d == a):
                out.append({"title": title, "day": d.isoformat(), "start": None, "end": None, "place": place})
                d += timedelta(days=1)
    return out


async def _fetch(feed: dict) -> int:
    t = clock.today()
    rows = await asyncio.to_thread(parse, await _download(feed["url"]), t - timedelta(days=1), t + timedelta(days=AHEAD_DAYS))
    db = get_db()
    with db.tx():
        db.run("DELETE FROM calendar_events WHERE feed = ?", (feed["name"],))
        for r in rows:
            db.insert("calendar_events", {**r, "feed": feed["name"]})
    return len(rows)


async def refresh(force: bool = False) -> None:
    """Called at every tick; downloads every half hour. A failed download keeps the last copy."""
    global _last
    if not feeds() or (not force and clock_time.monotonic() - _last < EVERY_S and _last):
        return
    _last = clock_time.monotonic()
    state = {}
    for f in feeds():
        try:
            await _fetch(f)
            state[f["name"]] = {"ok": True, "at": clock.iso(clock.now())}
        except Exception as e:  # noqa: BLE001 - never log the link itself, it is a secret
            log.warning("calendar %s: %s", f["name"], type(e).__name__)
            state[f["name"]] = {"ok": False, "at": clock.iso(clock.now()), "why": str(e) if isinstance(e, ToolError) else "nu răspunde"}
    get_db().kv_set("agenda.state", state)
    bus.publish("plan", {"calendar": True})


async def connect(name: str, url: str) -> dict:
    name = " ".join(name.split())[:40] or "Calendar"
    feed = {"name": name, "url": clean_url(url)}
    try:
        n = await _fetch(feed)
    except httpx.HTTPError as e:
        raise ToolError("Nu ajung la linkul ăsta.") from e
    get_db().kv_set("agenda.feeds", [f for f in feeds() if f["name"] != name] + [feed])
    get_db().kv_set("agenda.state", {**(get_db().kv_get("agenda.state") or {}), name: {"ok": True, "at": clock.iso(clock.now())}})
    bus.publish("plan", {"calendar": True})
    return {"message": f"Gata, văd calendarul „{name}”: {n} {'eveniment' if n == 1 else 'evenimente'} în următoarele săptămâni."}


def disconnect(name: str) -> dict:
    get_db().kv_set("agenda.feeds", [f for f in feeds() if f["name"] != name])
    get_db().run("DELETE FROM calendar_events WHERE feed = ?", (name,))
    bus.publish("plan", {"calendar": True})
    return {"message": f"Nu mai citesc calendarul „{name}”."}


def status() -> list[dict]:
    st = get_db().kv_get("agenda.state") or {}
    return [{"name": f["name"], **st.get(f["name"], {"ok": None})} for f in feeds()]


def events(day: date, until: date | None = None) -> list[dict]:
    rows = get_db().all("SELECT * FROM calendar_events WHERE day BETWEEN ? AND ? ORDER BY day, start IS NOT NULL, start, title",
                        (day.isoformat(), (until or day).isoformat()))
    seen, out = set(), []
    for r in rows:      # the same event in two calendars is one event
        k = (r["title"], r["day"], r["start"])
        if k not in seen:
            seen.add(k)
            out.append({"title": r["title"], "day": r["day"], "time": r["start"][11:16] if r["start"] else None,
                        "end_time": r["end"][11:16] if r["end"] and r["end"] != r["start"] else None, "place": r["place"], "feed": r["feed"]})
    return out


def text(rows: list[dict]) -> str:
    return "; ".join(" ".join(x for x in (r["time"] or "toată ziua", r["title"], f"({r['place']})" if r["place"] else "") if x) for r in rows)


def clash(at: datetime | None) -> str | None:
    """What the calendar already has at that hour."""
    if not at:
        return None
    r = get_db().one("SELECT title FROM calendar_events WHERE start <= ? AND end > ? LIMIT 1", (clock.iso(at), clock.iso(at)))
    return r["title"] if r else None


@tool("calendar_show", "Ce are în calendarul lui (Google, Apple), doar citire: azi, o zi anume sau următoarele zile.",
      {"day": {"type": "string", "description": "'mâine', 'vineri', '2027-01-04'"}, "days": {"type": "integer", "description": "câte zile, implicit 1"}}, fast=True)
def show(day: str | None = None, days: int = 1) -> dict:
    if not feeds():
        raise ToolError("Nu e legat niciun calendar. Se leagă din Setări, Calendar.")
    a = parse_day(day)
    b = a + timedelta(days=max(1, min(AHEAD_DAYS, days)) - 1)
    rows = events(a, b)
    if not rows:
        return {"events": [], "message": "Nimic în calendar."}
    parts = []
    for d in dict.fromkeys(r["day"] for r in rows):
        x = date.fromisoformat(d)
        parts.append(f"{DAY_NAMES[x.weekday()]} {x:%d.%m}: {text([r for r in rows if r['day'] == d])}")
    return {"events": rows, "message": "\n".join(parts)}
