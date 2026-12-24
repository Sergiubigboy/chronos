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
import sys
from pathlib import Path

import httpx

from app.core import clock
from app.core.config import ROOT, get_settings
from app.core.db import get_db
from app.core import prefs
from app.core.notify import send
from app.core.tasks import spawn
from app.core.tools import ToolError, tool

log = logging.getLogger("kairo.dev")
FORBIDDEN = ("data/", ".env")
RESTART_CODE = 75  # exit code that tells app.run to start Kairo again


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


def claude_cli() -> str:
    """The Claude Code CLI: the installed one, else the copy bundled inside the claude-agent-sdk package
    (so a laptop without Node/Claude Code still works)."""
    found = shutil.which("claude")
    if found:
        return found
    try:
        import claude_agent_sdk
        base = Path(claude_agent_sdk.__file__).parent / "_bundled"
        for name in ("claude.exe", "claude"):
            if (base / name).exists():
                return str(base / name)
    except ImportError:
        pass
    return "claude"


def _safe_env() -> dict:
    s = get_settings()
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "USER", "TERM", "SYSTEMROOT", "USERPROFILE",
                                                        "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "COMSPEC", "PATHEXT")}
    # the venv first, so `python` inside the coding agent is the one with Kairo's dependencies
    keep["PATH"] = os.path.dirname(sys.executable) + os.pathsep + keep.get("PATH", "")
    if s.claude_code_oauth_token:
        keep["CLAUDE_CODE_OAUTH_TOKEN"] = s.claude_code_oauth_token
    if s.anthropic_api_key:
        keep["ANTHROPIC_API_KEY"] = s.anthropic_api_key
    return keep


GUIDE = ("Ești în modul dev al asistentului Kairo (repo-ul lui: FastAPI în app/, site React în web/src, "
         "teste în tests/). Cerere de la Sergiu: {request}\n"
         "Fă schimbarea completă și curată, cum ar face-o un dezvoltator bun; dacă cererea cere o unealtă nouă, "
         "adaug-o în app/modules cu @tool și un test. Textele din aplicație în română. "
         "Rulează `python -m pytest -q` (și `npx tsc -b` în web/ dacă ai atins site-ul și există web/node_modules). "
         "Nu atinge data/ sau .env, nu face git push. La final scrie un rezumat de 2-3 rânduri în română, pentru Sergiu.")


class DevOps:
    """Overridable in tests: how to run the coding agent, build, restart, check health and push."""

    async def code(self, worktree: Path, request: str) -> tuple[int, str]:
        settings = {"permissions": {"deny": ["Read(../**)", "Edit(../**)", "Read(**/.env)", "Read(**/data/**)",
                                             "Bash(curl:*)", "Bash(git push:*)", "Bash(sudo:*)"]}}
        (worktree / ".claude").mkdir(exist_ok=True)
        (worktree / ".claude" / "settings.local.json").write_text(json.dumps(settings))
        nm = Path(get_settings().dev_repo or ROOT) / "web" / "node_modules"
        if nm.exists() and not (worktree / "web" / "node_modules").exists():
            try:  # lets the agent type-check the site; a junction/symlink, nothing is copied
                os.symlink(nm, worktree / "web" / "node_modules", target_is_directory=True)
            except OSError:
                pass
        return await sh(claude_cli(), "-p", GUIDE.format(request=request), "--permission-mode", "acceptEdits",
                        "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash(python -m pytest:*),Bash(npx tsc:*),"
                        "Bash(npm run build:*),Bash(git status:*),Bash(git diff:*),WebSearch,WebFetch",
                        cwd=worktree, env=_safe_env(), timeout=1800)

    async def test(self, worktree: Path) -> tuple[int, str]:
        return await sh(sys.executable, "-m", "pytest", "-q", "-x", cwd=worktree,
                        env={**_safe_env(), "BRAIN_ENABLED": "false", "KAIRO_ENV_FILE": os.devnull})

    async def build(self, repo: Path) -> tuple[int, str]:
        npm = shutil.which("npm")
        if not npm:
            return 0, "fără npm: site-ul nu se reconstruiește"
        web = repo / "web"
        if not (web / "node_modules").exists():
            rc, out = await sh(npm, "ci", "--silent", cwd=web, env=dict(os.environ), timeout=900)
            if rc:
                return rc, out
        return await sh(npm, "run", "build", "--silent", cwd=web, env=dict(os.environ), timeout=900)

    @property
    def launcher(self) -> bool:
        """True when Kairo runs under `python -m app.run`, which restarts it and rolls back a crash."""
        return bool(os.environ.get("KAIRO_LAUNCHER"))

    async def restart(self) -> tuple[int, str]:
        if self.launcher:
            asyncio.get_running_loop().call_later(1.5, os._exit, RESTART_CODE)
            return 0, "later"
        return await sh("sudo", "systemctl", "restart", get_settings().dev_service_name, timeout=60)

    async def push(self, repo: Path) -> tuple[int, str]:
        return await sh("git", "push", "origin", "HEAD", cwd=repo, env=dict(os.environ), timeout=120)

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


