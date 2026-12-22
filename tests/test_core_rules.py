"""Regressions in the brain, Telegram, live events, PINs, LEDs and updates."""
import asyncio
import subprocess
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.agent import brain as brain_mod
from app.agent.brain import Brain, ClaudeBackend
from app.core import clock
from app.core.config import get_settings
from app.core.events import bus
from app.core.notify import missed_notifications, send
from app.core.tools import call
from app.integrations.telegram_text import split, to_html


@pytest.fixture
def client(fresh_env):
    from app import main
    main._wrong_pins.clear()
    main.app.state.no_scheduler = True
    with TestClient(main.app) as c:
        yield c
    main._wrong_pins.clear()


class Scripted(ClaudeBackend):
    """ClaudeBackend with the network part replaced by a list of outcomes."""
    def __init__(self, *outcomes, tools=0):
        super().__init__()
        self.outcomes, self.calls, self.tools = list(outcomes), [], tools

    async def _ask(self, text, images, resume=True):
        self.calls.append(resume)
        self.client = object()
        self.tools_run += self.tools
        o = self.outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        if o == "hang":
            await asyncio.sleep(60)
        return o

    async def close(self):
        self.client = None


async def test_brain_recovers_with_a_fresh_session():
    b = Scripted(RuntimeError("session gone"), "salut")
    assert await b.ask("bună") == "salut" and b.calls == [True, False]


async def test_brain_never_repeats_after_a_tool_ran():
    b = Scripted(RuntimeError("died"), "salut", tools=1)
    with pytest.raises(RuntimeError):
        await b.ask("am dat 45 pe filament, notează")
    assert b.calls == [True] and b.client is None


async def test_brain_gives_up_on_a_hang_and_stays_usable(monkeypatch):
    monkeypatch.setattr(brain_mod, "ANSWER_TIMEOUT_S", 0.05)
    b = Scripted("hang", "salut")
    kairo = Brain(backend=b)
    r = await kairo.handle("ești acolo?")
    assert r.via == "offline" and "a durat prea mult" in r.text
    assert (await kairo.handle("acum?")).text == "salut"


async def test_claude_hears_what_happened_without_it(fresh_env):
    class Fake:
        prompts = []

        async def ask(self, text, images=None):
            self.prompts.append(text)
            return "ok"
    b = Brain(backend=Fake())
    await call("finance_add_account", {"name": "Cash"})
    await b.handle("ce faci?")
    await b.handle("am dat 45 lei pe kebab")    # quick path, Claude isn't asked
    send("Sală, acum.", kind="plan")
    await b.handle("cât am dat pe el?")
    last = Fake.prompts[-1]
    assert "[între timp]" in last and "am dat 45 lei pe kebab" in last and "Sală, acum." in last
    assert last.count("cât am dat pe el?") == 1 and "[între timp]" not in Fake.prompts[0]
    await b.handle("bine")
    assert "[între timp]" not in Fake.prompts[-1]


async def test_a_new_conversation_starts_with_what_kairo_knows(fresh_env):
    await call("memory_remember", {"topic": "preferinte", "text": "bea cafeaua fără zahăr"})
    assert "fără zahăr" in brain_mod.memory_context()


async def test_evening_answer_becomes_journal_without_claude(fresh_env):
    fresh_env.kv_set("evening.awaiting", clock.logical_day().isoformat())
    r = await Brain(backend=None).handle("A fost o zi lungă, am fost la sală și am terminat suportul.")
    assert "jurnal" in r.text and fresh_env.scalar("SELECT COUNT(*) FROM journal_entries") == 1


# ── Telegram ──

def test_markdown_for_telegram():
    assert to_html("## Bani\n**45 lei** pe *kebab* <3\n- unu\n`a*b*c`") == \
        "<b>Bani</b>\n<b>45 lei</b> pe <i>kebab</i> &lt;3\n• unu\n<code>a*b*c</code>"
    assert to_html("2 * 3 * 4 și [site](https://a.ro/?x=1&y=2)") == '2 * 3 * 4 și <a href="https://a.ro/?x=1&amp;y=2">site</a>'


def test_long_replies_are_cut_at_lines():
    text = "\n".join(f"rândul {i}" for i in range(1500))
    parts = split(text)
    assert len(parts) > 3 and all(len(p) <= 3800 for p in parts) and "\n".join(parts) == text
    assert split("a" * 9000)[0] == "a" * 3800 and split("  ") == []


async def test_telegram_gets_what_it_missed_once(fresh_env):
    send("veche")
    assert missed_notifications("telegram") == []       # first connection: nothing to catch up on
    mid = send("Sală, acum.", buttons=[[{"text": "Făcut", "data": "done:1"}]], kind="plan")
    got = missed_notifications("telegram")
    assert [(m["id"], m["text"], m["silent"]) for m in got] == [(mid, "Sală, acum.", False)] and got[0]["buttons"]
    assert missed_notifications("web") == []
    clock.advance(timedelta(hours=13))
    assert missed_notifications("telegram") == []       # too old to matter


