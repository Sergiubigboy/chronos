"""WLED over its JSON API (POST /json/state). SimWLED keeps state in memory for tests/cloud."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings

log = logging.getLogger("kairo.wled")

COLORS = {
    "alb": (255, 255, 255), "cald": (255, 170, 90), "rosu": (255, 0, 0), "roșu": (255, 0, 0), "verde": (0, 255, 60),
    "albastru": (0, 90, 255), "mov": (150, 60, 255), "portocaliu": (255, 110, 0), "galben": (255, 210, 0),
    "roz": (255, 80, 160), "turcoaz": (0, 220, 200), "rasarit": (255, 120, 40), "răsărit": (255, 120, 40),
}


def color(c) -> tuple[int, int, int]:
    if isinstance(c, (list, tuple)) and len(c) == 3:
        return tuple(int(x) for x in c)  # type: ignore[return-value]
    if isinstance(c, str):
        s = c.strip().lower()
        if s.startswith("#") and len(s) == 7:
            return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
        if s in COLORS:
            return COLORS[s]
    return COLORS["cald"]


@dataclass
class SimWLED:
    on: bool = False
    bri: int = 0
    rgb: tuple = (255, 170, 90)
    history: list = field(default_factory=list)
    simulated: bool = True

    async def set(self, on: bool | None = None, bri: int | None = None, rgb=None, transition_s: float = 0.7,
                  effect: int | None = None, segment: int | None = None) -> dict:
        if on is not None:
            self.on = on
        if bri is not None:
            self.bri = max(0, min(255, int(bri)))
        if rgb is not None:
            self.rgb = color(rgb)
        self.history.append({"on": self.on, "bri": self.bri, "rgb": self.rgb, "tt": transition_s, "fx": effect, "seg": segment})
        return await self.state()

    async def state(self) -> dict:
        return {"on": self.on, "bri": self.bri, "rgb": list(self.rgb), "simulated": True}


class WLED:
    simulated = False

    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")

    async def set(self, on: bool | None = None, bri: int | None = None, rgb=None, transition_s: float = 0.7,
                  effect: int | None = None, segment: int | None = None) -> dict:
        body: dict = {"tt": int(min(65535, transition_s * 10))}
        if on is not None:
            body["on"] = on
        if bri is not None:
            body["bri"] = max(0, min(255, int(bri)))
        seg: dict = {}
        if rgb is not None:
            seg["col"] = [list(color(rgb))]
        if effect is not None:
            seg["fx"] = effect
        if seg:
            if segment is not None:
                seg["id"] = segment
            body["seg"] = [seg]
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.post(f"{self.url}/json/state", json=body)
            r.raise_for_status()
        return await self.state()

    async def state(self) -> dict:
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.get(f"{self.url}/json/state")
            r.raise_for_status()
            s = r.json()
        col = (s.get("seg") or [{}])[0].get("col", [[0, 0, 0]])[0][:3]
        return {"on": s.get("on"), "bri": s.get("bri"), "rgb": col, "simulated": False}


class WLEDGroup:
    """Several strips (e.g. desk + floor) driven together; one being offline doesn't stop the rest."""
    simulated = False

    def __init__(self, urls: list[str]) -> None:
        self.strips = [WLED(u) for u in urls]

    async def set(self, **kw) -> dict:
        res = await asyncio.gather(*(w.set(**kw) for w in self.strips), return_exceptions=True)
        ok = [r for r in res if isinstance(r, dict)]
        if not ok:
            raise res[0]  # type: ignore[misc]
        for r in res:
            if isinstance(r, Exception):
                log.warning("WLED strip failed: %s", r)
        return ok[0]

    async def state(self) -> dict:
        for w in self.strips:
            try:
                return await w.state()
            except httpx.HTTPError as e:
                log.warning("WLED state: %s", e)
        raise httpx.ConnectError("no WLED strip reachable")


_wled = None


def get_wled():
    global _wled
    if _wled is None:
        urls = [u.strip() for u in get_settings().wled_url.split(",") if u.strip()]
        _wled = WLEDGroup(urls) if len(urls) > 1 else WLED(urls[0]) if urls else SimWLED()
    return _wled


def set_wled(w) -> None:
    global _wled
    _wled = w


async def ramp(minutes: float, to_bri: int = 200, rgb="răsărit") -> None:
    """Slow sunrise: WLED does the fade itself with a long transition (max ~109 min)."""
    w = get_wled()
    await w.set(on=True, bri=1, rgb=rgb, transition_s=0)
    await w.set(bri=to_bri, rgb=rgb, transition_s=minutes * 60)


async def pulse(rgb="portocaliu", times: int = 3, period_s: float = 1.2) -> None:
    w = get_wled()
    before = await w.state()
    for _ in range(times):
        await w.set(on=True, bri=255, rgb=rgb, transition_s=period_s / 2)
        await asyncio.sleep(0 if getattr(w, "simulated", False) else period_s / 2)
        await w.set(bri=20, transition_s=period_s / 2)
        await asyncio.sleep(0 if getattr(w, "simulated", False) else period_s / 2)
    await w.set(on=before.get("on"), bri=before.get("bri"), rgb=before.get("rgb"), transition_s=0.5)
