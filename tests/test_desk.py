import asyncio
import io as _io

import httpx
import pytest

from app.core import clock
from app.core.config import get_settings
from app.core.events import bus
from app.core.tools import call


@pytest.fixture
def client(fresh_env):
    from app.core import tools as toolreg
    from app.main import app
    app.state.no_scheduler = True
    toolreg.load_all()
    s = get_settings()
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://core", headers={"x-core-token": s.core_token})


def drain(q) -> list[dict]:
    out = []
    while not q.empty():
        e = q.get_nowait()
        if e["type"] == "desk":
            out.append(e["data"])
    return out


def last(msgs, t):
    return [m for m in msgs if m["t"] == t][-1]


async def test_menu_navigation_from_the_panel(client):
    from app.modules import desk
    desk.menu.home()
    q = bus.subscribe()
    await client.post("/api/desk/input", json={"t": "hello", "fw": "t"})
    m = last(drain(q), "menu")
    assert m["title"] == "Kairo" and m["items"][:2] == ["Azi", "Lumini"] and not m["back"]
    assert m["keys"][0] == "Vorbește" and m["card"]["t"] == "Liber"
    await client.post("/api/desk/input", json={"t": "enc", "d": 1})
    await client.post("/api/desk/input", json={"t": "enc_btn", "ev": "short"})
    m = last(drain(q), "menu")
    assert m["title"] == "Lumini" and m["back"] and m["keys"] == ["Vorbește", "Stinge", "Aprinde"]
    assert m["slider"] == "lights"
    r = await client.post("/api/desk/input", json={"t": "btn", "id": 2, "ev": "short"})     # soft key "Stinge"
    assert "stins" in r.json()["message"].lower()
    r = await client.post("/api/desk/input", json={"t": "tap", "key": 1})                   # same key, touched
    assert "stins" in r.json()["message"].lower()
    await client.post("/api/desk/input", json={"t": "enc_btn", "ev": "long"})
    m = last(drain(q), "menu")
    assert m["title"] == "Kairo" and m["sel"] == 1      # back on the row we came from
    bus.unsubscribe(q)


async def test_done_and_postpone_buttons_act_on_what_comes_next(client):
    from app.modules import desk
    desk.menu.home()
    await call("plans_add", {"title": "Sună contabilul", "when": "11:05"})
    q = bus.subscribe()
    await client.post("/api/desk/input", json={"t": "refresh"})
    m = last(drain(q), "menu")
    assert m["keys"] == ["Vorbește", "Făcut", "Amână"] and m["card"]["t"] == "Sună contabilul"
    r = (await client.post("/api/desk/input", json={"t": "btn", "id": 3, "ev": "short"})).json()
    assert "contabil" in r["message"].lower()
    nxt = last(drain(q), "next")
    assert nxt["title"] == "Sună contabilul"
    r = (await client.post("/api/desk/input", json={"t": "btn", "id": 2, "ev": "short"})).json()
    assert "contabil" in r["message"].lower()
    msgs = drain(q)
    assert last(msgs, "next")["title"] == "" and last(msgs, "menu")["keys"] == ["Vorbește", "", ""]
    r = (await client.post("/api/desk/input", json={"t": "btn", "id": 2, "ev": "short"})).json()
    assert r["message"] is None                     # nothing left: the key is blank and does nothing
    bus.unsubscribe(q)


async def test_system_menu_needs_a_second_press(client, monkeypatch):
    from app.modules import desk
    ran = []

    async def fake_exec(*cmd, **kw):
        ran.append(cmd)

        class P:
            returncode = 0

            async def communicate(self):
                return b"", b""
        return P()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    desk.menu.home()
    desk.menu.stack.append("Sistem")
    r = (await client.post("/api/desk/input", json={"t": "btn", "id": 3, "ev": "short"})).json()
    assert "încă o dată" in r["message"]
    r = (await client.post("/api/desk/input", json={"t": "btn", "id": 3, "ev": "short"})).json()
    assert "Opresc" in r["message"]
    await asyncio.sleep(1.7)
    assert ran == [("sudo", "-n", "systemctl", "poweroff")]
    await client.post("/api/desk/input", json={"t": "btn", "id": 3, "ev": "long"})
    assert desk.menu.screen == "home"


async def test_slider_follows_the_screen(client, monkeypatch):
    from app.modules import desk
    desk.menu.home()
    r = (await client.post("/api/desk/input", json={"t": "slider", "v": 0.3})).json()
    assert r["volume"] == 0.3                       # home: Kairo's own volume, set by the bridge
    desk.menu.stack.append("Lumini")
    r = (await client.post("/api/desk/input", json={"t": "slider", "v": 0.6})).json()
    assert "volume" not in r
    await asyncio.sleep(desk.SLIDE_S + 0.2)
    from app.modules import home
    assert (await home.lights_options())["message"]     # lights were reachable; applied without error
    desk.menu.home()


