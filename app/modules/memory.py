"""Long-term memory: Markdown in the Obsidian vault (Assistant/) that Sergiu can read and edit,
plus a facts table for structured recall. The agent reads selectively, never everything."""
from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_db
from app.core.tools import ToolError, tool

TOPICS = ("profil", "oameni", "preferinte", "proiecte", "sanatate", "bani", "decizii", "altele")


def assistant_dir() -> Path:
    p = get_settings().vault / "Assistant"
    (p / "Memorie").mkdir(parents=True, exist_ok=True)
    return p


def _topic_file(topic: str) -> Path:
    t = re.sub(r"[^a-z0-9_-]", "", topic.lower()) or "altele"
    return assistant_dir() / "Memorie" / f"{t}.md"


@tool("memory_remember", "Ține minte un fapt stabil despre Sergiu (preferință, om, decizie, proiect).",
      {"topic": {"type": "string", "enum": list(TOPICS)}, "text": {"type": "string"}}, required=["topic", "text"])
def remember(topic: str, text: str) -> dict:
    text = text.strip()
    if not text:
        raise ToolError("Nimic de ținut minte.")
    db = get_db()
    if db.one("SELECT id FROM facts WHERE topic = ? AND text = ?", (topic, text)):
        return {"message": "Știam deja."}
    db.insert("facts", {"topic": topic, "text": text})
    f = _topic_file(topic)
    if not f.exists():
        f.write_text(f"# {topic.capitalize()}\n\n", encoding="utf-8")
    with f.open("a", encoding="utf-8") as fh:
        fh.write(f"- {text} _({clock.today().isoformat()})_\n")
    return {"message": "Țin minte."}


@tool("memory_recall", "Caută în memorie (fapte, rezumate de conversații, jurnal pe scurt).",
      {"query": {"type": "string"}, "topic": {"type": "string"}})
def recall(query: str = "", topic: str | None = None) -> dict:
    db = get_db()
    words = [w for w in re.findall(r"\w{3,}", query.lower())]
    rows = db.all("SELECT topic, text, created_at FROM facts" + (" WHERE topic = ?" if topic else "") + " ORDER BY id DESC",
                  (topic,) if topic else ())
    if words:
        rows = [r for r in rows if any(w in r["text"].lower() for w in words)]
    # vault files edited by hand count too
    hits = []
    for f in sorted(assistant_dir().glob("Memorie/*.md")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("- ") and (not words or any(w in line.lower() for w in words)):
                if not any(r["text"] in line for r in rows):
                    hits.append({"topic": f.stem, "text": line[2:]})
    out = rows[:20] + hits[:10]
    return {"facts": out, "message": "\n".join(f"[{r['topic']}] {r['text']}" for r in out) or "Nu am nimic despre asta."}


@tool("memory_forget", "Uită un fapt (după text sau id).", {"text": {"type": "string"}, "id": {"type": "integer"}})
def forget(text: str = "", id: int | None = None) -> dict:
    db = get_db()
    text = text.strip()
    if id is not None:
        rows = db.all("SELECT * FROM facts WHERE id = ?", (id,))
    else:
        rows = db.all("SELECT * FROM facts WHERE plain(text) LIKE '%' || plain(?) || '%'", (text,)) if text else []
    if not rows:
        raise ToolError("Nu găsesc asta în memorie.")
    if len(rows) > 1 and not all(r["text"] == rows[0]["text"] for r in rows):  # "uită de sală" must not wipe half the memory
        raise ToolError("Se potrivesc mai multe. Care? " + "; ".join(f"#{r['id']} {r['text'][:80]}" for r in rows[:6]))
    for r in rows:
        db.run("DELETE FROM facts WHERE id = ?", (r["id"],))
        f = _topic_file(r["topic"])
        if f.exists():
            f.write_text("\n".join(ln for ln in f.read_text(encoding="utf-8").splitlines() if r["text"] not in ln) + "\n",
                         encoding="utf-8")
    return {"message": f"Am uitat {len(rows)} {'lucru' if len(rows) == 1 else 'lucruri'}."}


def profile_snippet(max_chars: int = 1200) -> str:
    """Short profile for the system prompt: newest facts from profil/preferinte only."""
    rows = get_db().all("SELECT text FROM facts WHERE topic IN ('profil','preferinte') ORDER BY id DESC LIMIT 25")
    s = "; ".join(r["text"] for r in rows)
    return s[:max_chars]


def save_conversation_summary(day: str, text: str) -> Path:
    p = assistant_dir() / "Conversatii"
    p.mkdir(exist_ok=True)
    f = p / f"{day}.md"
    f.write_text(f"---\ndate: {day}\ntype: conversatie\n---\n\n{text.strip()}\n", encoding="utf-8")
    return f


def messages_for_day(day: str) -> str:
    rows = get_db().all("SELECT ts, role, text FROM messages WHERE substr(ts,1,10) = ? ORDER BY id", (day,))
    return "\n".join(f"{r['ts'][11:16]} {'S' if r['role'] == 'user' else 'K'}: {r['text']}" for r in rows)


def recent_summaries(days: int = 3) -> str:
    p = assistant_dir() / "Conversatii"
    out = []
    for i in range(1, days + 1):
        f = p / f"{(clock.today() - timedelta(days=i)).isoformat()}.md"
        if f.exists():
            out.append(f.read_text(encoding="utf-8").split("---", 2)[-1].strip()[:400])
    return "\n".join(out)
