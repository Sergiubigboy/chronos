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


# Effects and palettes WLED ships with (0.14/0.15). The real list is read from the strip (/json/effects,
# /json/palettes); these are only used by the simulator and as a fallback.
SIM_EFFECTS = ["Solid", "Blink", "Breathe", "Wipe", "Wipe Random", "Random Colors", "Sweep", "Dynamic", "Colorloop",
               "Rainbow", "Scan", "Scan Dual", "Fade", "Theater", "Theater Rainbow", "Running", "Saw", "Twinkle",
               "Dissolve", "Dissolve Rnd", "Sparkle", "Sparkle Dark", "Sparkle+", "Strobe", "Strobe Rainbow",
               "Strobe Mega", "Blink Rainbow", "Android", "Chase", "Chase Random", "Chase Rainbow", "Chase Flash",
               "Chase Flash Rnd", "Rainbow Runner", "Colorful", "Traffic Light", "Sweep Random", "Chase 2",
               "Aurora", "Stream", "Scanner", "Lighthouse", "Fireworks", "Rain", "Tetrix", "Fire Flicker",
               "Gradient", "Loading", "Rolling Balls", "Fairy", "Two Dots", "Fairytwinkle", "Running Dual",
               "RSVD", "Chase 3", "Tri Wipe", "Tri Fade", "Lightning", "ICU", "Multi Comet", "Scanner Dual",
               "Stream 2", "Oscillate", "Pride 2015", "Juggle", "Palette", "Fire 2012", "Colorwaves", "Bpm",
               "Fill Noise", "Noise 1", "Noise 2", "Noise 3", "Noise 4", "Colortwinkles", "Lake", "Meteor",
               "Meteor Smooth", "Railway", "Ripple", "Twinklefox", "Twinklecat", "Halloween Eyes", "Solid Pattern",
               "Solid Pattern Tri", "Spots", "Spots Fade", "Glitter", "Candle", "Fireworks Starburst",
               "Fireworks 1D", "Bouncing Balls", "Sinelon", "Sinelon Dual", "Sinelon Rainbow", "Popcorn", "Drip",
               "Plasma", "Percent", "Ripple Rainbow", "Heartbeat", "Pacifica", "Candle Multi", "Solid Glitter",
               "Sunrise", "Phased", "Twinkleup", "Noise Pal", "Sine", "Phased Noise", "Flow", "Chunchun",
               "Dancing Shadows", "Washing Machine", "Rotozoomer", "Blends", "TV Simulator", "Dynamic Smooth"]
SIM_PALETTES = ["Default", "* Random Cycle", "* Color 1", "* Colors 1&2", "* Color Gradient", "* Colors Only", "Party",
                "Cloud", "Lava", "Ocean", "Forest", "Rainbow", "Rainbow Bands", "Sunset", "Rivendell", "Breeze",
                "Red & Blue", "Yellowout", "Analogous", "Splash", "Pastel", "Sunset 2", "Beach", "Vintage",
                "Departure", "Landscape", "Beech", "Sherbet", "Hult", "Hult 64", "Drywet", "Jul", "Grintage",
                "Rewhi", "Tertiary", "Fire", "Icefire", "Cyane", "Light Pink", "Autumn", "Magenta", "Magred",
                "Yelmag", "Yelblu", "Orange & Teal", "Tiamat", "April Night", "Orangery", "C9", "Sakura", "Aurora",
                "Atlantica", "C9 2", "C9 New", "Temperature", "Aurora 2", "Retro Clown", "Candy", "Toxy Reaf",
                "Fairy Reaf", "Semi Blue", "Pink Candy", "Red Reaf", "Aqua Flash", "Yelblu Hot", "Lite Light",
                "Red Flash", "Blink Red", "Red Shift", "Red Tide", "Candy2"]

# Effects that flash, strobe or chase hard: never picked unless Sergiu asks for that exact effect.
HARSH = {"Blink", "Strobe", "Strobe Rainbow", "Strobe Mega", "Blink Rainbow", "Chase Flash", "Chase Flash Rnd",
         "Lightning", "Traffic Light", "Android", "Random Colors", "Dissolve Rnd", "Fireworks", "Fireworks 1D",
         "Fireworks Starburst", "Popcorn", "Halloween Eyes", "Washing Machine", "Railway", "ICU", "Bpm",
         "Heartbeat", "Sparkle+", "Theater Rainbow", "Rotozoomer", "Percent", "Loading", "TV Simulator"}
