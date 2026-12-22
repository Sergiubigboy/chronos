"""Kairo updates itself: fetch the branch it runs on, fast-forward, install what changed, rebuild the site,
restart through the launcher (which rolls back if the new version doesn't start). No terminal needed.

Runs by itself every `update_check_min` minutes (only under `python -m app.run`), or on „actualizează-te”.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
from pathlib import Path

from app.core import prefs
from app.core.config import ROOT, get_settings
from app.core.db import get_db
from app.core.notify import send
from app.core.tools import ToolError, tool
from app.modules import dev

log = logging.getLogger("kairo.update")
lock = asyncio.Lock()


async def _git(*a: str, repo: Path) -> tuple[int, str]:
    return await dev.sh("git", *a, cwd=repo, env=dict(os.environ), timeout=300)


BAD = "update.bad"   # a commit on GitHub that failed here; not tried again by itself until something newer appears


async def check(apply: bool = True, quiet: bool = False, asked: bool = False) -> dict:
    """→ {"status": "up_to_date" | "updated" | "restarting" | "blocked" | "error", "message": …}"""
    repo = Path(get_settings().dev_repo or ROOT)
    if not (repo / ".git").exists() or not shutil.which("git"):
        return {"status": "error", "message": "Nu sunt într-un repo git, nu mă pot actualiza singur."}
    if dev.busy():
        return {"status": "blocked", "message": "Lucrez acum la o schimbare de cod; mă actualizez după."}
    async with lock:
        rc, branch = await _git("rev-parse", "--abbrev-ref", "HEAD", repo=repo)
        branch = branch.strip()
        if rc or branch == "HEAD":
            return {"status": "error", "message": "Nu sunt pe un branch, nu știu de unde să iau actualizări."}
        rc, out = await _git("fetch", "-q", "origin", branch, repo=repo)
        if rc:
            return {"status": "error", "message": f"Nu ajung la GitHub: {out.strip()[-200:]}"}
        _, behind = await _git("rev-list", "--count", f"HEAD..origin/{branch}", repo=repo)
        _, ahead = await _git("rev-list", "--count", f"origin/{branch}..HEAD", repo=repo)
        behind, ahead = int(behind.strip() or 0), int(ahead.strip() or 0)
        if behind == 0:
            if ahead and prefs.get("dev_auto_push"):
                await _git("push", "-q", "origin", "HEAD", repo=repo)  # local self-made changes that didn't reach GitHub
            return {"status": "up_to_date", "message": "Sunt la zi."}
        _, target = await _git("rev-parse", f"origin/{branch}", repo=repo)
        target = target.strip()
        if get_db().kv_get(BAD) == target and apply and not asked:
            return {"status": "blocked", "message": "Ultima versiune de pe GitHub n-a pornit aici; aștept una nouă."}
        if not apply:
            return {"status": "available", "message": f"Am {behind} actualizări noi pe GitHub."}
        _, dirty = await _git("status", "--porcelain", "--untracked-files=no", repo=repo)
        if dirty.strip():
            return {"status": "blocked", "message": "Am fișiere modificate de mână în folder, nu mă actualizez peste ele:\n"
                                                    + dirty.strip()[:300]}
        _, prev = await _git("rev-parse", "HEAD", repo=repo)
        prev = prev.strip()
        if ahead:  # my own dev commits are not on GitHub yet: merge, then push both
            rc, out = await dev.sh("git", "-c", "user.name=Kairo", "-c", "user.email=kairo@localhost", "merge",
                                   "--no-edit", f"origin/{branch}", cwd=repo, env=dict(os.environ))
            if rc:
                await _git("merge", "--abort", repo=repo)
                return {"status": "error", "message": f"Actualizarea se bate cu schimbările mele locale: {out[-200:]}"}
        else:
            rc, out = await _git("merge", "--ff-only", f"origin/{branch}", repo=repo)
            if rc:
                return {"status": "error", "message": out.strip()[-200:]}
        _, log_ = await _git("log", "--format=%s", f"{prev}..HEAD", "--no-merges", repo=repo)
        titles = [t for t in log_.strip().splitlines() if t][:8]
        r = await deploy(repo, prev, "update", "M-am actualizat: " + "; ".join(titles), target)
        if r["status"] == "error":
            get_db().kv_set(BAD, target)
        if ahead and prefs.get("dev_auto_push"):
            await _git("push", "-q", "origin", "HEAD", repo=repo)
        if not quiet and not r.get("deferred"):
            send(r["message"], kind="dev")
        return r


def _extras() -> str:
    """The optional parts installed here (panel, voice) stay installed and up to date."""
    from importlib.util import find_spec
    return ",".join(["dev", *(name for name, mod in (("desk", "serial"), ("voice", "sounddevice")) if find_spec(mod))])


async def deploy(repo: Path, prev: str, verb: str, summary: str, target: str = "") -> dict:
    """HEAD moved from prev: install what changed, rebuild the site, restart if Python changed."""
    _, out = await dev.sh("git", "diff", "--name-only", prev, "HEAD", cwd=repo)
    changed = [f for f in out.split() if f]
    if "pyproject.toml" in changed:
        rc, out = await dev.sh(sys.executable, "-m", "pip", "install", "-q", "-e", f".[{_extras()}]", cwd=repo,
                               env=dict(os.environ), timeout=900)
        if rc:
            await _git("reset", "--hard", prev, repo=repo)
            return {"ok": False, "status": "error", "message": f"N-am putut instala ce cere versiunea nouă, am rămas pe cea veche.\n{out[-300:]}"}
    if any(f.startswith("web/") for f in changed):
        web = repo / "web"
        npm = shutil.which("npm")
        if npm and "web/package-lock.json" in changed:
            await dev.sh(npm, "ci", "--silent", cwd=web, env=dict(os.environ), timeout=900)
        rc, out = await dev.ops.build(repo)
        if rc:
            await _git("reset", "--hard", prev, repo=repo)
            await dev.ops.build(repo)
            return {"ok": False, "status": "error", "message": f"Site-ul nou nu s-a construit, am rămas pe versiunea veche.\n{out[-300:]}"}
    needs_restart = any(not f.startswith(("web/", "docs/", "tests/")) and not f.endswith(".md") for f in changed)
    if needs_restart and dev.ops.launcher:
        (get_settings().data_dir / "dev_pending.json").write_text(
            json.dumps({"job": verb, "previous": prev, "verb": verb, "summary": summary, "target": target}))
        await dev.ops.restart()
        return {"status": "restarting", "deferred": True, "message": summary + " Repornesc câteva secunde."}
    tail = " Reîncarcă pagina." if not needs_restart else " Repornește-mă ca să intre în vigoare."
    return {"status": "updated", "message": summary + "." + tail}


@tool("system_update", "Actualizează-te singur de pe GitHub (ultimele schimbări), cu reconstruirea site-ului și repornire. "
      "Cu check_only=true doar spune dacă sunt actualizări.", {"check_only": {"type": "boolean"}})
async def update(check_only: bool = False) -> dict:
    r = await check(apply=not check_only, quiet=True, asked=True)
    if r["status"] == "error":
        raise ToolError(r["message"])
    return r
