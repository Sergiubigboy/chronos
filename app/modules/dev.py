"""Dev mode: the assistant changes its own code, safely.

    request ─▶ worktree on branch dev/<id> ─▶ Claude Code edits (no data/, no .env) ─▶ tests
            ─▶ diff + summary sent for approval ─▶ "da" ─▶ merge ─▶ restart ─▶ health check
            ─▶ unhealthy? automatic rollback to the previous commit + restart.

Nothing here touches data/ or .env: the worktree is a separate checkout (both are git-ignored, so
they don't exist there) and Claude Code runs with Read/Edit denied outside the worktree.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
from pathlib import Path

import httpx

from app.core import clock
from app.core.config import ROOT, get_settings
from app.core.db import get_db
from app.core.notify import send
from app.core.tools import ToolError, tool

log = logging.getLogger("kairo.dev")
FORBIDDEN = ("data/", ".env")


async def sh(*args: str, cwd: Path | str = ROOT, env: dict | None = None, timeout: int = 900) -> tuple[int, str]:
    p = await asyncio.create_subprocess_exec(*args, cwd=str(cwd), env=env, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        return 124, "timeout"
    return p.returncode, out.decode(errors="replace")


def _jobs() -> dict:
    return get_db().kv_get("dev.jobs", {}) or {}


def _save_job(job: dict) -> None:
    jobs = _jobs()
    jobs[job["id"]] = job
    get_db().kv_set("dev.jobs", dict(list(jobs.items())[-20:]))


def _safe_env() -> dict:
    s = get_settings()
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "USER", "TERM")}
    if s.claude_code_oauth_token:
        keep["CLAUDE_CODE_OAUTH_TOKEN"] = s.claude_code_oauth_token
    return keep


class DevOps:
    """Overridable in tests: how to run the coding agent, restart the service and check health."""

    async def code(self, worktree: Path, request: str) -> tuple[int, str]:
        settings = {"permissions": {"deny": ["Read(../**)", "Edit(../**)", "Read(**/.env)", "Read(**/data/**)",
                                             "Bash(curl:*)", "Bash(git push:*)"]}}
        (worktree / ".claude").mkdir(exist_ok=True)
        (worktree / ".claude" / "settings.local.json").write_text(json.dumps(settings))
        prompt = (f"Ești în modul dev al asistentului Kairo (repo-ul lui). Cerere de la Sergiu: {request}\n"
                  "Fă schimbarea minimă, adaugă/actualizează teste, rulează `python -m pytest -q`. Nu atinge data/ sau .env. "
                  "La final scrie un rezumat de 2-3 rânduri în română.")
        return await sh("claude", "-p", prompt, "--permission-mode", "acceptEdits",
                        "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash(python -m pytest:*),Bash(npm run build:*)",
                        cwd=worktree, env=_safe_env(), timeout=1800)

    async def test(self, worktree: Path) -> tuple[int, str]:
        return await sh("python", "-m", "pytest", "-q", "-x", cwd=worktree, env={**_safe_env(), "BRAIN_ENABLED": "false"})

    async def restart(self) -> tuple[int, str]:
        return await sh("sudo", "systemctl", "restart", get_settings().dev_service_name, timeout=60)

    async def healthy(self) -> bool:
        for _ in range(20):
            await asyncio.sleep(3)
            try:
                async with httpx.AsyncClient(timeout=3) as c:
                    if (await c.get(get_settings().health_url)).status_code == 200:
                        return True
            except httpx.HTTPError:
                pass
        return False


ops = DevOps()


async def _run(job: dict) -> None:
    repo = Path(job["repo"])
    wt = repo.parent / f".kairo-dev-{job['id']}"
    job.update(status="working", worktree=str(wt))
    _save_job(job)
    try:
        rc, out = await sh("git", "worktree", "add", "-b", job["branch"], str(wt), "HEAD", cwd=repo)
        if rc:
            raise RuntimeError(out)
        rc, summary = await ops.code(wt, job["request"])
        job["summary"] = summary.strip()[-1500:]
        await sh("git", "add", "-A", cwd=wt)
        _, changed = await sh("git", "diff", "--cached", "--name-only", cwd=wt)
        bad = [f for f in changed.split() if f.startswith(FORBIDDEN) or f == ".claude/settings.local.json"]
        for f in bad:
            await sh("git", "reset", "-q", "HEAD", "--", f, cwd=wt)
        _, stat = await sh("git", "diff", "--cached", "--stat", cwd=wt)
        if not stat.strip():
            job.update(status="no_change")
            send(f"Modul dev: n-am schimbat nimic pentru „{job['request']}”.\n{job['summary'][-400:]}")
            return
        await sh("git", "-c", "user.name=Kairo", "-c", "user.email=kairo@localhost", "commit", "-qm",
                 f"dev: {job['request'][:60]}", cwd=wt)
        rc, tout = await ops.test(wt)
        job.update(tests_ok=rc == 0, tests=tout[-800:], diffstat=stat[-1500:])
        _, diff = await sh("git", "diff", "HEAD~1", "--", ".", ":(exclude)web/package-lock.json", cwd=wt)
        job["diff"] = diff[:20000]
        job["status"] = "awaiting_approval" if rc == 0 else "tests_failed"
        _save_job(job)
        if rc == 0:
            send(f"🛠 Modul dev – „{job['request']}”\n{job['summary'][-500:]}\n\n{stat[-700:]}\nTestele trec. Aplic?",
                 buttons=[[{"text": "Da, aplică", "data": f"dev_ok:{job['id']}"}, {"text": "Nu", "data": f"dev_no:{job['id']}"}]],
                 kind="dev")
        else:
            send(f"🛠 Modul dev: testele pică pentru „{job['request']}”, nu aplic.\n{tout[-500:]}", kind="dev")
    except Exception as e:  # noqa: BLE001
        job.update(status="error", error=str(e)[:500])
        send(f"Modul dev a dat eroare: {e}")
    finally:
        _save_job(job)


@tool("dev_request", "Modul dev: cere o schimbare în codul asistentului (UI, categorii, comportament). Lucrează pe un branch, "
      "rulează testele și cere aprobare înainte să aplice.", {"request": {"type": "string"}}, required=["request"])
async def request(request: str) -> dict:
    s = get_settings()
    if not s.dev_mode_enabled:
        raise ToolError("Modul dev e oprit (DEV_MODE_ENABLED=false în .env).")
    if not shutil.which("git"):
        raise ToolError("Nu am git pe sistem.")
    jid = clock.now().strftime("%Y%m%d%H%M%S")
    job = {"id": jid, "request": request, "branch": f"dev/{jid}", "repo": str(ROOT), "status": "queued",
           "created": clock.iso(clock.now())}
    _save_job(job)
    asyncio.create_task(_run(job))
    return {"message": "Lucrez la schimbare pe un branch separat. Îți trimit diff-ul și rezultatul testelor.", "job": jid}


@tool("dev_approve", "Aplică (merge + repornire) o schimbare din modul dev, după aprobarea lui Sergiu. Revine automat dacă pică.",
      {"job": {"type": "string"}}, required=["job"])
async def approve(job: str) -> dict:
    j = _jobs().get(job)
    if not j or j["status"] != "awaiting_approval":
        raise ToolError("Nu am o schimbare care așteaptă aprobare cu id-ul ăsta.")
    repo = Path(j["repo"])
    _, prev = await sh("git", "rev-parse", "HEAD", cwd=repo)
    prev = prev.strip()
    rc, out = await sh("git", "merge", "--ff-only", j["branch"], cwd=repo)
    if rc:
        rc, out = await sh("git", "-c", "user.name=Kairo", "-c", "user.email=kairo@localhost", "merge", "--no-edit", j["branch"], cwd=repo)
        if rc:
            await sh("git", "merge", "--abort", cwd=repo)
            raise ToolError(f"Merge eșuat: {out[-300:]}")
    j.update(status="restarting", previous=prev)
    _save_job(j)
    await ops.restart()
    if await ops.healthy():
        j["status"] = "applied"
        _save_job(j)
        await _cleanup(j)
        return {"message": "Aplicat și repornit. Totul merge."}
    await sh("git", "reset", "--hard", prev, cwd=repo)
    await ops.restart()
    ok = await ops.healthy()
    j["status"] = "rolled_back"
    _save_job(j)
    await _cleanup(j)
    return {"ok": False, "message": "După repornire health check-ul a picat, așa că am revenit la versiunea anterioară"
                                   + (" (merge din nou)." if ok else " – dar nici ea nu răspunde; verifică pe Pi.")}


@tool("dev_reject", "Renunță la o schimbare din modul dev.", {"job": {"type": "string"}}, required=["job"])
async def reject(job: str) -> dict:
    j = _jobs().get(job)
    if not j:
        raise ToolError("Nu găsesc schimbarea.")
    j["status"] = "rejected"
    _save_job(j)
    await _cleanup(j, delete_branch=True)
    return {"message": "Am renunțat la schimbare."}


async def _cleanup(j: dict, delete_branch: bool = False) -> None:
    repo = Path(j["repo"])
    if j.get("worktree"):
        await sh("git", "worktree", "remove", "--force", j["worktree"], cwd=repo)
    if delete_branch:
        await sh("git", "branch", "-D", j["branch"], cwd=repo)


@tool("dev_status", "Starea cererilor din modul dev.")
def status() -> dict:
    jobs = list(_jobs().values())[-5:]
    return {"jobs": [{k: v for k, v in j.items() if k not in ("diff",)} for j in jobs],
            "message": "; ".join(f"{j['id']} {j['request'][:40]} – {j['status']}" for j in jobs) or "Nicio cerere."}
