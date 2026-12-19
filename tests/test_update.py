import subprocess

from app.core.config import get_settings
from app.modules import update


def git(repo, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()


async def test_pulls_new_commits_by_itself(tmp_path, monkeypatch, fresh_env):
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(origin), str(other))
    (other / "README.md").write_text("v1")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "init")
    git(other, "push", "-q", "origin", "main")
    mine = tmp_path / "mine"
    git(tmp_path, "clone", "-q", str(origin), str(mine))
    monkeypatch.setattr(get_settings(), "dev_repo", str(mine))

    assert (await update.check())["status"] == "up_to_date"
    (other / "README.md").write_text("v2")
    git(other, "commit", "-qam", "docs: mai clar")
    git(other, "push", "-q", "origin", "main")
    assert (await update.check(apply=False))["status"] == "available"
    r = await update.check()
    assert r["status"] == "updated" and "mai clar" in r["message"]
    assert (mine / "README.md").read_text() == "v2"

    (mine / "README.md").write_text("edited by hand")
    (other / "README.md").write_text("v3")
    git(other, "commit", "-qam", "v3")
    git(other, "push", "-q", "origin", "main")
    assert (await update.check())["status"] == "blocked"  # never overwrites hand edits
