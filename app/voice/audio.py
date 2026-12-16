"""Audio in/out. `SimIO` works in a terminal (type what you'd say); `SoundIO` uses the Pi's
mic and speaker through sounddevice + openWakeWord. The mic is muted while Kairo talks,
so it never hears itself."""
from __future__ import annotations

import asyncio
import io
import logging
import sys
import time
import wave
from dataclasses import dataclass

log = logging.getLogger("kairo.voice")
MIC_RATE = 16000
FRAME = 1280  # 80 ms at 16 kHz – the size openWakeWord wants


@dataclass
class Utterance:
    text: str | None = None   # simulator: already text
    wav: bytes | None = None  # real mic: audio for STT


def pcm_to_wav(pcm: bytes, rate: int = MIC_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class SimIO:
    """Each line typed is: wake word + what you said. Kairo's answers are printed."""
    realtime_capable = False

    def __init__(self, lines: asyncio.Queue | None = None, out=None) -> None:
        self.lines = lines
        self.out = out or sys.stdout
        self._pending: str | None = None
        self.said: list[str] = []

    async def _readline(self) -> str | None:
        if self.lines is not None:
            return await self.lines.get()
        line = await asyncio.to_thread(sys.stdin.readline)
        return line.rstrip("\n") if line else None

    async def wait_wake(self) -> bool:
        line = await self._readline()
        if line is None:
            return False
        self._pending = line.strip()
        return bool(self._pending)

    async def record_utterance(self, max_s: float = 10) -> Utterance:
        text, self._pending = self._pending, None
        return Utterance(text=text)

    async def say(self, text: str, pcm: bytes | None = None, rate: int = 24000) -> None:
        self.said.append(text)
        print(f"🔊 {text}", file=self.out, flush=True)

    async def chime(self) -> None:
        pass


class SoundIO:
    realtime_capable = True

    def __init__(self, wake_model: str = "") -> None:
        import numpy as np
        import sounddevice as sd
        from openwakeword.model import Model

        self.np, self.sd = np, sd
        self.wake = Model(wakeword_models=[wake_model] if wake_model else ["hey_jarvis"], inference_framework="onnx")
        self.q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=200)
        self.muted_until = 0.0
        self.loop = asyncio.get_event_loop()
        self.stream = sd.RawInputStream(samplerate=MIC_RATE, channels=1, dtype="int16", blocksize=FRAME, callback=self._cb)
        self.stream.start()

    def _cb(self, data, frames, t, status) -> None:  # audio thread
        if time.monotonic() < self.muted_until:
            return
        self.loop.call_soon_threadsafe(self._put, bytes(data))

    def _put(self, b: bytes) -> None:
        if self.q.full():
            self.q.get_nowait()
        self.q.put_nowait(b)

    def drain(self) -> None:
        while not self.q.empty():
            self.q.get_nowait()

    async def frames(self):
        while True:
            yield await self.q.get()

    async def wait_wake(self) -> bool:
        self.wake.reset()
        async for f in self.frames():
            scores = self.wake.predict(self.np.frombuffer(f, dtype=self.np.int16))
            if max(scores.values()) > 0.5:
                self.drain()
                return True
        return False

    async def record_utterance(self, max_s: float = 10, silence_s: float = 0.9) -> Utterance:
        """Energy-based end-of-speech: stop after `silence_s` of quiet once speech started."""
        chunks, started, quiet, t0 = [], False, 0.0, time.monotonic()
        async for f in self.frames():
            chunks.append(f)
            level = float(self.np.abs(self.np.frombuffer(f, dtype=self.np.int16)).mean())
            if level > 500:
                started, quiet = True, 0.0
            elif started:
                quiet += FRAME / MIC_RATE
            if (started and quiet >= silence_s) or time.monotonic() - t0 > max_s:
                break
            if not started and time.monotonic() - t0 > 5:
                return Utterance()
        return Utterance(wav=pcm_to_wav(b"".join(chunks)))

    async def play(self, pcm: bytes, rate: int = 24000) -> None:
        secs = len(pcm) / 2 / rate
        self.muted_until = time.monotonic() + secs + 0.3
        await asyncio.to_thread(self.sd.play, self.np.frombuffer(pcm, dtype=self.np.int16), rate, blocking=True)
        self.muted_until = time.monotonic() + 0.3
        self.drain()

    async def say(self, text: str, pcm: bytes | None = None, rate: int = 24000) -> None:
        if pcm:
            await self.play(pcm, rate)
        else:
            log.info("(no TTS) %s", text)

    async def chime(self) -> None:
        t = self.np.arange(int(0.12 * 24000)) / 24000
        tone = (0.25 * self.np.sin(2 * self.np.pi * 880 * t) * 32767).astype(self.np.int16)
        await self.play(tone.tobytes(), 24000)

    # streaming playback for the realtime model
    def start_stream_out(self, rate: int = 24000) -> None:
        self.rate_out = rate
        self.out = self.sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16")
        self.out.start()

    async def play_chunk(self, pcm: bytes) -> None:
        secs = len(pcm) / 2 / self.rate_out
        self.muted_until = max(self.muted_until, time.monotonic()) + secs
        await asyncio.to_thread(self.out.write, pcm)

    def stop_stream_out(self) -> None:
        if getattr(self, "out", None):
            self.out.stop()
            self.out.close()
            self.out = None
        self.muted_until = time.monotonic() + 0.3