_lock = asyncio.Lock()
_running = 0


def busy() -> bool:
    return _running > 0


async def _run(job: dict) -> None:
    """One change at a time: a second request waits and starts from the code the first one left."""
    global _running
    _running += 1
    try:
        async with _lock:
            await _run_one(job)
    finally:
        _running -= 1


async def _run_one(job: dict) -> None:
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
                 f"Kairo changed itself ({job['id']})", cwd=wt)
        rc, tout = await ops.test(wt)
        if rc:
            _, head = await sh("git", "rev-parse", "HEAD", cwd=repo)
            _, base = await sh("git", "merge-base", "HEAD", head.strip(), cwd=wt)
            if base.strip() != head.strip():  # the code moved on meanwhile (e.g. a fix landed): retry on top of it
                rrc, _ = await sh("git", "-c", "user.name=Kairo", "-c", "user.email=kairo@localhost", "rebase",
                                  head.strip(), cwd=wt)
                if rrc:
                    await sh("git", "rebase", "--abort", cwd=wt)
                else:
                    rc, tout = await ops.test(wt)
        job.update(tests_ok=rc == 0, tests=tout[-800:], diffstat=stat[-1500:])
        _, diff = await sh("git", "diff", "HEAD~1", "--", ".", ":(exclude)web/package-lock.json", cwd=wt)
        job["diff"] = diff[:20000]
        job["status"] = "awaiting_approval" if rc == 0 else "tests_failed"
        _save_job(job)
        if rc != 0:
            send(f"🛠 Testele pică pentru „{job['request']}”, așa că n-am aplicat nimic.\n{tout[-500:]}", kind="dev")
            return
        if prefs.get("dev_auto_apply"):
            r = await approve(job["id"])
            job.update(_jobs()[job["id"]])  # approve saved its own copy; don't overwrite it below
            if not r.get("deferred"):
                send(f"🛠 {job['request']}\n{job['summary'][-500:]}\n\n{r['message']}", kind="dev", buttons=UNDO)
            return
        send(f"🛠 Modul dev – „{job['request']}”\n{job['summary'][-500:]}\n\n{stat[-700:]}\nTestele trec. Aplic?",
             buttons=[[{"text": "Da, aplică", "data": f"dev_ok:{job['id']}"}, {"text": "Nu", "data": f"dev_no:{job['id']}"}]],
             kind="dev")
    except Exception as e:  # noqa: BLE001
        job.update(status="error", error=str(e)[:500])
        send(f"Modul dev a dat eroare: {e}")
    finally:
        _save_job(job)


UNDO = [[{"text": "Anulează schimbarea", "data": "dev_undo:last"}]]


@tool("dev_request", "Schimbă codul lui Kairo (site, culori, pagini, comportament, unelte noi). Claude Code lucrează pe un "
      "branch separat, rulează testele, apoi aplică singur (sau cere „da”, după setare), reconstruiește site-ul, repornește "
      "dacă trebuie și salvează pe GitHub. Dacă repornirea pică, revine singur. Se poate anula cu dev_undo.",
      {"request": {"type": "string", "description": "ce trebuie schimbat, cu toate detaliile spuse de Sergiu"}},
      required=["request"])
