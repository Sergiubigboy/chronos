"""Outgoing messages. Everything Kairo says lands in the single `messages` table (one
conversation for every channel) and on the event bus, from where the Telegram process,
the web and the voice process pick it up."""
from __future__ import annotations

import json
import random
import re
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
    bus.publish("notify", {"id": mid, "text": text, "buttons": buttons, "kind": kind})
    if voice:
        speak(text)
    return mid


def speak(text: str) -> None:
    from app.modules import desk
    if desk.focus_on():   # focus mode on the desk: Kairo stays quiet (the text is already in the chat)
        return
    bus.publish("speak", {"text": text})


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
