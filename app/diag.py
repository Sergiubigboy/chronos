"""Health check of everything Kairo talks to: LEDs, Home Assistant, music, Gemini, Claude, Telegram.

    python -m app.diag            # checks, no side effects
    python -m app.diag --brain    # also asks Claude one short question (uses the subscription)

Also exposed as the `system_diagnose` tool, so Kairo can say what's broken instead of guessing.
"""
from __future__ import annotations

import asyncio
import sys

import httpx

from app.core.config import get_settings


async def _wled() -> list[dict]:
    from app.integrations import wled
    s = get_settings()
    urls = [u.strip() for u in s.wled_url.split(",") if u.strip()]
    if not urls:
        return [{"name": "LED-uri", "ok": None, "detail": "nicio bandă în .env (WLED_URL sau WLED_IP_MAIN/FLOOR) – simulez"}]
    out = []
    for u in urls:
        w = wled.WLED(u)
        try:
            st = await w.state()
            ls = await w.lists()
            out.append({"name": f"LED {u}", "ok": True,
                        "detail": f"{'aprinsă' if st['on'] else 'stinsă'}, {round(st['bri'] / 2.55)}%, efect {st.get('effect')}, "
                                  f"paletă {st.get('palette')}, {st.get('segments')} segmente; {len(ls['effects'])} efecte, "
                                  f"{len(ls['palettes'])} palete"})
        except (httpx.HTTPError, ValueError) as e:
            out.append({"name": f"LED {u}", "ok": False, "detail": f"nu răspunde ({type(e).__name__}); e pornită și în aceeași rețea?"})
    return out


async def _ha_music() -> list[dict]:
    from app.integrations import music
    s = get_settings()
    if not (s.ha_url and s.ha_token):
        return [{"name": "Home Assistant", "ok": None, "detail": "HA_URL/HA_TOKEN lipsesc din .env – simulez"}]
    caps = await music.capabilities(refresh=True)
    if caps["error"]:
        return [{"name": "Home Assistant", "ok": False, "detail": caps["error"]}]
    rows = [{"name": "Home Assistant", "ok": True, "detail": s.ha_url}]
    backends = [n for n, k in (("Music Assistant", "ma"), ("Google Assistant SDK", "ga")) if caps[k]]
    rows.append({"name": "Muzică", "ok": bool(backends),
                 "detail": (", ".join(backends) or "nici Music Assistant, nici Google Assistant SDK în HA")
                 + ("" if caps["speaker"] else f"; entitatea {s.ha_speaker_entity} nu există în HA")})
    return rows


async def _gemini() -> dict:
    key = get_settings().gemini_api_key
    if not key:
        return {"name": "Gemini (voce)", "ok": False, "detail": "GEMINI_API_KEY lipsește"}
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1},
                            headers={"x-goog-api-key": key})
        return {"name": "Gemini (voce)", "ok": r.status_code == 200,
                "detail": "cheia merge" if r.status_code == 200 else f"cheia e refuzată ({r.status_code})"}
    except httpx.HTTPError as e:
        return {"name": "Gemini (voce)", "ok": False, "detail": f"nu ajung la Google ({type(e).__name__})"}


async def _claude(ask: bool) -> dict:
    from app.agent.brain import brain
    s = get_settings()
    if brain.backend is None:
        why = "BRAIN_ENABLED=false" if not s.brain_enabled else "lipsește CLAUDE_CODE_OAUTH_TOKEN (rulează `claude setup-token`)"
        return {"name": "Claude (creierul)", "ok": False,
                "detail": f"{why} – fără el, vocea răspunde singură și nu poate gândi, organiza sau schimba codul"}
    if not ask:
        return {"name": "Claude (creierul)", "ok": True, "detail": "token prezent (rulează cu --brain ca să-l testez)"}
    try:
        out = await asyncio.wait_for(brain.backend.ask("Răspunde doar cu: merge"), 90)
        return {"name": "Claude (creierul)", "ok": "merge" in out.lower(), "detail": f"a răspuns: {out[:60]}"}
    except Exception as e:  # noqa: BLE001
        return {"name": "Claude (creierul)", "ok": False, "detail": f"{type(e).__name__}: {str(e)[:150]}"}


def _telegram() -> dict:
    s = get_settings()
    ok = bool(s.telegram_bot_token and s.telegram_owner_id)
    return {"name": "Telegram", "ok": ok or None, "detail": "configurat" if ok else "nu e configurat (opțional)"}


def _printer() -> dict:
    from app.modules import printer
    s = printer.status()
    return {"name": "Imprimanta 3D", "ok": s["online"] if s["configured"] else None,
            "detail": s["line"] if s["configured"] else "nu e legată (Setări, Imprimantă)"}


async def run(ask_brain: bool = False) -> list[dict]:
    rows: list[dict] = []
    rows += await _wled()
    rows += await _ha_music()
    rows.append(await _gemini())
    rows.append(await _claude(ask_brain))
    rows.append(_telegram())
    rows.append(_printer())
    from app.modules import agenda
    rows += [{"name": f"Calendar {c['name']}", "ok": c["ok"], "detail": c.get("why") or "îl citesc"} for c in agenda.status()]
    return rows


def text(rows: list[dict]) -> str:
    mark = {True: "OK ", False: "NU ", None: "-- "}
    return "\n".join(f"{mark[r['ok']]} {r['name']}: {r['detail']}" for r in rows)


def main() -> None:
    rows = asyncio.run(run("--brain" in sys.argv))
    print(text(rows))
    sys.exit(0 if all(r["ok"] is not False for r in rows) else 1)


if __name__ == "__main__":
    main()
