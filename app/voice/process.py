"""The voice process: wake word → conversation → back to listening.
Also speaks the core's 'speak' events (commitment nudges, routine lines) out loud.

Run on the Pi:  python -m app.voice           (needs pip install -e .[voice])
Simulator:      python -m app.voice --sim     (type what you'd say; uses the fallback pipeline)"""
from __future__ import annotations

import argparse
import asyncio
import logging

from app.core.config import get_settings
from app.integrations.stt import transcribe
from app.voice import costs, tts
from app.voice.audio import SimIO
from app.voice.core_client import Core, listen_events
from app.voice.realtime import make_realtime

log = logging.getLogger("kairo.voice")
OVER_BUDGET = "Am atins limita de azi pentru voce. Scrie-mi pe Telegram."


class VoiceLoop:
    def __init__(self, io, core: Core, realtime_factory=make_realtime) -> None:
        self.io = io
        self.core = core
        self.realtime_factory = realtime_factory
        self.busy = asyncio.Lock()

    async def say(self, text: str) -> None:
        """TTS within the daily budget; over budget the text is only logged/printed."""
        text = text.strip()
        if not text:
            return
        prov = tts.provider()
        pcm = None
        if prov != "sim":
            if await self.core.budget_left("tts") <= 0:
                log.info("TTS budget spent: %s", text)
            else:
                try:
                    pcm = await tts.synthesize(text)
                    await self.core.add_cost("tts", costs.tts_micro(prov, len(text)))
                    await self.core.tool("system_usage_add", {"kind": "tts_chars", "amount": len(text)})
                except Exception:
                    log.exception("tts failed")
        await self.io.say(text, pcm)

    async def run_tool(self, name: str, args: dict) -> dict:
        try:
            if name == "ask_brain":
                return {"message": await self.core.chat(str(args.get("question", "")))}
            r = await self.core.tool(name, args)
            return {"message": r.get("message", ""), "ok": r.get("ok", True)}
        except Exception as e:
            log.exception("tool %s failed", name)
            return {"ok": False, "message": f"N-a mers: {e}"}

    async def turn_fallback(self) -> None:
        """wake → record → STT → brain → TTS."""
        u = await self.io.record_utterance()
        text = u.text
        if text is None and u.wav:
            text = await transcribe(u.wav, "audio/wav")
        if not text:
            return
        reply = await self.core.chat(text)
        await self.say(reply.replace("Scrie „", "Zi „"))

    async def session(self) -> None:
        async with self.busy:
            await self.io.chime()
            rt = self.realtime_factory() if self.io.realtime_capable else None
            if rt is not None:
                left = await self.core.budget_left("voice")
                if left > 0:
                    try:
                        tools = await self.core.fast_tools()
                        await rt.converse(self.io, tools, self.run_tool, left, await self.core.voice_context())
                    finally:
                        await self.core.add_cost("voice", rt.cost_micro())
                        await self.core.tool("system_usage_add", {"kind": "voice_seconds", "amount": int(rt.seconds)})
                    return
                log.info("voice budget spent → fallback pipeline")
            await self.turn_fallback()

    async def on_event(self, evt: dict) -> None:
        if evt.get("type") == "speak":
            async with self.busy:
                await self.say((evt.get("data") or {}).get("text", ""))

    async def listen(self) -> None:
        while await self.io.wait_wake():
            try:
                await self.session()
            except Exception:
                log.exception("voice session failed")
                await self.io.say("Ceva n-a mers, mai zi o dată.")


async def amain(sim: bool) -> None:
    s = get_settings()
    io = SimIO() if sim else __import__("app.voice.audio", fromlist=["SoundIO"]).SoundIO(s.wake_word_model)
    loop = VoiceLoop(io, Core())
    events = asyncio.create_task(listen_events(loop.on_event))
    try:
        await loop.listen()
    finally:
        events.cancel()


def main() -> None:
    ap = argparse.ArgumentParser(description="Kairo voice")
    ap.add_argument("--sim", action="store_true", help="tastatură în loc de microfon")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = get_settings()
    if not a.sim and not s.voice_enabled:
        raise SystemExit("VOICE_ENABLED=false – pornește cu --sim sau activează vocea în .env")
    asyncio.run(amain(a.sim))
