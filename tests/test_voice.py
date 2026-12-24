import asyncio
import base64
import io as _io
import json
import time

import httpx
import pytest

from app.core.config import get_settings
from app.voice import costs, realtime
from app.voice.audio import SimIO
from app.voice.core_client import Core
from app.voice.process import VoiceLoop


@pytest.fixture
def core(fresh_env):
    from app.main import app
    from app.core import tools as toolreg
    app.state.no_scheduler = True
    toolreg.load_all()
    s = get_settings()
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://core", headers={"x-core-token": s.core_token})
    return Core(c)


def sim(lines):
    q = asyncio.Queue()
    for line in [*lines, None]:
        q.put_nowait(line)
    return SimIO(q, out=_io.StringIO())


async def test_fallback_pipeline_uses_the_one_brain(core):
    io = sim(["am dat 45 de lei pe filament", "anulează"])
    loop = VoiceLoop(io, core, realtime_factory=lambda: pytest.fail("sim is not realtime-capable"))
    await loop.listen()
    assert "45" in io.said[0] and "filament" in io.said[0]
    assert "anul" in io.said[1].lower()
    # the conversation is logged once, on the voice channel
    hist = (await core.c.get("/api/chat/history")).json()
    assert any(m["channel"] == "voice" for m in hist["messages"])


async def test_speak_events_are_said(core):
    io = sim([])
    loop = VoiceLoop(io, core)
    await loop.on_event({"type": "speak", "data": {"text": "Hai la sală, e 18:00."}})
    await loop.on_event({"type": "other", "data": {}})
    await asyncio.sleep(0.01)  # spoken in the background, so the stop button stays responsive
    assert io.said == ["Hai la sală, e 18:00."]


async def test_tts_budget_blocks_paid_speech(core, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "tts_provider", "azure")
    monkeypatch.setattr(s, "tts_api_key", "x")
    called = []

    async def fake_synth(text):
        called.append(text)
        return b"\0\0" * 100

    monkeypatch.setattr("app.voice.tts.synthesize", fake_synth)
    io = sim([])
    loop = VoiceLoop(io, core)
    await loop.say("Salut")
    assert called == ["Salut"]
    u = await core.usage()
    assert u["today"]["cost_usd_micro:tts"] == costs.tts_micro("azure", 5)
    await core.tool("system_set_limit", {"what": "tts", "usd": 0})
    await loop.say("Al doilea")
    assert called == ["Salut"] and io.said[-1] == "Al doilea"  # still printed, not synthesized


