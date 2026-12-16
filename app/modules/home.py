"""Home: WLED lights, music on the Google speaker, AC, weather, presence (via Home Assistant)."""
from __future__ import annotations

from app.core.config import get_settings
from app.core.db import get_db
from app.core.tools import ToolError, tool
from app.integrations import music, weather, wled
from app.integrations.home_assistant import get_ha

DEFAULT_SCENES = {
    "seara": {"bri": 90, "rgb": [255, 140, 60]},
    "lucru": {"bri": 220, "rgb": [255, 236, 210]},
    "noapte": {"bri": 8, "rgb": [255, 90, 30]},
    "film": {"bri": 30, "rgb": [80, 60, 255]},
}


def scenes() -> dict:
    db = get_db()
    sc = db.kv_get("home.scenes")
    if sc is None:
        sc = dict(DEFAULT_SCENES)
        for s in db.kv_get("home.legacy_scenes", []) or []:
            if isinstance(s, dict) and s.get("name"):
                sc[s["name"].lower()] = {"bri": int(s.get("brightness", 128) * (2.55 if s.get("brightness", 0) <= 100 else 1)),
                                         "rgb": s.get("color") or [255, 170, 90]}
        db.kv_set("home.scenes", sc)
    return sc


@tool("home_lights", "Controlează banda LED (WLED): pornit/oprit, luminozitate 0–100%, culoare, creștere lentă în X minute.",
      {"on": {"type": "boolean"}, "brightness": {"type": "integer", "description": "0–100 %"},
       "color": {"type": "string", "description": "nume (cald, roșu, albastru…) sau #rrggbb"},
       "ramp_minutes": {"type": "number"}}, fast=True)
async def lights(on: bool | None = None, brightness: int | None = None, color: str | None = None,
                 ramp_minutes: float | None = None) -> dict:
    bri = None if brightness is None else round(max(0, min(100, brightness)) * 2.55)
    if ramp_minutes:
        await wled.ramp(ramp_minutes, bri or 200, color or "răsărit")
        return {"message": f"Aprind lumina treptat, în {ramp_minutes:g} minute."}
    st = await wled.get_wled().set(on=on if on is not None else (True if bri or color else None), bri=bri, rgb=color)
    return {"message": "Am stins lumina." if st["on"] is False else f"Lumina: {round(st['bri'] / 2.55)}%.", "state": st}


@tool("home_scene", "Pune o scenă de lumini (seara, lucru, noapte, film sau una salvată).", {"name": {"type": "string"}},
      required=["name"], fast=True)
async def scene(name: str) -> dict:
    sc = scenes()
    key = name.lower().replace("ă", "a").replace("ș", "s").strip()
    s = sc.get(key) or next((v for k, v in sc.items() if key in k), None)
    if not s:
        raise ToolError(f"Nu am scena „{name}”. Am: {', '.join(sc)}.")
    await wled.get_wled().set(on=True, bri=s["bri"], rgb=s["rgb"], transition_s=1.5)
    return {"message": f"Scena {name}."}


@tool("home_save_scene", "Salvează lumina curentă ca scenă cu nume.", {"name": {"type": "string"}}, required=["name"])
async def save_scene(name: str) -> dict:
    st = await wled.get_wled().state()
    sc = scenes()
    sc[name.lower()] = {"bri": st["bri"], "rgb": st["rgb"]}
    get_db().kv_set("home.scenes", sc)
    return {"message": f"Am salvat scena {name}."}


@tool("home_music_play", "Pune muzică pe boxa Google (playlist, artist, piesă).",
      {"query": {"type": "string"}, "volume": {"type": "number", "description": "0–1"}}, required=["query"], fast=True)
async def music_play(query: str, volume: float | None = None) -> dict:
    if volume is not None:
        await music.volume(volume)
    r = await music.play(query)
    if not r["ok"]:
        raise ToolError("Nu am reușit să pornesc muzica: " + "; ".join(r["errors"]))
    return {"message": f"Pun {query}.", "backend": r["backend"]}


@tool("home_music", "Comenzi muzică: pause, resume, stop, next, previous.",
      {"action": {"type": "string", "enum": ["pause", "resume", "stop", "next", "previous"]}}, required=["action"], fast=True)
async def music_cmd(action: str) -> dict:
    await music.command(action)
    return {"message": {"pause": "Pauză.", "resume": "Continui.", "stop": "Oprit.", "next": "Următoarea.",
                        "previous": "Înapoi."}[action]}


@tool("home_volume", "Volumul boxei (0–100).", {"level": {"type": "integer"}}, required=["level"], fast=True)
async def volume(level: int) -> dict:
    await music.volume(level / 100)
    return {"message": f"Volum {level}."}


@tool("home_ac", "Aerul condiționat: off, cool, heat, auto, cu temperatură.",
      {"mode": {"type": "string", "enum": ["off", "cool", "heat", "auto", "dry", "fan_only"]}, "temperature": {"type": "number"}},
      required=["mode"], fast=True)
async def ac(mode: str, temperature: float | None = None) -> dict:
    ent = get_settings().ha_ac_entity
    ha = get_ha()
    if mode == "off":
        await ha.call("climate", "turn_off", {"entity_id": ent})
        return {"message": "Am oprit aerul."}
    await ha.call("climate", "set_hvac_mode", {"entity_id": ent, "hvac_mode": mode})
    if temperature:
        await ha.call("climate", "set_temperature", {"entity_id": ent, "temperature": temperature})
    return {"message": f"Aer pe {mode}" + (f", {temperature:g}°." if temperature else ".")}


@tool("home_weather", "Vremea în Târgu Mureș acum și azi.", fast=True)
async def weather_now() -> dict:
    w = await weather.current()
    return {"weather": w, "message": weather.text(w)}


async def presence() -> bool | None:
    st = await get_ha().state(get_settings().ha_presence_entity)
    return None if not st else st.get("state") == "on"


@tool("home_status", "Starea casei: lumini, muzică, aer, prezență la birou, vreme.", fast=True)
async def status() -> dict:
    s = get_settings()
    ha = get_ha()
    light = await wled.get_wled().state()
    speaker = await ha.state(s.ha_speaker_entity) or {}
    acs = await ha.state(s.ha_ac_entity) or {}
    w = await weather.current()
    pres = await presence()
    return {"lights": light, "music": {"state": speaker.get("state"), "title": (speaker.get("attributes") or {}).get("media_title"),
                                        "volume": (speaker.get("attributes") or {}).get("volume_level")},
            "ac": {"state": acs.get("state"), "target": (acs.get("attributes") or {}).get("temperature"),
                   "current": (acs.get("attributes") or {}).get("current_temperature")},
            "presence": pres, "weather": w, "scenes": list(scenes()),
            "simulated": {"wled": getattr(wled.get_wled(), "simulated", False), "ha": getattr(ha, "simulated", False)},
            "message": f"Lumina {'aprinsă' if light.get('on') else 'stinsă'}, muzica {speaker.get('state', '?')}, "
                       f"aer {acs.get('state', '?')}, {weather.text(w)}."}
