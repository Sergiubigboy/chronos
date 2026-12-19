"""Music on the Google speaker. One service, two backends, automatic fallback:

1. Music Assistant (HA add-on, Cast + Spotify as source): plays on the Cast speaker directly,
   no "active Spotify device" needed. Service: music_assistant.play_media.
2. Google Assistant SDK through HA (the old trick): sends the text command
   "play … on Sergiu speaker"; the speaker starts Spotify by itself.
"""
from __future__ import annotations

import logging

from app.core.config import get_settings
from app.integrations.home_assistant import get_ha

log = logging.getLogger("kairo.music")
SPEAKER_NAME = "Sergiu speaker"


async def _ma_play(query: str, media_type: str = "playlist") -> None:
    s = get_settings()
    await get_ha().call("music_assistant", "play_media", {"entity_id": s.ha_speaker_entity, "media_id": query,
                                                          "media_type": media_type, "enqueue": "replace"})


async def _ga_play(query: str) -> None:
    await get_ha().call("google_assistant_sdk", "send_text_command", {"command": f"play {query} on {SPEAKER_NAME}"})


_caps: dict | None = None


async def capabilities(refresh: bool = False) -> dict:
    """Which backends this Home Assistant really has, and whether the speaker entity exists. Cached."""
    global _caps
    if _caps is not None and not refresh:
        return _caps
    s = get_settings()
    ha = get_ha()
    caps = {"ha": False, "ma": False, "ga": False, "speaker": False, "error": None}
    try:
        sv = await ha.services()
        caps["ha"] = True
        caps["ma"] = "play_media" in sv.get("music_assistant", [])
        caps["ga"] = "send_text_command" in sv.get("google_assistant_sdk", [])
        caps["speaker"] = (await ha.state(s.ha_speaker_entity)) is not None
    except Exception as e:  # noqa: BLE001
        caps["error"] = _human(e)
    _caps = caps
    return caps


def _human(e: Exception) -> str:
    import httpx
    url = get_settings().ha_url or "(HA_URL gol în .env)"
    if isinstance(e, httpx.ConnectError | httpx.ConnectTimeout):
        return f"nu ajung la Home Assistant ({url}); ești în aceeași rețea?"
    if isinstance(e, httpx.TimeoutException):
        return f"Home Assistant ({url}) nu răspunde"
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code in (401, 403):
            return "Home Assistant refuză tokenul (HA_TOKEN)"
        return f"Home Assistant a răspuns {code}: {e.response.text[:120]}"
    return f"{type(e).__name__}: {e}"


async def play(query: str, media_type: str = "playlist") -> dict:
    backend = get_settings().music_backend
    if backend == "auto":
        caps = await capabilities()
        order = (["ma"] if caps["ma"] and caps["speaker"] else []) + (["ga"] if caps["ga"] or not caps["ha"] else [])
        if caps["ha"] and not order:
            return {"ok": False, "errors": ["Home Assistant nu are nici Music Assistant (cu boxa "
                                            f"{get_settings().ha_speaker_entity}), nici Google Assistant SDK"]}
        order = order or ["ma", "ga"]
    else:
        order = {"music_assistant": ["ma"], "google_assistant": ["ga"], "sim": ["ma"]}.get(backend, ["ma", "ga"])
    errors = []
    for b in order:
        try:
            await (_ma_play(query, media_type) if b == "ma" else _ga_play(query))
            return {"ok": True, "backend": "Music Assistant" if b == "ma" else "Google Assistant"}
        except Exception as e:  # noqa: BLE001
            log.warning("music backend %s failed: %s", b, e)
            errors.append(("Music Assistant: " if b == "ma" else "Google Assistant: ") + _human(e))
    return {"ok": False, "errors": errors}


async def command(action: str) -> dict:
    """pause | resume | stop | next | previous"""
    s = get_settings()
    svc = {"pause": "media_pause", "resume": "media_play", "stop": "media_stop", "next": "media_next_track",
           "previous": "media_previous_track"}[action]
    try:
        await get_ha().call("media_player", svc, {"entity_id": s.ha_speaker_entity})
        return {"ok": True}
    except Exception:  # noqa: BLE001
        phrase = {"pause": "pause the music", "resume": "resume the music", "stop": "stop the music",
                  "next": "next song", "previous": "previous song"}[action]
        await get_ha().call("google_assistant_sdk", "send_text_command", {"command": phrase})
        return {"ok": True, "backend": "Google Assistant (rezervă)"}


async def volume(level: float) -> None:
    await get_ha().call("media_player", "volume_set", {"entity_id": get_settings().ha_speaker_entity,
                                                       "volume_level": max(0.0, min(1.0, level))})
