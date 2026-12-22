"""Home: WLED lights, music on the Google speaker, AC, weather, presence (via Home Assistant)."""
from __future__ import annotations

import time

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


# Moods: curated, smooth looks (slow speed, harmonious palettes). Names resolve against the strip's own lists.
MOODS = {
    "relax": {"effect": "Colorwaves", "palette": "Sunset", "speed": 40, "intensity": 120, "bri": 45},
    "ocean": {"effect": "Pacifica", "palette": "Ocean", "speed": 60, "intensity": 128, "bri": 55},
    "aurora": {"effect": "Aurora", "palette": "Aurora", "speed": 50, "intensity": 128, "bri": 55},
    "padure": {"effect": "Lake", "palette": "Forest", "speed": 40, "intensity": 128, "bri": 45},
    "foc": {"effect": "Candle Multi", "palette": "Fire", "speed": 70, "intensity": 100, "bri": 40},
    "lumanare": {"effect": "Candle Multi", "palette": "* Color 1", "colors": ["#ff9a3c"], "speed": 60, "intensity": 90, "bri": 30},
    "apus": {"effect": "Flow", "palette": "Sunset 2", "speed": 30, "intensity": 128, "bri": 50},
    "petrecere": {"effect": "Colorwaves", "palette": "Party", "speed": 150, "intensity": 160, "bri": 80},
    "chill": {"effect": "Plasma", "palette": "Orange & Teal", "speed": 30, "intensity": 100, "bri": 45},
    "vis": {"effect": "Colortwinkles", "palette": "April Night", "speed": 40, "intensity": 140, "bri": 35},
    "neon": {"effect": "Noise Pal", "palette": "Magred", "speed": 50, "intensity": 128, "bri": 60},
    "concentrare": {"effect": "Solid", "colors": ["#fff1dc"], "bri": 85},
    "lucru": {"effect": "Solid", "colors": ["#ffecd2"], "bri": 90},
    "seara": {"effect": "Solid", "colors": ["#ff8c3c"], "bri": 35},
    "noapte": {"effect": "Solid", "colors": ["#ff5a1e"], "bri": 4},
    "film": {"effect": "Solid", "colors": ["#3c2cff"], "bri": 12},
}


async def _apply(on=None, brightness=None, color=None, colors=None, effect=None, palette=None, speed=None,
                 intensity=None, transition_s: float = 0.8) -> dict:
    w = wled.get_wled()
    ls = await w.lists() if (effect not in (None, "") or palette not in (None, "")) else {"effects": [], "palettes": []}
    fx = wled.find(effect, ls["effects"]) if effect not in (None, "") else None
    pal = wled.find(palette, ls["palettes"]) if palette not in (None, "") else None
    if effect not in (None, "") and fx is None:
        raise ToolError(f"Banda nu are efectul „{effect}”. Câteva liniștite: {', '.join(wled.SMOOTH[:10])}.")
    if palette not in (None, "") and pal is None:
        raise ToolError(f"Banda nu are paleta „{palette}”.")
    if fx is not None and speed is None and ls["effects"][fx] not in ("Solid",):
        speed = 60  # slow by default: nobody wants a strip that flickers
    bri = None if brightness is None else round(max(0, min(100, brightness)) * 2.55)
    cols = colors or None
    turn_on = on if on is not None else (True if (bri or color or cols or fx is not None or pal is not None) else None)
    return await w.set(on=turn_on, bri=bri, rgb=color, colors=cols, effect=fx, palette=pal, speed=speed,
                       intensity=intensity, transition_s=transition_s)


def _describe(st: dict) -> str:
    if st.get("on") is False:
        return "Am stins lumina."
    bits = [f"{round((st.get('bri') or 0) / 2.55)}%"]
    if st.get("effect") and st["effect"] != "Solid":
        bits.append(f"efect {st['effect']}")
    if st.get("palette") and st.get("effect") != "Solid" and st["palette"] != "Default":
        bits.append(f"paleta {st['palette']}")
    if st.get("effect") in (None, "Solid"):
        bits.append("culoare " + "#%02x%02x%02x" % tuple(st.get("rgb") or (0, 0, 0)))
    return "Lumina: " + ", ".join(bits) + "."


@tool("home_lights", "Banda LED (WLED), control complet: pornit/oprit, luminozitate 0–100%, culoare sau până la 3 culori, "
      "efect (nume sau id, ex. Colorwaves, Pacifica, Aurora, Breathe, Solid), paletă (ex. Sunset, Ocean, Forest, Party, "
      "Aurora, Orange & Teal), viteză și intensitate 0–255, tranziție în secunde, aprindere lentă în X minute. "
      "O culoare fără efect = culoare plină (oprește efectul și paleta vechi).",
      {"on": {"type": "boolean"}, "brightness": {"type": "integer", "description": "0–100 %"},
       "color": {"type": "string", "description": "nume (cald, roșu, albastru…) sau #rrggbb"},
       "colors": {"type": "array", "items": {"type": "string"}, "description": "1–3 culori pentru efecte (#rrggbb)"},
       "effect": {"type": "string"}, "palette": {"type": "string"},
       "speed": {"type": "integer", "description": "0–255; 30–80 = lin"}, "intensity": {"type": "integer"},
       "transition_s": {"type": "number"}, "ramp_minutes": {"type": "number"}}, fast=True)
