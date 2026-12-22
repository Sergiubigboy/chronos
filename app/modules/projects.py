"""Project hub: start a new project from anywhere ("fă-mi un site pentru printurile 3D") and
Claude Code builds it on the Pi, in its own folder, while you're away.

Each project is a git repo under PROJECTS_DIR (outside Kairo's repo). Claude Code runs headless
there with the subscription token only: no Kairo data, no .env, no access to Kairo's folder.
Every run is a commit, so any step can be undone. Results come back on Telegram.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import unicodedata
from pathlib import Path

from app.core import clock
from app.core.config import ROOT, get_settings
from app.core.db import get_db
from app.core.notify import send
from app.core.tasks import spawn
from app.core.tools import ToolError, tool
from app.modules.dev import _safe_env, claude_cli, sh

log = logging.getLogger("kairo.projects")
KV = "projects.hub"
_running: dict[str, asyncio.Task] = {}

GUIDE = """Lucrezi pentru Sergiu, pe Raspberry Pi-ul lui, într-un proiect nou al lui (folderul curent).
Construiește ce cere, pas cu pas, cu fișiere reale. Ține un README.md scurt la zi: ce e, cum se pornește,
ce mai e de făcut. Dacă poți, adaugă teste și rulează-le. Nu ieși din folderul ăsta.
La final scrie 3-5 rânduri în română: ce ai făcut, cum se încearcă, ce urmează."""


def projects_dir() -> Path:
    s = get_settings()
    p = Path(s.projects_dir) if s.projects_dir else ROOT.parent / "kairo-projects"
    p.mkdir(parents=True, exist_ok=True)
    return p


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40] or "proiect"


def _all() -> dict:
    return get_db().kv_get(KV, {}) or {}


def _save(p: dict) -> None:
    allp = _all()
    allp[p["slug"]] = p
    get_db().kv_set(KV, allp)


def _find(name: str) -> dict:
    allp = _all()
    key = slug(name)
    if key in allp:
        return allp[key]
    hits = [p for k, p in allp.items() if key in k or name.lower() in p["name"].lower()]
    if len(hits) == 1:
        return hits[0]
    raise ToolError("Nu găsesc proiectul." if not hits else "Mai multe proiecte se potrivesc: " + ", ".join(p["name"] for p in hits))


class Runner:
    """How Claude Code is invoked; replaced in tests."""

    async def run(self, folder: Path, prompt: str, session: str | None) -> tuple[int, dict]:
        settings = {"permissions": {"deny": ["Read(../**)", "Edit(../**)", f"Read({ROOT}/**)", f"Edit({ROOT}/**)",
                                             "Bash(sudo:*)", "Bash(git push:*)", "Bash(rm -rf /*)"]}}
        (folder / ".claude").mkdir(exist_ok=True)
        (folder / ".claude" / "settings.local.json").write_text(json.dumps(settings))
        args = [claude_cli(), "-p", prompt, "--output-format", "json", "--permission-mode", "acceptEdits",
                "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash,WebSearch,WebFetch",
                "--append-system-prompt", GUIDE]
        if session:
            args += ["--resume", session]
        rc, out = await sh(*args, cwd=folder, env=_safe_env(), timeout=get_settings().project_timeout_min * 60)
        try:
            data = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            data = {"result": out[-1500:]}
        return rc, data


runner = Runner()


async def _work(p: dict, prompt: str) -> None:
    folder = Path(p["path"])
    p.update(status="working", started=clock.iso(clock.now()))
    _save(p)
    try:
        rc, data = await runner.run(folder, prompt, p.get("session"))
        p["session"] = data.get("session_id") or p.get("session")
        summary = str(data.get("result") or "").strip()
        await sh("git", "add", "-A", cwd=folder)
        await sh("git", "reset", "-q", "HEAD", "--", ".claude/settings.local.json", cwd=folder)
        _, stat = await sh("git", "diff", "--cached", "--shortstat", cwd=folder)
        if stat.strip():
            await sh("git", "-c", "user.name=Kairo", "-c", "user.email=kairo@localhost", "commit", "-qm",
                     f"kairo: {prompt[:60]}", cwd=folder)
        p["runs"] = p.get("runs", 0) + 1
        p["cost_usd"] = round(p.get("cost_usd", 0) + float(data.get("total_cost_usd") or 0), 4)
        p["last_summary"] = summary[-1500:]
        p["status"] = "ready" if rc == 0 else "error"
        _save(p)
        head = "🧱 " + p["name"] + (" – gata runda asta." if rc == 0 else " – s-a oprit cu o eroare.")
        send(f"{head}\n{summary[-900:]}\n{stat.strip()}\n\nContinui? Scrie-mi ce să schimb sau „proiect {p['name']}: …”.",
             kind="project")
    except Exception as e:
        log.exception("project run failed")
        p.update(status="error", last_summary=str(e)[:500])
        _save(p)
        send(f"Proiectul {p['name']} a dat eroare: {e}")
    finally:
        _running.pop(p["slug"], None)


def _start(p: dict, prompt: str) -> None:
    if p["slug"] in _running:
        raise ToolError(f"Lucrez deja la {p['name']}. Îți scriu când termin runda.")
    _running[p["slug"]] = spawn(_work(p, prompt))


@tool("project_new", "Hub: pornește un proiect NOU (site, script, aplicație, piesă de cod) pe care Claude Code îl construiește pe Pi, "
      "în folderul lui, cât timp Sergiu e plecat. Dă-i un nume scurt și descrierea completă a ce vrea.",
      {"name": {"type": "string"}, "brief": {"type": "string"}}, required=["name", "brief"])
async def new(name: str, brief: str) -> dict:
    s = get_settings()
    if not s.projects_enabled:
        raise ToolError("Hub-ul de proiecte e oprit (PROJECTS_ENABLED=false în .env).")
    key = slug(name)
    if key in _all():
        raise ToolError(f"Am deja un proiect „{name}”. Zi-mi ce să continui la el.")
    folder = projects_dir() / key
    folder.mkdir(parents=True, exist_ok=False)
    await sh("git", "init", "-q", "-b", "main", cwd=folder)
    (folder / ".gitignore").write_text(".claude/settings.local.json\nnode_modules/\n.venv/\n__pycache__/\n.env\n")
    (folder / "BRIEF.md").write_text(f"# {name}\n\n{brief.strip()}\n", encoding="utf-8")
    p = {"slug": key, "name": name, "path": str(folder), "brief": brief, "created": clock.iso(clock.now()), "status": "queued"}
    _save(p)
    _start(p, f"Proiect nou: {name}.\n\nCe vrea Sergiu:\n{brief}\n\nÎncepe-l (BRIEF.md are cererea).")
    return {"project": key, "message": f"Am pornit „{name}” în {folder}. Îți scriu pe Telegram când e gata prima rundă."}


@tool("project_continue", "Hub: continuă un proiect existent cu o cerere nouă (schimbări, pasul următor, reparații).",
      {"name": {"type": "string"}, "request": {"type": "string"}}, required=["name", "request"])
async def cont(name: str, request: str) -> dict:
    p = _find(name)
    _start(p, request)
    return {"message": f"Continui la {p['name']}: {request[:80]}"}


@tool("project_list", "Hub: proiectele pornite din Kairo și starea lor.")
def plist() -> dict:
    ps = sorted(_all().values(), key=lambda p: p.get("created", ""), reverse=True)
    for p in ps:
        p["running"] = p["slug"] in _running
        if p["status"] in ("working", "queued") and not p["running"]:  # Kairo restarted in the middle of a round
            p["status"] = "întrerupt"
    return {"projects": [{k: v for k, v in p.items() if k != "session"} for p in ps],
            "message": "; ".join(f"{p['name']} – {p['status']}" for p in ps) or "Niciun proiect încă."}


@tool("project_status", "Hub: ce s-a făcut ultima dată la un proiect, plus istoricul de commit-uri.",
      {"name": {"type": "string"}}, required=["name"])
async def status(name: str) -> dict:
    p = _find(name)
    _, log_ = await sh("git", "log", "--oneline", "-8", cwd=p["path"])
    return {"project": {k: v for k, v in p.items() if k != "session"}, "log": log_.strip(),
            "message": f"{p['name']} ({p['status']}, {p.get('runs', 0)} runde):\n{p.get('last_summary', '')[-600:]}"}


@tool("project_undo", "Hub: anulează ultima rundă a unui proiect (revine la commit-ul dinainte).",
      {"name": {"type": "string"}}, required=["name"])
async def undo(name: str) -> dict:
    p = _find(name)
    if p["slug"] in _running:
        raise ToolError("Lucrez acum la el; încearcă după ce termin.")
    rc, out = await sh("git", "reset", "--hard", "HEAD~1", cwd=p["path"])
    if rc:
        raise ToolError("Nu am la ce reveni.")
    return {"message": f"Am revenit la versiunea dinainte în {p['name']}."}
