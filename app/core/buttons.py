"""Inline button callbacks, shared by Telegram and the web chat."""
from __future__ import annotations

from datetime import datetime, timedelta

from app.core import clock
from app.core.db import get_db
from app.core.tools import ToolContext, ToolError, call
from app.core.when import parse_when


async def handle(data: str, channel: str = "telegram") -> str:
    ctx = ToolContext(channel=channel)
    kind, _, rest = data.partition(":")
    if kind == "done":
        return (await call("plans_done", {"id": int(rest)}, ctx))["message"]
    if kind == "post":
        cid, _, when = rest.partition(":")
        return (await call("plans_postpone", {"id": int(cid), "until": when or "+30m"}, ctx))["message"]
    if kind == "ask":
        get_db().kv_set("awaiting_time", {"id": int(rest), "since": clock.iso(clock.now())})
        return "La ce oră? (de ex. 18:30 sau „peste 45 min”)"
    if kind == "skip":
        r = await call("plans_cancel", {"id": int(rest), "reason": "nu azi"}, ctx)
        return r["message"]
    if kind in ("hstrict", "hok"):
        return (await call("habits_update", {"id": int(rest), "strict": kind == "hstrict"}, ctx))["message"]
    if kind == "hno":
        return (await call("habits_forget", {"id": int(rest)}, ctx))["message"]
    if kind == "dev_ok":
        return (await call("dev_approve", {"job": rest}, ctx))["message"]
    if kind == "dev_undo":
        return (await call("dev_undo", {"job": rest}, ctx))["message"]
    if kind == "dev_no":
        return (await call("dev_reject", {"job": rest}, ctx))["message"]
    if kind == "order_ready":
        return (await call("order_update", {"id": int(rest), "status": "gata"}, ctx))["message"]
    if kind == "undo":
        return (await call("finance_undo_last", {}, ctx))["message"]
    return "Nu știu butonul ăsta."


async def maybe_awaited_time(text: str, channel: str) -> str | None:
    """If we just asked 'la ce oră?', treat the next short answer as the new time."""
    db = get_db()
    w = db.kv_get("awaiting_time")
    if not w:
        return None
    if clock.now() - datetime.fromisoformat(w["since"]) > timedelta(minutes=30):
        db.kv_set("awaiting_time", None)
        return None
    try:
        parse_when(text)
    except ToolError:
        return None  # "am dat 45 lei" is not an hour: handle it as usual and keep waiting for the answer
    db.kv_set("awaiting_time", None)
    r = await call("plans_postpone", {"id": w["id"], "until": text}, ToolContext(channel=channel))
    return r["message"]
