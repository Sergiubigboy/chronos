"""Home Assistant REST API. SimHA keeps entity states in memory and records service calls."""
from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings


@dataclass
class SimHA:
    simulated: bool = True
    states: dict = field(default_factory=lambda: {
        "climate.ac": {"state": "off", "attributes": {"temperature": 22, "current_temperature": 21.5}},
        "binary_sensor.desk_presence": {"state": "on", "attributes": {}},
        "media_player.sergiu_speaker": {"state": "idle", "attributes": {"volume_level": 0.3}},
        "sensor.outdoor_temperature": {"state": "3.0", "attributes": {"unit_of_measurement": "°C"}},
    })
    calls: list = field(default_factory=list)
    fail_services: set = field(default_factory=set)

    async def state(self, entity_id: str) -> dict | None:
        s = self.states.get(entity_id)
        return {"entity_id": entity_id, **s} if s else None

    async def services(self) -> dict:
        return {"music_assistant": ["play_media"], "google_assistant_sdk": ["send_text_command"],
                "media_player": ["media_play", "volume_set"], "climate": ["set_hvac_mode"]}

    async def call(self, domain: str, service: str, data: dict | None = None) -> list:
        key = f"{domain}.{service}"
        if key in self.fail_services:
            raise RuntimeError(f"simulated failure: {key}")
        self.calls.append({"service": key, "data": data or {}})
        ent = (data or {}).get("entity_id")
        if domain == "climate" and ent:
            st = self.states.setdefault(ent, {"state": "off", "attributes": {}})
            if service == "turn_off":
                st["state"] = "off"
            elif service == "set_hvac_mode":
                st["state"] = data.get("hvac_mode", "cool")
            elif service == "set_temperature":
                st["attributes"]["temperature"] = data.get("temperature")
                st["state"] = data.get("hvac_mode", st["state"] if st["state"] != "off" else "heat_cool")
        if domain in ("media_player", "music_assistant") and ent:
            st = self.states.setdefault(ent, {"state": "idle", "attributes": {}})
            if service in ("play_media", "media_play"):
                st["state"] = "playing"
                if "media_id" in (data or {}):
                    st["attributes"]["media_title"] = data["media_id"]
            elif service in ("media_pause", "media_stop"):
                st["state"] = "paused"
            elif service == "volume_set":
                st["attributes"]["volume_level"] = data.get("volume_level")
        return []


class HomeAssistant:
    simulated = False

    def __init__(self, url: str, token: str) -> None:
        self.url = url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    async def state(self, entity_id: str) -> dict | None:
        async with httpx.AsyncClient(timeout=6, headers=self.headers) as c:
            r = await c.get(f"{self.url}/api/states/{entity_id}")
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()

    async def services(self) -> dict:
        """{domain: [service, …]} – what this Home Assistant can actually do."""
        async with httpx.AsyncClient(timeout=6, headers=self.headers) as c:
            r = await c.get(f"{self.url}/api/services")
            r.raise_for_status()
            return {d["domain"]: list((d.get("services") or {}).keys()) for d in r.json()}

    async def call(self, domain: str, service: str, data: dict | None = None) -> list:
        async with httpx.AsyncClient(timeout=10, headers=self.headers) as c:
            r = await c.post(f"{self.url}/api/services/{domain}/{service}", json=data or {})
            r.raise_for_status()
            return r.json() if r.content else []


_ha = None


def get_ha():
    global _ha
    if _ha is None:
        s = get_settings()
        _ha = HomeAssistant(s.ha_url, s.ha_token) if s.ha_url and s.ha_token else SimHA()
    return _ha


def set_ha(h) -> None:
    global _ha
    _ha = h
