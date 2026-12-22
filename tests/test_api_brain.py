import pytest
from fastapi.testclient import TestClient

from app.agent.brain import Brain
from app.core import tools as toolreg


class FakeBackend:
    """Stands in for Claude: records prompts and calls a tool like the model would."""
    def __init__(self):
        self.prompts = []

    async def ask(self, text, images=None):
        self.prompts.append(text)
        if "cât am cheltuit" in text:
            r = await toolreg.call("finance_summary", {"period": "month"})
            return f"Luna asta ai cheltuit {r['out_minor'] // 100} lei."
        if images:
            r = await toolreg.call("meals_log", {"description": "paste cu pui", "kcal_low": 650, "kcal_high": 850})
            return r["message"]
        return "ok"

    async def close(self):
        pass


@pytest.fixture
def client(fresh_env):
    from app.main import app
    app.state.no_scheduler = True
    with TestClient(app) as c:
        yield c


def test_auth_and_journal_lock(client):
    assert client.get("/api/today").status_code == 401
    assert client.post("/api/auth/login", json={"pin": "1"}).status_code == 401
    assert client.post("/api/auth/login", json={"pin": "0000"}).status_code == 200
    assert client.get("/api/today").status_code == 200
    assert client.get("/api/journal/days").status_code == 423
    assert client.post("/api/tools/journal_add", json={"text": "x"}).status_code == 423
    client.post("/api/journal/unlock", json={"pin": "0000"})
    assert client.post("/api/tools/journal_add", json={"text": "Zi bună"}).json()["ok"]
    assert client.get("/api/journal/days").json()["days"][0]["entries"] == 1


def test_quick_add_through_chat_and_screens(client):
    client.post("/api/auth/login", json={"pin": "0000"})
    client.post("/api/tools/finance_add_account", json={"name": "Cash", "opening_balance": 200})
    r = client.post("/api/chat", json={"text": "am dat 45 de lei pe filament"}).json()
    assert r["via"] == "quick" and "45 lei" in r["text"]
    ov = client.get("/api/finance/overview").json()
    assert ov["out_minor"] == 4500 and ov["transactions"][0]["project"] == "print3d"
    t = client.get("/api/today").json()
    assert t["money"]["today_out"] == 4500 and t["food"] is None
    assert "items" in t["day"] and isinstance(t["tomorrow"], list)
    pr = client.get("/api/finance/project/print3d").json()
    assert pr["project"]["month_out"] == 4500 and pr["transactions"][0]["note"] == "filament"
    assert any(p["slug"] == "personal" and p["kind"] == "personal" for p in ov["projects"])
    you = client.get("/api/you").json()
    assert "habits" in you and len(you["weeks"]) == 8
    assert client.get("/voce", follow_redirects=False).headers["location"] == "/?voce=1"
    hist = client.get("/api/chat/history").json()["messages"]
    assert [m["role"] for m in hist[-2:]] == ["user", "assistant"]
    s = client.get("/api/settings").json()
    assert any(p["key"] == "postpone_tokens_per_day" for p in s["prefs"])
    assert client.post("/api/settings", json={"key": "postpone_tokens_per_day", "value": 3}).json()["ok"]
    assert client.post("/api/settings", json={"key": "escalation_minutes", "value": "5,1"}).json()["ok"] is False


async def test_brain_uses_backend_with_context(fresh_env):
    fake = FakeBackend()
    b = Brain(backend=fake)
    await toolreg.call("finance_add_account", {"name": "Cash"})
    await toolreg.call("finance_add_transaction", {"amount": 30, "direction": "out", "note": "kebab"})
    r = await b.handle("cât am cheltuit luna asta?", channel="telegram")
    assert r.via == "claude" and "30 lei" in r.text
    assert fake.prompts[0].startswith("[context:") and "[canal: telegram]" in fake.prompts[0]
    # a photo goes to the model, which logs the meal and closes the open meal plan
    await toolreg.call("plans_add", {"title": "Mănâncă: prânz", "when": "10:00", "until": "12:00"})
    from app.modules.plans import due_actions
    due_actions()
    r = await b.handle("", channel="telegram", images=[(b"jpg", "image/jpeg")])
    assert "650–850" in r.text and "✓ Mănâncă: prânz" in r.text


async def test_offline_brain_still_quick_adds(fresh_env):
    b = Brain(backend=None)
    await toolreg.call("finance_add_account", {"name": "Cash"})
    assert (await b.handle("am primit 100 lei de la Andrei")).via == "quick"
    r = await b.handle("ce mai faci?")
    assert r.via == "offline"


async def test_button_flow(fresh_env):
    from app.core.buttons import handle
    await toolreg.call("plans_add", {"title": "Sală", "when": "10:00"})
    from app.modules.plans import due_actions
    due_actions()
    assert "La ce oră" in await handle("ask:1")
    b = Brain(backend=None)
    r = await b.handle("18:30")
    assert "Sală" in r.text and "18:30" in r.text
    assert "✓ Sală" in await handle("done:1")


def test_every_tool_has_romanian_description_and_schema(fresh_env):
    cat = toolreg.catalog()
    assert len(cat) > 50
    for t in cat:
        assert t["description"] and t["schema"]["type"] == "object"


async def test_food_stays_out_of_everything_until_turned_on(client):
    client.post("/api/auth/login", json={"pin": "0000"})
    from app.agent.brain import context_line, count_tokens
    from app.core import prefs
    assert "kcal" not in context_line() and client.get("/api/today").json()["food"] is None
    prefs.set_pref("food_tracking", True)
    prefs.set_pref("style", "scurt, cu glume")
    assert "kcal" in context_line() and "cu glume" in context_line()
    count_tokens({"input_tokens": 100, "cache_read_input_tokens": 20000, "output_tokens": 50})
    r = await toolreg.call("system_usage", {})
    assert "20 mii tokeni citiți" in r["message"] and "50 scriși" in r["message"]


async def test_a_project_that_is_not_his_leaves_the_list(client):
    client.post("/api/auth/login", json={"pin": "0000"})
    await toolreg.call("finance_archive_project", {"project": "haine"})
    await toolreg.call("finance_add_transaction", {"amount": 50, "direction": "out", "note": "tricou"})
    r = client.get("/api/finance/overview?period=month").json()
    names = [p["name"] for p in r["projects"]]
    assert "Haine" not in names and "Personal" in names
