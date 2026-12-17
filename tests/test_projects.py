import asyncio
import subprocess

import pytest

from app.core.config import get_settings
from app.core.tools import ToolError
from app.modules import projects


class FakeRunner:
    def __init__(self):
        self.calls = []

    async def run(self, folder, prompt, session):
        self.calls.append((folder, prompt, session))
        (folder / "index.html").write_text(f"<h1>{len(self.calls)}</h1>")
        return 0, {"result": f"Am făcut runda {len(self.calls)}.", "session_id": "s-1", "total_cost_usd": 0.1}


@pytest.fixture
def hub(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "projects_enabled", True)
    monkeypatch.setattr(s, "projects_dir", str(tmp_path / "proj"))
    r = FakeRunner()
    monkeypatch.setattr(projects, "runner", r)
    return r


async def wait_idle():
    while projects._running:
        await asyncio.sleep(0.01)


async def test_new_project_is_built_committed_and_reported(hub):
    r = await projects.new("Site printuri 3D", "un site cu produsele mele printate")
    assert r["project"] == "site-printuri-3d"
    await wait_idle()
    p = projects._all()["site-printuri-3d"]
    assert p["status"] == "ready" and p["session"] == "s-1" and p["runs"] == 1
    log = subprocess.run(["git", "log", "--oneline"], cwd=p["path"], capture_output=True, text=True).stdout
    assert "kairo:" in log
    st = await projects.status("printuri")
    assert "runda 1" in st["message"]
    # continue resumes the same Claude session
    await projects.cont("site printuri 3d", "adaugă o pagină de contact")
    await wait_idle()
    assert hub.calls[-1][2] == "s-1" and projects._all()["site-printuri-3d"]["runs"] == 2
    await projects.undo("site printuri 3d")
    assert "1" in (projects.projects_dir() / "site-printuri-3d" / "index.html").read_text()
    from app.core.notify import recent
    assert any("Site printuri 3D" in m["text"] for m in recent())


async def test_hub_off_and_duplicates(hub, monkeypatch):
    await projects.new("X", "ceva")
    await wait_idle()
    with pytest.raises(ToolError):
        await projects.new("x", "iar")
    monkeypatch.setattr(get_settings(), "projects_enabled", False)
    with pytest.raises(ToolError):
        await projects.new("Y", "ceva")
