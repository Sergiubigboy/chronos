"""The voice process: wake word → conversation → back to listening.
Also speaks the core's 'speak' events (commitment nudges, routine lines) out loud.

Run on the Pi:  python -m app.voice           (needs pip install -e .[voice])
Simulator:      python -m app.voice --sim     (type what you'd say; uses the fallback pipeline)"""
from __future__ import annotations

import argparse
import array
import asyncio
import logging
import time

from app.core.config import get_settings
from app.core.tasks import spawn
from app.integrations.stt import transcribe
from app.voice import costs, tts
from app.voice.audio import SimIO
from app.voice.core_client import Core, listen_events
from app.voice.realtime import make_realtime

log = logging.getLogger("kairo.voice")
OVER_BUDGET = "Am atins limita de azi pentru voce. Scrie-mi pe Telegram."
LEVEL_HZ = 8


def pcm_level(pcm: bytes) -> float:
    """0..1 loudness of 16-bit PCM, cheap (every 8th sample)."""
    if len(pcm) < 4:
        return 0.0
    a = array.array("h", pcm[: len(pcm) - len(pcm) % 2])
    s = a[::8]
    return min(1.0, sum(abs(x) for x in s) / len(s) / 4000)


class ReportingIO:
    """Wraps the audio io so the desk sees what the voice is doing (listening / speaking + loudness)."""

    def __init__(self, io, loop: "VoiceLoop") -> None:
        self._io, self._loop = io, loop

    def __getattr__(self, name):
        return getattr(self._io, name)

    async def frames(self):
        async for f in self._io.frames():
            self._loop.level("listening", pcm_level(f))
            yield f

    async def play_chunk(self, pcm: bytes) -> None:
        self._loop.level("speaking", pcm_level(pcm))
        await self._io.play_chunk(pcm)

    async def say(self, text: str, pcm: bytes | None = None, rate: int = 24000) -> None:
        self._loop.state("speaking", 0.6)
        try:
            await self._io.say(text, pcm, rate)
        finally:
            self._loop.state(self._loop.base)


class VoiceLoop:
    def __init__(self, io, core: Core, realtime_factory=make_realtime) -> None:
        self.io = io
        self.core = core
        self.realtime_factory = realtime_factory
        self.busy = asyncio.Lock()
        self.base = "idle"            # what the desk shows when nothing else happens
        self.focus = False            # focus mode on the desk: the wake word is ignored, the button still works
        self.wake_evt = asyncio.Event()
        self.current: asyncio.Task | None = None
        self._stopped = False
        self._shown: tuple[str, float] = ("", 0.0)
        self._sent_at = 0.0
        self._spoke_at = 0.0

    # ── what the desk shows ──
    def state(self, state: str, level: float = 0.0) -> None:
        self._shown = (state, level)
        self._sent_at = time.monotonic()
        spawn(self.core.voice_state(state, level))

    def level(self, state: str, level: float) -> None:
        """Loudness updates, at most LEVEL_HZ a second; mic levels don't interrupt Kairo talking."""
        if self.base == "idle":
            return
        now = time.monotonic()
        if state == "speaking":
            self._spoke_at = now
        elif now - self._spoke_at < 0.6 or self._shown[0] == "thinking":
            return
        if self._shown[0] != state or now - self._sent_at >= 1 / LEVEL_HZ:
            self.state(state, level)

    async def _back_to_listening(self) -> None:
        """After Kairo stops talking, the ring goes back to listening."""
        while True:
            await asyncio.sleep(0.3)
            if self._shown[0] == "speaking" and time.monotonic() - self._spoke_at > 0.6:
                self.state(self.base)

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
                self.state("thinking")
                try:
                    return {"message": await self.core.chat(str(args.get("question", "")))}
                finally:
                    self.state(self.base)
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
        self.state("thinking")
        reply = await self.core.chat(text)
        await self.say(reply.replace("Scrie „", "Zi „"))

    async def session(self) -> None:
        async with self.busy:
            self.base = "listening"
            self.state("listening")
            watcher = asyncio.create_task(self._back_to_listening())
            try:
                await self._session()
            finally:
                watcher.cancel()
                self.base = "idle"
                self.state("muted" if self.focus else "idle")

    async def _session(self) -> None:
        io = self.io
        await io.chime()
        rt = self.realtime_factory() if io.realtime_capable else None
        if rt is not None:
            rt.idle_s = await self.core.idle_seconds(rt.idle_s)
            left = await self.core.budget_left("voice")
            if left > 0:
                try:
                    tools = await self.core.fast_tools()
                    await rt.converse(io, tools, self.run_tool, left, await self.core.voice_context())
                finally:
                    await self.core.add_cost("voice", rt.cost_micro())
                    await self.core.tool("system_usage_add", {"kind": "voice_seconds", "amount": int(rt.seconds)})
                return
            log.info("voice budget spent → fallback pipeline")
        await self.turn_fallback()

    async def _speak(self, text: str) -> None:
        async with self.busy:
            await self.say(text)

    async def on_event(self, evt: dict) -> None:
        typ, data = evt.get("type"), evt.get("data") or {}
        if typ == "speak":     # waits its turn in the background, so the stop button still works meanwhile
            spawn(self._speak(data.get("text", "")))
        elif typ == "voice_cmd":            # the desk's Vorbește button
            if data.get("cmd") == "start":
                self.wake_evt.set()
            elif data.get("cmd") == "stop" and self.current and not self.current.done():
                self._stopped = True
                self.current.cancel()
        elif typ == "focus":
            self.focus = bool(data.get("on"))

    async def _wait_wake(self) -> bool | None:
        """True = wake word, None = the desk button, False = no more audio."""
        wake = asyncio.ensure_future(self.io.wait_wake())
        button = asyncio.ensure_future(self.wake_evt.wait())
        done, _ = await asyncio.wait({wake, button}, return_when=asyncio.FIRST_COMPLETED)
        for t in (wake, button):
            if t not in done:
                t.cancel()
        self.wake_evt.clear()
        if wake in done:
            return bool(wake.result())
        return None

    async def listen(self) -> None:
        while True:
            w = await self._wait_wake()
            if w is False:
                return
            if w and self.focus:
                continue        # focus: only the button starts a conversation
            self.current = asyncio.ensure_future(self.session())
            self._stopped = False
            try:
                await self.current
            except asyncio.CancelledError:
                if not self._stopped:
                    raise
                log.info("conversation stopped from the desk")
            except Exception:
                log.exception("voice session failed")
                await self.io.say("Ceva n-a mers, mai zi o dată.")


async def amain(sim: bool) -> None:
    s = get_settings()
    io = SimIO() if sim else __import__("app.voice.audio", fromlist=["SoundIO"]).SoundIO(s.wake_word_model)
    loop = VoiceLoop(io, Core())
    loop.io = ReportingIO(io, loop)
    loop.focus = await loop.core.focus()
    events = asyncio.create_task(listen_events(loop.on_event, "voice"))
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
