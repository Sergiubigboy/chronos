"""Realtime voice facade. The provider is swappable (setting VOICE_REALTIME); today: Gemini Live.

The realtime model only gets the *fast* tools (lights, music, money notes, commitments…) plus
`ask_brain`, which hands anything harder to the single Claude brain in the core and reads the
answer back. Session ends after a few seconds of silence."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import websockets

from app.core.config import get_settings
from app.voice import costs

log = logging.getLogger("kairo.voice")
PROMPT = Path(__file__).resolve().parent.parent / "agent" / "prompts" / "voice.md"
GEMINI_WS = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"

ASK_BRAIN = {
    "name": "ask_brain",
    "description": "Întreabă creierul principal (Claude) pentru orice e mai complicat: planificare, analiză de bani, "
                   "jurnal, rutine noi, sfaturi, orice nu poți face cu celelalte unelte. Primești textul de citit.",
    "schema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
}

ToolRunner = Callable[[str, dict], Awaitable[dict]]


def function_declarations(tools: list[dict]) -> list[dict]:
    out = []
    for t in [*tools, ASK_BRAIN]:
        schema = t.get("schema") or {"type": "object", "properties": {}}
        decl = {"name": t["name"], "description": t["description"][:1000]}
        if schema.get("properties"):
            decl["parameters"] = schema
        out.append(decl)
    return out


def system_prompt() -> str:
    s = get_settings()
    return PROMPT.read_text(encoding="utf-8").replace("{name}", s.assistant_name)


LIVE_MODELS = ["gemini-2.5-flash-native-audio-latest", "gemini-3.8-live", "gemini-4-live"]


def setup_message(tools: list[dict], model: str | None = None, transcripts: bool = False) -> dict:
    s = get_settings()
    setup = {
        "model": f"models/{model or s.gemini_live_model}",
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"languageCode": "ro-RO"}},
        "systemInstruction": {"parts": [{"text": system_prompt()}]},
        "tools": [{"functionDeclarations": function_declarations(tools)}],
    }
    if transcripts:  # text of what was heard and said, shown on the voice page
        setup["inputAudioTranscription"] = {}
        setup["outputAudioTranscription"] = {}
    return {"setup": setup}


class GeminiLive:
    def __init__(self, idle_s: float = 8.0) -> None:
        self.idle_s = idle_s
        self.in_tokens = self.out_tokens = 0
        self.seconds = 0.0

    def setup_message(self, tools: list[dict], model: str | None = None, transcripts: bool = False) -> dict:
        return setup_message(tools, model, transcripts)

    def cost_micro(self) -> int:
        if self.in_tokens or self.out_tokens:
            return costs.realtime_micro(self.in_tokens, self.out_tokens)
        return costs.minutes_micro(self.seconds)

    async def converse(self, io, tools: list[dict], run_tool: ToolRunner, budget_usd: float) -> None:
        s = get_settings()
        t0 = time.monotonic()
        last = time.monotonic()
        speaking = False
        io.start_stream_out(24000)
        try:
            async with websockets.connect(f"{GEMINI_WS}?key={s.gemini_api_key}", max_size=None) as ws:
                await ws.send(json.dumps(self.setup_message(tools)))
                while "setupComplete" not in json.loads(await ws.recv()):
                    pass

                async def mic():
                    async for f in io.frames():
                        await ws.send(json.dumps({"realtimeInput": {"audio": {
                            "data": base64.b64encode(f).decode(), "mimeType": "audio/pcm;rate=16000"}}}))

                async def watchdog():
                    while True:
                        await asyncio.sleep(0.5)
                        over = self.cost_micro() / 1e6 >= budget_usd
                        if (not speaking and time.monotonic() - last > self.idle_s) or over:
                            await ws.close()
                            return

                tasks = [asyncio.create_task(mic()), asyncio.create_task(watchdog())]
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        if u := msg.get("usageMetadata"):
                            self.in_tokens = max(self.in_tokens, int(u.get("promptTokenCount") or 0))
                            self.out_tokens = max(self.out_tokens, int(u.get("responseTokenCount") or 0))
                        if sc := msg.get("serverContent"):
                            for p in (sc.get("modelTurn") or {}).get("parts", []):
                                if d := (p.get("inlineData") or {}).get("data"):
                                    speaking = True
                                    await io.play_chunk(base64.b64decode(d))
                            if sc.get("turnComplete") or sc.get("interrupted"):
                                speaking, last = False, time.monotonic()
                        if tc := msg.get("toolCall"):
                            res = []
                            for fc in tc.get("functionCalls", []):
                                out = await run_tool(fc["name"], fc.get("args") or {})
                                res.append({"id": fc.get("id"), "name": fc["name"], "response": {"result": out}})
                            await ws.send(json.dumps({"toolResponse": {"functionResponses": res}}))
                            last = time.monotonic()
                finally:
                    for t in tasks:
                        t.cancel()
        finally:
            io.stop_stream_out()
            self.seconds = time.monotonic() - t0


def make_realtime():
    s = get_settings()
    if s.voice_realtime == "gemini" and s.gemini_api_key:
        return GeminiLive()
    return None  # OpenAI Realtime not wired yet → fallback pipeline