async def test_talk_button_goes_to_the_voice_process(client):
    q = bus.subscribe()
    await client.post("/api/desk/input", json={"t": "btn", "id": 1, "ev": "short"})
    await client.post("/api/desk/input", json={"t": "btn", "id": 1, "ev": "long"})
    cmds = []
    while not q.empty():
        e = q.get_nowait()
        if e["type"] == "voice_cmd":
            cmds.append(e["data"]["cmd"])
    assert cmds == ["start", "stop"]
    bus.unsubscribe(q)


async def test_focus_keeps_kairo_quiet(client):
    from app.core.notify import speak
    bus.clients["voice"] += 1       # as if the voice process were connected
    q = bus.subscribe()
    await client.post("/api/desk/input", json={"t": "focus", "on": True})
    msgs = drain(q)
    assert last(msgs, "sleep")["on"] is True and last(msgs, "ring")["mode"] == "off"
    assert last(msgs, "led")["mode"] == "sleep" and last(msgs, "voice")["state"] == "sleep"
    speak("Hai la sală")
    assert not any(e["type"] == "speak" for e in [q.get_nowait() for _ in range(q.qsize())])
    assert (await call("desk_status"))["focus"] is True
    await client.post("/api/desk/voice", json={"state": "idle"})
    assert last(drain(q), "voice")["state"] == "sleep"
    await client.post("/api/desk/input", json={"t": "focus", "on": False})
    speak("Hai la sală")
    assert any(e["type"] == "speak" for e in [q.get_nowait() for _ in range(q.qsize())])
    bus.unsubscribe(q)
    bus.clients["voice"] = 0


async def test_desk_sensor_answers_presence_while_fresh(client):
    from datetime import timedelta

    from app.modules import desk, home
    assert desk.present() is None
    await client.post("/api/desk/input", json={"t": "presence", "here": False, "cm": 0})
    assert await home.presence() is False
    clock.freeze(clock.now() + timedelta(minutes=10))      # sensor silent → Home Assistant again
    assert desk.present() is None
    assert await home.presence() is True                    # the HA simulator says "on"


async def test_voice_state_drives_the_round_screen(client):
    q = bus.subscribe()
    await client.post("/api/desk/voice", json={"state": "listening", "level": 0.4})
    msgs = drain(q)
    assert last(msgs, "voice") == {"t": "voice", "state": "listening", "level": 0.4}
    assert last(msgs, "led")["mode"] == "listening"
    bus.unsubscribe(q)


async def test_desk_timer(client):
    r = await call("desk_timer", {"minutes": 25})
    assert "25" in r["message"]
    assert (await call("desk_status"))["timer_end"]
    await call("desk_timer", {"minutes": 0})
    assert not (await call("desk_status"))["timer_end"]


def test_kiosk_login(fresh_env, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    app.state.no_scheduler = True
    c = TestClient(app)
    assert c.get("/api/auth/kiosk", params={"t": "x"}).status_code == 401   # no token set → off
    monkeypatch.setattr(get_settings(), "kiosk_token", "k1")
    assert c.get("/api/auth/kiosk", params={"t": "x"}).status_code == 401
    r = c.get("/api/auth/kiosk", params={"t": "k1"}, follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/birou"
    assert c.get("/api/auth/status").json()["authed"]


async def test_bridge_routes_both_ways(client, monkeypatch):
    from app.desk import bridge
    sent, vol = [], []
    monkeypatch.setattr(bridge, "set_volume", lambda v: vol.append(v))
    b = bridge.Bridge(client, sent.append)
    await b.from_core({"type": "desk", "data": {"t": "toast", "text": "x"}})
    await b.from_core({"type": "chat", "data": {}})
    assert sent == [{"t": "toast", "text": "x"}]
    from app.modules import desk
    desk.menu.home()
    await b.from_panel({"t": "slider", "v": 0.5})
    assert vol == [0.5]
    down = bridge.Bridge(httpx.AsyncClient(base_url="http://127.0.0.1:9"), sent.append)
    await down.from_panel({"t": "slider", "v": 0.2})       # core down: the slider still works
    assert vol == [0.5, 0.2]
    await b.from_panel({"t": "hello", "fw": "t"})
    assert sent[-1]["t"] == "clock" and ":" in sent[-1]["hm"]
    assert bridge.clock_msg()["date"] == "joi, 17 dec"


async def test_voice_button_starts_and_stops_a_conversation(client):
    from app.voice.audio import SimIO
    from app.voice.core_client import Core
    from app.voice.process import VoiceLoop

    q = asyncio.Queue()   # the wake word never comes
    io = SimIO(q, out=_io.StringIO())
    loop = VoiceLoop(io, Core(client))
    started = asyncio.Event()

    async def long_session():
        started.set()
        await asyncio.sleep(30)
    loop._session = long_session
    task = asyncio.create_task(loop.listen())
    await loop.on_event({"type": "voice_cmd", "data": {"cmd": "start"}})
    await asyncio.wait_for(started.wait(), 2)
    await loop.on_event({"type": "voice_cmd", "data": {"cmd": "stop"}})
    await asyncio.sleep(0.05)
    assert loop.current.cancelled() and not task.done()     # stopped the talk, still listening
    q.put_nowait(None)
    await asyncio.wait_for(task, 2)