def test_live_events_say_hello_replay_and_notice_who_left(client, fresh_env):
    head = {"x-core-token": get_settings().core_token}
    missed_notifications("telegram")
    mid = send("Sună contabilul.", kind="plan")
    with client.websocket_connect("/api/ws?client=telegram", headers=head) as ws:
        assert ws.receive_json()["type"] == "hello"
        assert ws.receive_json()["data"]["id"] == mid
        assert bus.online("telegram")
        ws.send_json({"ack": mid})
    for _ in range(50):
        if not bus.online("telegram"):
            break
        import time
        time.sleep(0.02)
    assert not bus.online("telegram") and missed_notifications("telegram") == []


# ── PINs ──

def test_pin_length_is_told_and_guessing_is_stopped(client, monkeypatch):
    from app import main
    monkeypatch.setattr(get_settings(), "web_pin", "482913")

    async def no_wait(_):
        return None
    monkeypatch.setattr(main.asyncio, "sleep", no_wait)
    assert client.get("/api/auth/status").json()["pin_len"] == 6
    codes = [client.post("/api/auth/login", json={"pin": "000000"}).status_code for _ in range(9)]
    assert codes == [401] * 8 + [429]
    assert client.post("/api/auth/login", json={"pin": "482913"}).status_code == 429
    main._wrong_pins["web"] = [t - 400 for t in main._wrong_pins["web"]]
    assert client.post("/api/auth/login", json={"pin": "482913"}).status_code == 200


# ── home ──

async def test_pulse_gives_every_strip_its_own_look_back():
    from app.integrations import wled
    a, b = wled.SimWLED(on=True, bri=90, rgb=(255, 0, 0), sx=40), wled.SimWLED(on=False, bri=10, rgb=(0, 0, 255))
    g = wled.WLEDGroup([])
    g.strips = [a, b]
    wled.set_wled(g)
    try:
        await wled.pulse(times=1, period_s=0.01)
    finally:
        wled.set_wled(None)
    assert (a.on, a.bri, a.rgb, a.sx) == (True, 90, (255, 0, 0), 40) and (b.on, b.bri, b.rgb) == (False, 10, (0, 0, 255))


async def test_no_weather_is_said_not_invented(monkeypatch):
    from app.integrations import weather

    def broken(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(weather.httpx, "AsyncClient", broken)
    weather._cache.clear()
    w = await weather.current()
    weather._cache.clear()
    assert w["temp"] is None and "nu știu" in weather.text(w)


async def test_ritual_times_are_checked(fresh_env):
    from app.scheduler.rituals import ritual_times
    for ritual, given, saved in (("morning", "7:30", "07:30"), ("weekly", "18", "SU 18:00"), ("money_monthly", "5 9:00", "05 09:00")):
        assert (await call("system_set_ritual_time", {"ritual": ritual, "at": given}))["ok"]
        assert ritual_times()[ritual] == saved
    assert not (await call("system_set_ritual_time", {"ritual": "morning", "at": "dimineața"}))["ok"]


async def test_timer_survives_a_restart(fresh_env):
    from app.modules import desk
    desk._save(timer_end=clock.iso(clock.now() - timedelta(minutes=2)), timer_total=900)
    desk.resume_timer()
    await asyncio.sleep(0.02)
    assert desk._state()["timer_end"] is None
    assert "15 minute" in fresh_env.scalar("SELECT text FROM messages ORDER BY id DESC LIMIT 1")


async def test_a_version_that_failed_here_is_not_pulled_again(tmp_path, monkeypatch, fresh_env):
    from app.modules import update

    def git(repo, *a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True,
                              capture_output=True, text=True).stdout.strip()
    origin, other, mine = tmp_path / "o.git", tmp_path / "other", tmp_path / "mine"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(other))
    for v in ("v1", "v2"):
        (other / "a.md").write_text(v)
        git(other, "add", "-A")
        git(other, "commit", "-qm", v)
        git(other, "push", "-q", "origin", "HEAD:main")
        if v == "v1":
            git(tmp_path, "clone", "-q", str(origin), str(mine))
    monkeypatch.setattr(get_settings(), "dev_repo", str(mine))
    fresh_env.kv_set(update.BAD, git(other, "rev-parse", "HEAD"))
    assert (await update.check())["status"] == "blocked" and (mine / "a.md").read_text() == "v1"
    (other / "a.md").write_text("v3")
    git(other, "commit", "-qam", "v3")
    git(other, "push", "-q", "origin", "HEAD:main")
    assert (await update.check())["status"] == "updated"


def test_the_day_ends_at_five():
    clock.freeze(datetime(2026, 12, 18, 1, 30))
    assert clock.logical_day().isoformat() == "2026-12-17"