async def request(request: str) -> dict:
    s = get_settings()
    if not prefs.get("dev_enabled"):
        raise ToolError("Schimbările în cod sunt oprite. Se pornesc din Setări, „Kairo își poate schimba singur codul”.")
    if not shutil.which("git"):
        raise ToolError("Nu am git pe sistem.")
    if not (s.claude_code_oauth_token or s.anthropic_api_key or shutil.which("claude")):
        raise ToolError("Ca să-mi schimb codul am nevoie de tokenul Claude (CLAUDE_CODE_OAUTH_TOKEN în .env, din `claude setup-token`).")
    jid = clock.now().strftime("%Y%m%d%H%M%S")
    job = {"id": jid, "request": request, "branch": f"dev/{jid}", "repo": str(s.dev_repo or ROOT), "status": "queued",
           "created": clock.iso(clock.now())}
    _save_job(job)
    spawn(_run(job))
    return {"message": "M-am apucat. Durează câteva minute; îți spun când e gata.", "job": jid}


async def _changed(repo: Path, a: str, b: str = "HEAD") -> list[str]:
    _, out = await sh("git", "diff", "--name-only", a, b, cwd=repo)
    return [f for f in out.split() if f]


def _marker() -> Path:
    return get_settings().data_dir / "dev_pending.json"


async def _deploy(j: dict, prev: str, verb: str) -> dict:
    """After HEAD moved (merge or revert): rebuild the site if needed, restart if Python changed, push."""
    repo = Path(j["repo"])
    changed = await _changed(repo, prev)
    j["changed"] = changed[:50]
    if any(f.startswith("web/") for f in changed) and hasattr(ops, "build"):
        rc, out = await ops.build(repo)
        if rc:
            await sh("git", "reset", "--hard", prev, cwd=repo)
            await ops.build(repo)
            j["status"] = "build_failed"
            _save_job(j)
            return {"ok": False, "message": f"Site-ul nu s-a construit, așa că am revenit la ce era.\n{out[-300:]}"}
    needs_restart = any(not f.startswith(("web/", "docs/", "tests/")) and not f.endswith(".md") for f in changed)
    if not needs_restart:
        j["status"] = "applied" if verb == "apply" else "undone"
        _save_job(j)
        pushed = await _push(repo)
        return {"message": ("Gata, e aplicat. Reîncarcă pagina." if verb == "apply" else "Am anulat. Reîncarcă pagina.") + pushed}
    if getattr(ops, "launcher", False):
        _marker().write_text(json.dumps({"job": j["id"], "previous": prev, "verb": verb}))
        j["status"] = "restarting"
        _save_job(j)
        await ops.restart()
        return {"message": "Gata în cod; repornesc acum (câteva secunde). Dacă nu pornește, revin singur la ce era.",
                "deferred": True}
    j["status"] = "restarting"
    _save_job(j)
    await ops.restart()
    if await ops.healthy():
        j["status"] = "applied" if verb == "apply" else "undone"
        _save_job(j)
        pushed = await _push(repo)
        return {"message": ("Aplicat și repornit. Totul merge." if verb == "apply" else "Am anulat și repornit.") + pushed}
    await sh("git", "reset", "--hard", prev, cwd=repo)
    await ops.restart()
    ok = await ops.healthy()
    j["status"] = "rolled_back"
    _save_job(j)
    return {"ok": False, "message": "După repornire health check-ul a picat, așa că am revenit la versiunea anterioară"
                                   + (" (merge din nou)." if ok else " – dar nici ea nu răspunde; verifică pe Pi.")}


async def _push(repo: Path) -> str:
    if not prefs.get("dev_auto_push") or not hasattr(ops, "push"):
        return ""
    rc, out = await ops.push(repo)
    return " Salvat și pe GitHub." if rc == 0 else f" (Pe GitHub n-am putut salva: {out.strip().splitlines()[-1][:150] if out.strip() else rc}.)"


