"""HTTP/WS client to the core – the voice process has no database of its own."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import websockets

from app.core.config import get_settings

log = logging.getLogger("kairo.voice")


class Core:
    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        s = get_settings()
        self.c = client or httpx.AsyncClient(base_url=s.core_url, headers={"x-core-token": s.core_token}, timeout=180)

    async def chat(self, text: str) -> str:
        r = await self.c.post("/api/chat", json={"text": text, "channel": "voice"})
        r.raise_for_status()
        return r.json().get("text") or ""

    async def tool(self, name: str, args: dict | None = None) -> dict:
        r = await self.c.post(f"/api/tools/{name}", json=args or {})
        r.raise_for_status()
        return r.json()

    async def fast_tools(self) -> list[dict]:
        r = await self.c.get("/api/tools", params={"fast": 1})
        r.raise_for_status()
        return r.json()

    async def voice_context(self) -> str:
        try:
            r = await self.c.get("/api/voice/context")
            r.raise_for_status()
            return r.json().get("context", "")
        except Exception:
            log.exception("voice context")
            return ""

    async def voice_state(self, state: str, level: float = 0.0) -> None:
        """For the desk: the round screen and the LEDs follow what the voice is doing."""
        try:
            await self.c.post("/api/desk/voice", json={"state": state, "level": round(level, 2)})
        except Exception:  # noqa: BLE001 – the desk is optional
            pass

    async def focus(self) -> bool:
        try:
            r = await self.c.get("/api/desk/state")
            return bool(r.json().get("focus"))
        except Exception:  # noqa: BLE001
            return False

    async def idle_seconds(self, default: float) -> float:
        """How long a silence ends the conversation (Settings → Voce)."""
        try:
            return float((await self.c.get("/api/voice/models")).json()["idle_s"])
        except Exception:  # noqa: BLE001
            return default

    async def usage(self) -> dict:
        return await self.tool("system_usage")

    async def add_cost(self, what: str, micro_usd: int) -> None:
        if micro_usd > 0:
            await self.tool("system_usage_add", {"kind": f"cost_usd_micro:{what}", "amount": micro_usd})

    async def budget_left(self, what: str) -> float:
        """Dollars left today for 'voice' or 'tts' (negative = over)."""
        try:
            u = await self.usage()
            return float(u[f"{what}_limit_usd"]) - float(u[f"{what}_usd"])
        except Exception:
            log.exception("usage check failed")
            return 0.0


async def listen_events(on_event: Callable[[dict], Awaitable[Any]], client: str) -> None:
    """Follow the core's live events forever. An id returned by `on_event` is sent back as "delivered".

    When the core comes back with other code (it updated itself), this process ends too and systemd starts it on
    the new version."""
    s = get_settings()
    url = f"{s.core_url.replace('http', 'ws', 1)}/api/ws?client={client}"
    version: str | None = None
    while True:
        try:
            async with websockets.connect(url, additional_headers={"x-core-token": s.core_token}) as ws:
                async for raw in ws:
                    evt = json.loads(raw)
                    if evt.get("type") == "hello":
                        now = (evt.get("data") or {}).get("version")
                        if version and now and now != version and os.environ.get("INVOCATION_ID"):
                            log.info("core moved to %s, restarting", now)
                            os._exit(0)
                        version = version or now
                    delivered = await on_event(evt)
                    if delivered:
                        await ws.send(json.dumps({"ack": delivered}))
        except Exception as e:
            log.warning("core events: %s, retrying", e)
            await asyncio.sleep(5)
