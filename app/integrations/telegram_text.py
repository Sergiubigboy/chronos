"""Claude writes markdown; Telegram wants its own small HTML and at most 4096 characters a message."""
from __future__ import annotations

import html
import re

LIMIT = 3800  # room for the tags added below


def split(text: str, limit: int = LIMIT) -> list[str]:
    """Cut long replies at a paragraph, a line or a space, in that order."""
    text = (text or "").strip()
    out = []
    while len(text) > limit:
        cut = next((i for i in (text.rfind(sep, limit // 2, limit) for sep in ("\n\n", "\n", " ")) if i > 0), limit)
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*out, text] if text else out


def to_html(text: str) -> str:
    codes: list[str] = []

    def keep(m: re.Match) -> str:
        block = m.group(1) is not None
        codes.append(f"<pre>{m.group(1).strip()}</pre>" if block else f"<code>{m.group(2)}</code>")
        return f"\0{len(codes) - 1}\0"

    t = html.escape(text or "", quote=False)
    t = re.sub(r"```(?:\w*\n)?(.*?)```|`([^`\n]+)`", keep, t, flags=re.S)
    t = re.sub(r"^#{1,6}\s+(.+)$", r"<b>\1</b>", t, flags=re.M)
    t = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*(\S(?:[^*\n]*?\S)?)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", lambda m: f'<a href="{m[2].replace(chr(34), "%22")}">{m[1]}</a>', t)
    t = re.sub(r"^(\s*)[-*]\s+", r"\1• ", t, flags=re.M)
    return re.sub(r"\0(\d+)\0", lambda m: codes[int(m.group(1))], t)