@tool("dev_approve", "Aplică o schimbare din modul dev care așteaptă „da”. Revine automat dacă pică.",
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
    _, head = await sh("git", "rev-parse", "HEAD", cwd=repo)
    j.update(previous=prev, head=head.strip())
    _save_job(j)
    r = await _deploy(j, prev, "apply")
    if not r.get("deferred"):
        await _cleanup(j)
    return r


@tool("dev_retry", "Reîncearcă o schimbare de cod care n-a trecut testele: o pune peste codul de acum, rulează din nou "
      "testele și o aplică dacă trec. Fără id = ultima picată.", {"job": {"type": "string"}})
async def retry(job: str | None = None) -> dict:
    jobs = _jobs()
    j = jobs.get(job) if job else next((x for x in reversed(list(jobs.values())) if x.get("status") == "tests_failed"), None)
    if not j or j.get("status") != "tests_failed":
        raise ToolError("Nu am o schimbare picată de reîncercat.")
    repo, wt = Path(j["repo"]), Path(j.get("worktree", ""))
    if not wt.exists():
        await sh("git", "worktree", "add", str(wt), j["branch"], cwd=repo)
    _, head = await sh("git", "rev-parse", "HEAD", cwd=repo)
    rc, out = await sh("git", "-c", "user.name=Kairo", "-c", "user.email=kairo@localhost", "rebase", head.strip(), cwd=wt)
    if rc:
        await sh("git", "rebase", "--abort", cwd=wt)
        raise ToolError(f"Nu se potrivește peste codul de acum: {out[-200:]}")
    rc, tout = await ops.test(wt)
    j.update(tests_ok=rc == 0, tests=tout[-800:])
    if rc:
        _save_job(j)
        return {"ok": False, "message": f"Tot pică testele:\n{tout[-400:]}"}
    j["status"] = "awaiting_approval"
    _save_job(j)
    return await approve(j["id"])


@tool("dev_undo", "Anulează ultima schimbare de cod aplicată (sau una anume, după id): o întoarce, reconstruiește, "
      "repornește și salvează pe GitHub.", {"job": {"type": "string", "description": "id; gol = ultima"}})
async def undo(job: str | None = None) -> dict:
    jobs = _jobs()
    if job and job != "last":
        j = jobs.get(job)
    else:
        j = next((x for x in reversed(list(jobs.values())) if x.get("status") == "applied"), None)
    if not j or j.get("status") != "applied" or not j.get("previous") or not j.get("head"):
        raise ToolError("Nu am o schimbare aplicată de anulat.")
    repo = Path(j["repo"])
    _, prev = await sh("git", "rev-parse", "HEAD", cwd=repo)
    prev = prev.strip()
    rc, out = await sh("git", "-c", "user.name=Kairo", "-c", "user.email=kairo@localhost", "revert", "--no-edit",
                       f"{j['previous']}..{j['head']}", cwd=repo)
    if rc:
        await sh("git", "revert", "--abort", cwd=repo)
        raise ToolError(f"Nu pot anula automat (s-au schimbat lucruri peste ea): {out[-200:]}")
    return await _deploy(j, prev, "undo")


async def after_start() -> None:
    """Called once Kairo is up again after a dev restart: report, push, and keep the rollback marker a bit longer
    so a crash in the first minute still rolls back (the launcher does that)."""
    data = get_settings().data_dir
    rb = data / "dev_rolled_back.json"
    if rb.exists():
        info = json.loads(rb.read_text() or "{}")
        rb.unlink()
        j = _jobs().get(info.get("job", ""))
        if j:
            j["status"] = "rolled_back"
            _save_job(j)
        if info.get("verb") == "update" and info.get("target"):
            get_db().kv_set("update.bad", info["target"])
        send("🛠 Schimbarea a stricat pornirea, așa că am revenit singur la versiunea de dinainte. Merge din nou.", kind="dev")
    m = _marker()
    if not m.exists():
        return
    info = json.loads(m.read_text() or "{}")
    j = _jobs().get(info.get("job", ""))
    await asyncio.sleep(45)
    if m.exists():
        m.unlink()
    if info.get("verb") == "update":
        send("🛠 " + info.get("summary", "M-am actualizat."), kind="dev")
        return
    if not j:
        return
    j["status"] = "applied" if info.get("verb") == "apply" else "undone"
    _save_job(j)
    await _cleanup(j)
    pushed = await _push(Path(j["repo"]))
    text = (f"🛠 Gata: {j['request']}\n{j.get('summary', '')[-400:]}" if info.get("verb") == "apply"
            else f"🛠 Am anulat: {j['request']}") + pushed
    send(text, kind="dev", buttons=UNDO if info.get("verb") == "apply" else None)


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