# Slow, smooth effects that look good on a desk/floor strip.
SMOOTH = ["Solid", "Breathe", "Colorwaves", "Pacifica", "Aurora", "Lake", "Flow", "Palette", "Plasma",
          "Colortwinkles", "Twinklefox", "Candle Multi", "Noise Pal", "Blends", "Gradient", "Dynamic Smooth",
          "Sunrise", "Fill Noise", "Phased", "Sine"]


def norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return "".join(ch for ch in s if ch.isalnum())


def find(name, names: list[str]) -> int | None:
    """Effect/palette by id or (fuzzy) name."""
    if name is None or name == "":
        return None
    if isinstance(name, int) or (isinstance(name, str) and name.strip().isdigit()):
        i = int(name)
        return i if 0 <= i < len(names) else None
    n = norm(name)
    keys = [norm(x) for x in names]
    if n in keys:
        return keys.index(n)
    for i, k in enumerate(keys):
        if k and (k.startswith(n) or n.startswith(k)):
            return i
    for i, k in enumerate(keys):
        if n in k:
            return i
    return None


def _seg_patch(colors, effect, palette, speed, intensity) -> dict:
    seg: dict = {}
    if colors:
        seg["col"] = [list(color(c)) for c in colors[:3]]
    if effect is not None:
        seg["fx"] = effect
    if palette is not None:
        seg["pal"] = palette
    if speed is not None:
        seg["sx"] = max(0, min(255, int(speed)))
    if intensity is not None:
        seg["ix"] = max(0, min(255, int(intensity)))
    return seg


def _plan(rgb, colors, effect, palette) -> tuple[list | None, int | None, int | None]:
    """A plain colour with no effect named means a solid colour: drop the running effect and palette, otherwise WLED
    keeps the old palette and the colour seems not to change."""
    cols = colors or ([rgb] if rgb is not None else None)
    if cols and effect is None:
        effect = 0
        if palette is None:
            palette = 0
    return cols, effect, palette


@dataclass
class SimWLED:
    on: bool = False
    bri: int = 0
    rgb: tuple = (255, 170, 90)
    fx: int = 0
    pal: int = 0
    sx: int = 128
    ix: int = 128
    history: list = field(default_factory=list)
    simulated: bool = True

    async def set(self, on: bool | None = None, bri: int | None = None, rgb=None, transition_s: float = 0.7,
                  effect: int | None = None, segment: int | None = None, colors: list | None = None,
                  palette: int | None = None, speed: int | None = None, intensity: int | None = None) -> dict:
        cols, effect, palette = _plan(rgb, colors, effect, palette)
        if on is not None:
            self.on = on
        if bri is not None:
            self.bri = max(0, min(255, int(bri)))
        if cols:
            self.rgb = color(cols[0])
        for k, v in (("fx", effect), ("pal", palette), ("sx", speed), ("ix", intensity)):
            if v is not None:
                setattr(self, k, int(v))
        self.history.append({"on": self.on, "bri": self.bri, "rgb": self.rgb, "tt": transition_s, "fx": effect,
                             "pal": palette, "sx": speed, "ix": intensity, "seg": segment})
        return await self.state()

    async def state(self) -> dict:
        return {"on": self.on, "bri": self.bri, "rgb": list(self.rgb), "fx": self.fx, "pal": self.pal,
                "effect": SIM_EFFECTS[self.fx], "palette": SIM_PALETTES[self.pal], "sx": self.sx, "ix": self.ix,
                "simulated": True}

    async def lists(self) -> dict:
        return {"effects": SIM_EFFECTS, "palettes": SIM_PALETTES}

    async def snapshot(self) -> dict:
        return {k: getattr(self, k) for k in ("on", "bri", "rgb", "fx", "pal", "sx", "ix")}

    async def restore(self, snap: dict) -> None:
        for k, v in snap.items():
            setattr(self, k, v)
        self.history.append({**snap, "restore": True})

    async def raw(self, payload: dict) -> dict:
        self.history.append({"raw": payload})
        if "on" in payload:
            self.on = bool(payload["on"])
        if "bri" in payload:
            self.bri = int(payload["bri"])
        return await self.state()


