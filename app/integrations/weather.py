"""Weather from Open-Meteo (no key). Offline there is no weather: Kairo says so instead of making one up."""
from __future__ import annotations

import time

import httpx

from app.core.config import get_settings

CODES = {0: "senin", 1: "mai mult senin", 2: "parțial noros", 3: "înnorat", 45: "ceață", 48: "ceață", 51: "burniță",
         53: "burniță", 55: "burniță", 61: "ploaie slabă", 63: "ploaie", 65: "ploaie puternică", 71: "ninsoare slabă",
         73: "ninsoare", 75: "ninsoare puternică", 80: "averse", 81: "averse", 82: "averse puternice", 95: "furtună"}
_cache: dict = {}


async def current() -> dict:
    fresh = 900 if _cache.get("v", {}).get("temp") is not None else 60
    if _cache.get("t", 0) > time.time() - fresh:
        return _cache["v"]
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": s.latitude, "longitude": s.longitude, "timezone": s.timezone,
                "current": "temperature_2m,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
                "forecast_days": 2})
            r.raise_for_status()
            j = r.json()
        cur, d = j["current"], j["daily"]
        v = {"temp": round(cur["temperature_2m"]), "desc": CODES.get(cur["weather_code"], "—"),
             "max": round(d["temperature_2m_max"][0]), "min": round(d["temperature_2m_min"][0]),
             "rain_pct": d["precipitation_probability_max"][0], "sunrise": d["sunrise"][0][11:16],
             "sunset": d["sunset"][0][11:16], "simulated": False}
    except Exception:  # noqa: BLE001
        old = _cache.get("v")
        if old and old["temp"] is not None and time.time() - _cache.get("ok", 0) < 3 * 3600:
            return old  # a short outage: this morning's answer is still true enough
        v = {"temp": None, "desc": None, "max": None, "min": None, "rain_pct": None, "sunrise": None, "sunset": None,
             "simulated": True}
    else:
        _cache["ok"] = time.time()
    _cache.update(t=time.time(), v=v)
    return v


def text(w: dict) -> str:
    if w["temp"] is None:
        return "nu știu vremea acum"
    return f"{w['temp']}°, {w['desc']}, max {w['max']}° / min {w['min']}°" + (f", {w['rain_pct']}% ploaie" if w["rain_pct"] >= 30 else "")