async def lights(on: bool | None = None, brightness: int | None = None, color: str | None = None,
                 colors: list | None = None, effect: str | None = None, palette: str | None = None,
                 speed: int | None = None, intensity: int | None = None, transition_s: float | None = None,
                 ramp_minutes: float | None = None) -> dict:
    if ramp_minutes:
        bri = None if brightness is None else round(max(0, min(100, brightness)) * 2.55)
        await wled.ramp(ramp_minutes, bri or 200, color or "răsărit")
        return {"message": f"Aprind lumina treptat, în {ramp_minutes:g} minute."}
    st = await _apply(on, brightness, color, colors, effect, palette, speed, intensity,
                      0.8 if transition_s is None else transition_s)
    out = {"message": _describe(st), "state": st}
    if st.get("effect") in wled.HARSH:
        out["note"] = "Efectul ăsta pâlpâie tare; dacă deranjează, propune unul lin."
    return out


@tool("home_lights_mood", "Pune o atmosferă lină gata gândită pe LED-uri: " + ", ".join(MOODS) + ". Poți schimba luminozitatea.",
      {"mood": {"type": "string"}, "brightness": {"type": "integer"}}, required=["mood"], fast=True)
async def lights_mood(mood: str, brightness: int | None = None) -> dict:
    key = wled.norm(mood)
    m = MOODS.get(key) or next((v for k, v in MOODS.items() if key in k or k in key), None)
    if not m:
        raise ToolError(f"Nu am atmosfera „{mood}”. Am: {', '.join(MOODS)}.")
    st = await _apply(True, brightness if brightness is not None else m["bri"], None, m.get("colors"), m["effect"],
                      m.get("palette", "Default" if m["effect"] != "Solid" else None), m.get("speed"), m.get("intensity"), 1.5)
    return {"message": _describe(st), "state": st}


@tool("home_lights_options", "Ce știe banda LED: starea acum (efect, paletă, culori) și lista completă de efecte și palete "
      "de pe bandă, cu cele line și cele care pâlpâie marcate.", fast=True)
async def lights_options() -> dict:
    w = wled.get_wled()
    ls = await w.lists()
    st = await w.state()
    smooth = [e for e in ls["effects"] if e in wled.SMOOTH]
    harsh = [e for e in ls["effects"] if e in wled.HARSH]
    return {"state": st, "effects": ls["effects"], "palettes": ls["palettes"], "smooth": smooth, "harsh": harsh,
            "moods": list(MOODS), "message": _describe(st) + f" Banda are {len(ls['effects'])} efecte și {len(ls['palettes'])} palete."}


@tool("home_lights_raw", "Pentru expert: trimite JSON brut la WLED /json/state (ex. segmente diferite, transition, "
      "nightlight, preset `ps`). Folosește doar când home_lights nu ajunge.",
      {"payload": {"type": "object"}}, required=["payload"], fast=True)
async def lights_raw(payload: dict) -> dict:
    st = await wled.get_wled().raw(payload)
    return {"message": _describe(st), "state": st}


@tool("home_scene", "Pune o scenă de lumini (seara, lucru, noapte, film sau una salvată).", {"name": {"type": "string"}},
      required=["name"], fast=True)
async def scene(name: str) -> dict:
    sc = scenes()
    key = name.lower().replace("ă", "a").replace("ș", "s").strip()
    s = sc.get(key) or next((v for k, v in sc.items() if key in k), None)
    if not s:
        if wled.norm(name) in MOODS:
            return await lights_mood(name)
        raise ToolError(f"Nu am scena „{name}”. Am: {', '.join(sc)}; atmosfere: {', '.join(MOODS)}.")
    await wled.get_wled().set(on=True, bri=s["bri"], rgb=s["rgb"], transition_s=1.5, effect=s.get("fx"),
                              palette=s.get("pal"), speed=s.get("sx"), intensity=s.get("ix"))
    return {"message": f"Scena {name}."}


@tool("home_save_scene", "Salvează lumina curentă (culoare, efect, paletă) ca scenă cu nume.", {"name": {"type": "string"}},
      required=["name"])
async def save_scene(name: str) -> dict:
    st = await wled.get_wled().state()
    sc = scenes()
    sc[name.lower()] = {"bri": st["bri"], "rgb": st["rgb"], "fx": st.get("fx"), "pal": st.get("pal"),
                        "sx": st.get("sx"), "ix": st.get("ix")}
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


_no_sensor_until = 0.0


async def presence() -> bool | None:
    from app.modules import desk
    p = desk.present()   # the desk's own sensor, when it reported recently
    if p is not None:
        return p
    global _no_sensor_until
    if time.monotonic() < _no_sensor_until:
        return None
    st = await get_ha().state(get_settings().ha_presence_entity)
    if not st:                  # Home Assistant has no such sensor: don't ask again every 20 seconds
        _no_sensor_until = time.monotonic() + 3600
        return None
    return st.get("state") == "on"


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
