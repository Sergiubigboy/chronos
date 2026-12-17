import subprocess

import pytest

from app.core import prefs
from app.core.config import get_settings
from app.modules import dev


def git(repo, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()


class FakeOps:
    def __init__(self, healthy=True):
        self.healthy_ok, self.restarts = healthy, 0

    async def code(self, wt, request):
        (wt / "feature.txt").write_text(request)
        (wt / ".claude").mkdir(exist_ok=True)
        (wt / ".claude" / "settings.local.json").write_text("{}")
        return 0, "Am adăugat feature.txt"

    async def test(self, wt):
        return 0, "1 passed"

    async def restart(self):
        self.restarts += 1
        return 0, ""

    async def healthy(self):
        return self.healthy_ok


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    (r / ".gitignore").write_text("data/\n.env\n")
    (r / "app.txt").write_text("v1")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "init")
    monkeypatch.setattr(get_settings(), "dev_mode_enabled", True)
    return r


async def run_job(repo, req):
    job = {"id": req.replace(" ", ""), "request": req, "branch": f"dev/{req.replace(' ', '')}", "repo": str(repo), "status": "queued"}
    await dev._run(job)
    return dev._jobs()[job["id"]]


async def test_dev_change_waits_for_approval_then_applies(repo, monkeypatch):
    prefs.set_pref("dev_auto_apply", False)
    ops = FakeOps()
    monkeypatch.setattr(dev, "ops", ops)
    j = await run_job(repo, "add feature")
    assert j["status"] == "awaiting_approval" and j["tests_ok"]
    assert not (repo / "feature.txt").exists()  # nothing applied before "da"
    changed = git(repo, "diff", "--name-only", "main", j["branch"]).split()
    assert ".claude/settings.local.json" not in changed and "feature.txt" in changed
    r = await dev.approve(j["id"])
    assert "Aplicat" in r["message"] and (repo / "feature.txt").read_text() == "add feature"
    assert ops.restarts == 1 and dev._jobs()[j["id"]]["status"] == "applied"


async def test_unhealthy_restart_rolls_back(repo, monkeypatch):
    prefs.set_pref("dev_auto_apply", False)
    monkeypatch.setattr(dev, "ops", FakeOps(healthy=False))
    before = git(repo, "rev-parse", "HEAD")
    j = await run_job(repo, "break it")
    r = await dev.approve(j["id"])
    assert r["ok"] is False and git(repo, "rev-parse", "HEAD") == before
    assert not (repo / "feature.txt").exists() and dev._jobs()[j["id"]]["status"] == "rolled_back"


async def test_reject_and_disabled(repo, monkeypatch):
    prefs.set_pref("dev_auto_apply", False)
    monkeypatch.setattr(dev, "ops", FakeOps())
    j = await run_job(repo, "maybe")
    await dev.reject(j["id"])
    assert dev._jobs()[j["id"]]["status"] == "rejected"
    assert j["branch"] not in git(repo, "branch")
    monkeypatch.setattr(get_settings(), "dev_mode_enabled", False)
    with pytest.raises(dev.ToolError):
        await dev.request("x")


class WebOps(FakeOps):
    """A site-only change: built, pushed, no restart."""
    def __init__(self):
        super().__init__()
        self.builds, self.pushes = 0, 0

    async def code(self, wt, request):
        (wt / "web").mkdir(exist_ok=True)
        (wt / "web" / "theme.css").write_text("body{background:green}")
        return 0, "Site-ul e verde acum"

    async def build(self, repo):
        self.builds += 1
        return 0, "built"

    async def push(self, repo):
        self.pushes += 1
        return 0, ""


async def test_auto_apply_site_change_then_undo(repo, monkeypatch):
    prefs.set_pref("dev_auto_apply", True)
    ops = WebOps()
    monkeypatch.setattr(dev, "ops", ops)
    j = await run_job(repo, "fa site-ul verde")
    assert j["status"] == "applied" and (repo / "web" / "theme.css").exists()
    assert ops.builds == 1 and ops.pushes == 1 and ops.restarts == 0  # site only: no restart
    r = await dev.undo()
    assert "anulat" in r["message"].lower() and not (repo / "web" / "theme.css").exists()
    assert dev._jobs()[j["id"]]["status"] == "undone" and ops.pushes == 2
    assert "Revert" in git(repo, "log", "-1", "--format=%s")  # history kept, nothing force-pushed


async def test_launcher_restart_is_deferred(repo, monkeypatch, tmp_path):
    class LauncherOps(FakeOps):
        launcher = True
    prefs.set_pref("dev_auto_apply", True)
    ops = LauncherOps()
    monkeypatch.setattr(dev, "ops", ops)
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    j = await run_job(repo, "python change")
    assert j["status"] == "restarting" and ops.restarts == 1
    assert (tmp_path / "dev_pending.json").exists()


async def test_failed_change_is_retried_on_top_of_a_fix(repo, monkeypatch):
    prefs.set_pref("dev_auto_apply", True)

    class FlakyOps(FakeOps):
        async def test(self, wt):
            return (0, "ok") if (wt / "fix.txt").exists() else (1, "UnicodeDecodeError")
    monkeypatch.setattr(dev, "ops", FlakyOps())
    j = await run_job(repo, "voce noua")
    assert j["status"] == "tests_failed"
    (repo / "fix.txt").write_text("utf-8")  # meanwhile another change fixed the failing test
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fix")
    r = await dev.retry()
    assert r.get("ok", True) and dev._jobs()[j["id"]]["status"] == "applied" and (repo / "feature.txt").exists()