async def test_fast_tools_and_declarations(core):
    tools = await core.fast_tools()
    names = {t["name"] for t in tools}
    assert "home_lights" in names and "finance_add_transaction" in names
    assert "dev_request" not in names and "journal_search" not in names
    decls = realtime.function_declarations(tools)
    assert [d["name"] for d in decls[-2:]] == ["ask_brain", "end_conversation"]
    setup = realtime.GeminiLive().setup_message(tools)["setup"]
    assert setup["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert "Sergiu" in setup["systemInstruction"]["parts"][0]["text"]


class FakeWS:
    """Scripted Gemini Live server."""
    def __init__(self, script):
        self.sent, self.script, self.closed = [], list(script), False

    async def send(self, m):
        self.sent.append(json.loads(m))

    async def recv(self):
        return json.dumps(self.script.pop(0))

    async def close(self):
        self.closed = True

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.script:
            await asyncio.sleep(0.05)
            if self.closed:
                raise StopAsyncIteration
            return await self.__anext__()
        return json.dumps(self.script.pop(0))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass


class FakeRealIO:
    realtime_capable = True

    def __init__(self):
        self.played = b""

    def start_stream_out(self, rate):
        pass

    def stop_stream_out(self):
        pass

    async def play_chunk(self, pcm):
        self.played += pcm

    async def frames(self):
        for _ in range(3):
            yield b"\0\0" * 1280
        await asyncio.sleep(10)

    async def chime(self):
        pass


async def test_gemini_live_session_runs_tools_and_tracks_cost(core, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "gemini_api_key", "k")
    ws = FakeWS([
        {"setupComplete": {}},
        {"toolCall": {"functionCalls": [{"id": "1", "name": "home_lights", "args": {"on": True, "brightness": 50}}]}},
        {"serverContent": {"modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm", "data": base64.b64encode(b"ab").decode()}}]}}},
        {"serverContent": {"turnComplete": True}, "usageMetadata": {"promptTokenCount": 1000, "responseTokenCount": 500}},
    ])
    monkeypatch.setattr(realtime.websockets, "connect", lambda *a, **k: ws)
    rt = realtime.GeminiLive(idle_s=0.3)
    io = FakeRealIO()
    loop = VoiceLoop(io, core, realtime_factory=lambda: rt)
    await loop.session()
    assert ws.closed and io.played == b"ab"
    assert ws.sent[0]["setup"]["model"].startswith("models/")
    assert any("realtimeInput" in m for m in ws.sent)
    resp = next(m for m in ws.sent if "toolResponse" in m)["toolResponse"]["functionResponses"][0]
    assert resp["id"] == "1" and "Lumin" in resp["response"]["result"]["message"]
    u = await core.usage()
    assert u["today"]["cost_usd_micro:voice"] == costs.realtime_micro(1000, 500)


