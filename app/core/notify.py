"""Outgoing messages. Everything Kairo says lands in the single `messages` table (one
conversation for every channel) and on the event bus, from where the Telegram process,
the web and the voice process pick it up."""
from __future__ import annotations

import json
import random
import re
from datetime import timedelta
from pathlib import Path

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_db
from app.core.events import bus

PROMPTS = Path(__file__).resolve().parents[1] / "agent" / "prompts"


def log_message(role: str, channel: str, text: str, meta: dict | None = None) -> int:
    mid = get_db().insert("messages", {"ts": clock.iso(clock.now()), "role": role, "channel": channel, "text": text,
                                       "meta_json": json.dumps(meta, ensure_ascii=False) if meta else None})
    bus.publish("chat", {"id": mid, "role": role, "channel": channel, "text": text, "meta": meta})
    return mid


def send(text: str, buttons: list[list[dict]] | None = None, channel: str = "scheduler", kind: str = "info",
         voice: bool = False) -> int:
    """Proactive message to the owner. buttons: rows of {"text": "...", "data": "done:12"}."""
    meta = {"buttons": buttons, "kind": kind} if buttons or kind != "info" else None
    mid = log_message("assistant", channel, text, meta)
    bus.publish("notify", _notification(mid, text, buttons, kind))
    if voice:
        speak(text)
    return mid


# reminders he asked for may ring at any hour; news about code, habits and backups wait silently for the morning
QUIET_KINDS = {"dev", "habit", "project", "info", "weekly", "money_report", "printer", "bill"}


def _notification(mid: int, text: str, buttons: list | None, kind: str) -> dict:
    h = clock.now().hour
    return {"id": mid, "text": text, "buttons": buttons, "kind": kind,
            "silent": kind in QUIET_KINDS and (h >= 23 or h < 8)}


def acknowledge(client: str, mid: int) -> None:
    """A client that forwards messages (Telegram) says which one it delivered last."""
    if client == "telegram":
        get_db().kv_set("telegram.delivered", mid)


def missed_notifications(client: str, hours: int = 12) -> list[dict]:
    """What Kairo said on its own while Telegram was disconnected, oldest first."""
    if client != "telegram":
        return []
    db = get_db()
    last = db.kv_get("telegram.delivered")
    if last is None:
        db.kv_set("telegram.delivered", db.scalar("SELECT COALESCE(MAX(id), 0) FROM messages"))
        return []
    rows = db.all("SELECT * FROM messages WHERE id > ? AND role = 'assistant' AND channel = 'scheduler' AND ts >= ? "
                  "ORDER BY id DESC LIMIT 10", (last, clock.iso(clock.now() - timedelta(hours=hours))))
    out = []
    for r in reversed(rows):
        meta = json.loads(r["meta_json"]) if r["meta_json"] else {}
        out.append(_notification(r["id"], r["text"], meta.get("buttons"), meta.get("kind", "info")))
    return out


def speak(text: str) -> bool:
    """Say it out loud. False when nobody will hear it: sleep mode on the desk, or no voice process running."""
    from app.modules import desk
    if desk.focus_on() or not bus.online("voice"):
        return False
    bus.publish("speak", {"text": text})
    return True


def recent(limit: int = 30, before_id: int | None = None) -> list[dict]:
    rows = get_db().all("SELECT * FROM messages WHERE id < ? ORDER BY id DESC LIMIT ?", (before_id or 2**62, limit))
    for r in rows:
        r["meta"] = json.loads(r.pop("meta_json")) if r.get("meta_json") else None
    return list(reversed(rows))


_nudges: dict[str, list[str]] | None = None


def nudge_text(kind: str, tone: str, **fmt) -> str:
    global _nudges
    if _nudges is None:
        _nudges = {}
        cur = None
        for line in (PROMPTS / "nudges.md").read_text(encoding="utf-8").splitlines():
            m = re.match(r"^## (\S+)", line)
            if m:
                cur = m.group(1)
                _nudges[cur] = []
            elif line.startswith("- ") and cur:
                _nudges[cur].append(line[2:])
    options = _nudges.get(f"{kind}.{tone}") or _nudges.get(f"{kind}.normal") or ["{title}"]
    fmt.setdefault("owner", get_settings().owner_name)
    return random.choice(options).format(**fmt)


def prompt(name: str, **fmt) -> str:
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    s = get_settings()
    fmt.setdefault("owner", s.owner_name)
    fmt.setdefault("name", s.assistant_name)
    return text.format_map(_Safe(fmt))


class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def plan_buttons(pid: int, tokens_left: int, gentle: bool = False) -> list[list[dict]]:
    if gentle:
        return [[{"text": "Da ✓", "data": f"done:{pid}"}, {"text": "Nu azi", "data": f"skip:{pid}"}]]
    row = [{"text": "Făcut ✓", "data": f"done:{pid}"}]
    if tokens_left > 0:
        row.append({"text": "Peste 30 min", "data": f"post:{pid}:+30m"})
    return [row, [{"text": "Altă oră", "data": f"ask:{pid}"}, {"text": "Nu azi", "data": f"skip:{pid}"}]]