class WLED:
    simulated = False

    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")
        self._lists: dict | None = None

    async def _segments(self, c: httpx.AsyncClient) -> list[int]:
        try:
            r = await c.get(f"{self.url}/json/state")
            return [s.get("id", i) for i, s in enumerate(r.json().get("seg") or [])] or [0]
        except (httpx.HTTPError, ValueError):
            return [0]

    async def set(self, on: bool | None = None, bri: int | None = None, rgb=None, transition_s: float = 0.7,
                  effect: int | None = None, segment: int | None = None, colors: list | None = None,
                  palette: int | None = None, speed: int | None = None, intensity: int | None = None) -> dict:
        cols, effect, palette = _plan(rgb, colors, effect, palette)
        body: dict = {"tt": int(min(65535, transition_s * 10))}
        if on is not None:
            body["on"] = on
        if bri is not None:
            body["bri"] = max(0, min(255, int(bri)))
        seg = _seg_patch(cols, effect, palette, speed, intensity)
        async with httpx.AsyncClient(timeout=4) as c:
            if seg:  # every segment, not just the first: a strip split in segments otherwise changes only in part
                ids = [segment] if segment is not None else await self._segments(c)
                body["seg"] = [{"id": i, **seg} for i in ids]
            r = await c.post(f"{self.url}/json/state", json=body)
            r.raise_for_status()
        return await self.state()

    async def raw(self, payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.post(f"{self.url}/json/state", json=payload)
            r.raise_for_status()
        return await self.state()

    async def snapshot(self) -> dict:
        """The whole look of this strip, every segment, in a form WLED takes back."""
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.get(f"{self.url}/json/state")
            r.raise_for_status()
        s = r.json()
        keep = ("id", "on", "bri", "col", "fx", "sx", "ix", "pal", "c1", "c2", "c3", "o1", "o2", "o3")
        return {"on": s.get("on"), "bri": s.get("bri"), "seg": [{k: g[k] for k in keep if k in g} for g in s.get("seg") or []]}

    async def restore(self, snap: dict) -> None:
        async with httpx.AsyncClient(timeout=4) as c:
            (await c.post(f"{self.url}/json/state", json={**snap, "tt": 5})).raise_for_status()

    async def lists(self) -> dict:
        if self._lists is None:
            async with httpx.AsyncClient(timeout=4) as c:
                fx = (await c.get(f"{self.url}/json/effects")).json()
                pal = (await c.get(f"{self.url}/json/palettes")).json()
            self._lists = {"effects": fx, "palettes": pal}
        return self._lists

    async def state(self) -> dict:
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.get(f"{self.url}/json/state")
            r.raise_for_status()
            s = r.json()
        seg = (s.get("seg") or [{}])[0]
        col = seg.get("col", [[0, 0, 0]])[0][:3]
        out = {"on": s.get("on"), "bri": s.get("bri"), "rgb": col, "fx": seg.get("fx"), "pal": seg.get("pal"),
               "sx": seg.get("sx"), "ix": seg.get("ix"), "segments": len(s.get("seg") or []), "simulated": False}
        try:
            ls = await self.lists()
            out["effect"] = ls["effects"][out["fx"]] if out["fx"] is not None else None
            out["palette"] = ls["palettes"][out["pal"]] if out["pal"] is not None else None
        except (httpx.HTTPError, IndexError, TypeError, ValueError):
            pass
        return out


class WLEDGroup:
    """Several strips (e.g. desk + floor) driven together; one being offline doesn't stop the rest."""
    simulated = False

    def __init__(self, urls: list[str]) -> None:
        self.strips = [WLED(u) for u in urls]

    async def _all(self, method: str, *a, **kw) -> dict:
        res = await asyncio.gather(*(getattr(w, method)(*a, **kw) for w in self.strips), return_exceptions=True)
        ok = [r for r in res if isinstance(r, dict)]
        if not ok:
            raise res[0]  # type: ignore[misc]
        for r in res:
            if isinstance(r, Exception):
                log.warning("WLED strip failed: %s", r)
        return ok[0]

    async def set(self, **kw) -> dict:
        return await self._all("set", **kw)

    async def raw(self, payload: dict) -> dict:
        return await self._all("raw", payload)

    async def snapshot(self) -> list[dict | None]:
        got = await asyncio.gather(*(w.snapshot() for w in self.strips), return_exceptions=True)
        return [g if isinstance(g, dict) else None for g in got]

    async def restore(self, snap: list[dict | None]) -> None:
        await asyncio.gather(*(w.restore(s) for w, s in zip(self.strips, snap) if s), return_exceptions=True)

    async def lists(self) -> dict:
        for w in self.strips:
            try:
                return await w.lists()
            except httpx.HTTPError as e:
                log.warning("WLED lists: %s", e)
        raise httpx.ConnectError("no WLED strip reachable")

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
    before = await w.snapshot()
    pause = 0 if w.simulated else period_s / 2
    try:
        for _ in range(times):
            await w.set(on=True, bri=255, rgb=rgb, transition_s=period_s / 2)
            await asyncio.sleep(pause)
            await w.set(bri=20, transition_s=period_s / 2)
            await asyncio.sleep(pause)
    finally:
        await w.restore(before)
