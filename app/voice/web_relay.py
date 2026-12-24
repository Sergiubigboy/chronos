"""Voice in the browser (laptop or phone): the page captures the mic with the browser's own echo
cancellation, the core relays audio to Gemini Live and back, runs the tools itself, and tells the
page when Sergiu interrupts so playback stops at once. The API key never leaves the core.

Browser → core: binary = PCM16 mono 16 kHz; text = {"type": "text", "text": ...} (typed message).
Core → browser: binary = PCM16 mono 24 kHz; text = {"type": "ready"|"heard"|"said"|"tool"|"brain"|"interrupted"|"turn"|"end"|"error"|"cost", ...}
Each finished turn is written into the one conversation (channel "voice"), so the page, Telegram and Claude all know
what was said out loud. If he hangs up while Claude still works, the answer is sent as a message instead of being lost.
"end" = Sergiu said he's done ("gata"); the page also hangs up by itself after a few quiet seconds.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from app.agent.brain import brain, usage_add, usage_get
from app.core import prefs
from app.core import tools as toolreg
from app.core.config import get_settings
from app.core.notify import log_message, send
from app.core.tasks import spawn
from app.voice import costs, realtime

log = logging.getLogger("kairo.voice.web")


async def run_tool(name: str, args: dict) -> dict:
    if name == "ask_brain":
        # what he said and what the voice answers are recorded by the turn itself; this is only the work in between
        r = await brain.handle(str(args.get("question", "")), channel="voice", log_user=False, log_reply=False)
        if r.via == "offline":  # no Claude here (e.g. laptop without token): let the voice model answer itself
            return {"message": "Creierul principal nu e conectat acum. Răspunde tu direct, scurt, din ce știi; "
                               "nu inventa date despre banii sau programul lui Sergiu."}
        return {"message": r.text}
    try:
        r = await toolreg.call(name, args, toolreg.ToolContext(channel="voice"))
    except Exception as e:
        return {"ok": False, "message": f"N-a mers: {e}"}
    return {"ok": r.get("ok", True), "message": r.get("message", "")}


class Transcript:
    """What was heard and said in the current turn, written down when the turn ends."""

    def __init__(self) -> None:
        self.parts: dict[str, str] = {"user": "", "assistant": ""}

    def add(self, role: str, text: str) -> None:
        self.parts[role] += text

    def flush(self) -> None:
        for role, text in self.parts.items():
            if text.strip():
                log_message(role, "voice", text.strip())
        self.parts = {"user": "", "assistant": ""}


def budget_left_usd() -> float:
    return float(prefs.get("voice_daily_cost_limit_usd")) - usage_get("cost_usd_micro:voice") / 1e6


async def relay(browser: WebSocket, model: str | None = None) -> None:
    s = get_settings()
    model = model if model in realtime.LIVE_MODELS else s.gemini_live_model
    if not s.gemini_api_key:
        await browser.send_json({"type": "error", "message": "Lipsește GEMINI_API_KEY în .env."})
        return
    if budget_left_usd() <= 0:
        await browser.send_json({"type": "error", "message": "Am atins limita de cost pe azi pentru voce (Setări → Costuri)."})
        return
    tools = toolreg.catalog(fast_only=True)
    rt = realtime.GeminiLive()
    t0 = time.monotonic()
    charged = 0
    heard = Transcript()
    open_ = True
    try:
        async with websockets.connect(f"{realtime.GEMINI_WS}?key={s.gemini_api_key}", max_size=None) as gem:
            await gem.send(json.dumps(realtime.setup_message(tools, model, transcripts=True, context=realtime.voice_context())))
            while "setupComplete" not in json.loads(await gem.recv()):
                pass
            await browser.send_json({"type": "ready", "model": model, "tools": len(tools) + 1})

            async def ask_in_background(fc: dict) -> None:
                out = await run_tool("ask_brain", fc.get("args") or {})
                if not open_:  # he hung up meanwhile
                    send(out.get("message", ""), channel="voice", kind="answer")
                    return
                await browser.send_json({"type": "brain", "text": out.get("message", "")})
                await gem.send(json.dumps(realtime.brain_response(fc.get("id"), "ask_brain", out.get("message", ""))))

            async def upstream():
                while True:
                    msg = await browser.receive()
                    if msg.get("type") == "websocket.disconnect":
                        return
                    if msg.get("bytes"):
                        await gem.send(json.dumps({"realtimeInput": {"audio": {
                            "data": base64.b64encode(msg["bytes"]).decode(), "mimeType": "audio/pcm;rate=16000"}}}))
                    elif msg.get("text"):
                        data = json.loads(msg["text"])
                        if data.get("type") == "text" and data.get("text"):
                            heard.add("user", data["text"])
                            await gem.send(json.dumps({"realtimeInput": {"text": data["text"]}}))

            async def downstream():
                nonlocal charged
                async for raw in gem:
                    m = json.loads(raw)
                    if u := m.get("usageMetadata"):
                        rt.in_tokens = max(rt.in_tokens, int(u.get("promptTokenCount") or 0))
                        rt.out_tokens = max(rt.out_tokens, int(u.get("responseTokenCount") or 0))
                        now = rt.cost_micro()
                        if now > charged:
                            usage_add("cost_usd_micro:voice", now - charged)
                            charged = now
                            await browser.send_json({"type": "cost", "usd": round(charged / 1e6, 4)})
                        if budget_left_usd() <= 0:
                            await browser.send_json({"type": "error", "message": "Limita de cost pe azi s-a atins, opresc."})
                            return
                    sc = m.get("serverContent") or {}
                    if t := (sc.get("inputTranscription") or {}).get("text"):
                        heard.add("user", t)
                        await browser.send_json({"type": "heard", "text": t})
                    if t := (sc.get("outputTranscription") or {}).get("text"):
                        heard.add("assistant", t)
                        await browser.send_json({"type": "said", "text": t})
                    for p in (sc.get("modelTurn") or {}).get("parts", []):
                        if d := (p.get("inlineData") or {}).get("data"):
                            await browser.send_bytes(base64.b64decode(d))
                    if sc.get("interrupted"):
                        heard.flush()
                        await browser.send_json({"type": "interrupted"})
                    if sc.get("turnComplete"):
                        heard.flush()
                        await browser.send_json({"type": "turn"})
                    if tc := m.get("toolCall"):
                        res = []
                        for fc in tc.get("functionCalls", []):
                            await browser.send_json({"type": "tool", "name": fc["name"], "args": fc.get("args") or {}})
                            if fc["name"] == "end_conversation":  # the page hangs up once the goodbye is played
                                await browser.send_json({"type": "end"})
                                res.append({"id": fc.get("id"), "name": fc["name"], "response": {"result": {"ok": True}}})
                                continue
                            if fc["name"] == "ask_brain":  # Claude works in the background, the voice keeps talking
                                spawn(ask_in_background(fc))
                                continue
                            out = await run_tool(fc["name"], fc.get("args") or {})
                            res.append({"id": fc.get("id"), "name": fc["name"], "response": {"result": out}})
                        if res:
                            await gem.send(json.dumps({"toolResponse": {"functionResponses": res}}))
                    if m.get("goAway"):
                        await browser.send_json({"type": "error", "message": "Sesiunea s-a terminat (limita Google). Pornește din nou."})

            tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            open_ = False
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), (WebSocketDisconnect, websockets.ConnectionClosed)):
                    raise t.exception()  # type: ignore[misc]
    except websockets.ConnectionClosed as e:
        log.info("gemini closed: %s", e)
        try:
            await browser.send_json({"type": "error", "message": f"Gemini a închis legătura: {e.reason or e.code}"})
        except Exception:
            pass
    finally:
        open_ = False
        heard.flush()
        rt.seconds = time.monotonic() - t0
        usage_add("voice_seconds", int(rt.seconds))
        if not (rt.in_tokens or rt.out_tokens):
            usage_add("cost_usd_micro:voice", costs.minutes_micro(rt.seconds))