def test_browser_voice_relay(fresh_env, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.voice import web_relay
    app.state.no_scheduler = True
    monkeypatch.setattr(get_settings(), "gemini_api_key", "k")
    ws = FakeWS([
        {"setupComplete": {}},
        {"serverContent": {"inputTranscription": {"text": "aprinde lumina"}}},
        {"toolCall": {"functionCalls": [{"id": "1", "name": "home_lights", "args": {"on": True}}]}},
        {"serverContent": {"modelTurn": {"parts": [{"inlineData": {"data": base64.b64encode(b"\x01\x02").decode()}}]},
                           "outputTranscription": {"text": "Gata"}}},
        {"serverContent": {"interrupted": True}, "usageMetadata": {"promptTokenCount": 100, "responseTokenCount": 50}},
    ])
    monkeypatch.setattr(web_relay.websockets, "connect", lambda *a, **k: ws)
    with TestClient(app) as c:
        assert c.get("/voce").status_code == 200
        assert c.get("/api/voice/models").status_code == 401
        c.post("/api/auth/login", json={"pin": "0000"})
        assert c.get("/api/voice/models").json()["ready"]
        with c.websocket_connect("/api/voice/live?model=gemini-4-live") as b:
            got = [b.receive_json()]
            assert got[0] == {"type": "ready", "model": "gemini-4-live", "tools": got[0]["tools"]}
            b.send_bytes(b"\0\0" * 800)
            seen, audio = [], b""
            while "interrupted" not in seen:
                m = b.receive()
                if m.get("bytes"):
                    audio += m["bytes"]
                else:
                    seen.append(json.loads(m["text"])["type"])
            assert audio == b"\x01\x02" and {"heard", "tool", "said", "cost"} <= set(seen)
        assert any("realtimeInput" in m for m in ws.sent)
        assert ws.sent[0]["setup"]["inputAudioTranscription"] == {}


def test_ask_brain_runs_in_background(fresh_env, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.voice import web_relay
    app.state.no_scheduler = True
    monkeypatch.setattr(get_settings(), "gemini_api_key", "k")
    ws = FakeWS([{"setupComplete": {}},
                 {"toolCall": {"functionCalls": [{"id": "b1", "name": "ask_brain", "args": {"question": "cât am cheltuit?"}}]}}])
    monkeypatch.setattr(web_relay.websockets, "connect", lambda *a, **k: ws)
    with TestClient(app) as c:
        c.post("/api/auth/login", json={"pin": "0000"})
        with c.websocket_connect("/api/voice/live") as b:
            assert b.receive_json()["type"] == "ready"
            assert b.receive_json()["type"] == "tool"
            assert b.receive_json()["type"] == "brain"
    resp = next(m for m in ws.sent if "toolResponse" in m)["toolResponse"]["functionResponses"][0]
    assert resp["id"] == "b1" and resp["response"]["scheduling"] == "WHEN_IDLE"
    decl = next(d for d in ws.sent[0]["setup"]["tools"][0]["functionDeclarations"] if d["name"] == "ask_brain")
    assert decl["behavior"] == "NON_BLOCKING"
    assert "context:" in ws.sent[0]["setup"]["systemInstruction"]["parts"][0]["text"]


def test_saying_gata_hangs_up(fresh_env, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.voice import web_relay
    app.state.no_scheduler = True
    monkeypatch.setattr(get_settings(), "gemini_api_key", "k")
    ws = FakeWS([{"setupComplete": {}},
                 {"serverContent": {"inputTranscription": {"text": "gata, mersi"}}},
                 {"toolCall": {"functionCalls": [{"id": "e1", "name": "end_conversation", "args": {}}]}}])
    monkeypatch.setattr(web_relay.websockets, "connect", lambda *a, **k: ws)
    with TestClient(app) as c:
        c.post("/api/auth/login", json={"pin": "0000"})
        assert c.get("/api/voice/models").json()["idle_s"] == 8
        with c.websocket_connect("/api/voice/live") as b:
            seen = [b.receive_json()["type"] for _ in range(4)]
    assert seen == ["ready", "heard", "tool", "end"]


def test_spoken_turns_join_the_conversation(fresh_env, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.voice import web_relay
    app.state.no_scheduler = True
    monkeypatch.setattr(get_settings(), "gemini_api_key", "k")
    ws = FakeWS([{"setupComplete": {}},
                 {"serverContent": {"inputTranscription": {"text": "ce am "}}},
                 {"serverContent": {"inputTranscription": {"text": "azi?"}}},
                 {"serverContent": {"outputTranscription": {"text": "Doar sala."}, "turnComplete": True}}])
    monkeypatch.setattr(web_relay.websockets, "connect", lambda *a, **k: ws)
    with TestClient(app) as c:
        c.post("/api/auth/login", json={"pin": "0000"})
        with c.websocket_connect("/api/voice/live") as b:
            while b.receive_json()["type"] != "turn":
                pass
        said = [(m["role"], m["channel"], m["text"]) for m in c.get("/api/chat/history").json()["messages"]]
    assert said == [("user", "voice", "ce am azi?"), ("assistant", "voice", "Doar sala.")]


def test_hanging_up_does_not_lose_the_answer(fresh_env, monkeypatch):
    import asyncio

    from fastapi.testclient import TestClient

    from app.main import app
    from app.voice import web_relay
    app.state.no_scheduler = True
    monkeypatch.setattr(get_settings(), "gemini_api_key", "k")

    async def slow(name, args):
        await asyncio.sleep(0.3)
        return {"message": "Ai cheltuit 45 lei."}
    monkeypatch.setattr(web_relay, "run_tool", slow)
    ws = FakeWS([{"setupComplete": {}},
                 {"toolCall": {"functionCalls": [{"id": "b1", "name": "ask_brain", "args": {"question": "cât?"}}]}}])
    monkeypatch.setattr(web_relay.websockets, "connect", lambda *a, **k: ws)
    with TestClient(app) as c:
        c.post("/api/auth/login", json={"pin": "0000"})
        with c.websocket_connect("/api/voice/live") as b:
            while b.receive_json()["type"] != "tool":
                pass
        time.sleep(0.5)
        assert [m["text"] for m in c.get("/api/chat/history").json()["messages"]] == ["Ai cheltuit 45 lei."]
