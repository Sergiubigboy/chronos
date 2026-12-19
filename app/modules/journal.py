"""Journal: several entries per (logical) day, photos, search, "one year ago", vault export."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_db
from app.core.tools import ToolContext, ToolError, tool

WEEKDAYS = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]
MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august",
          "septembrie", "octombrie", "noiembrie", "decembrie"]


def ro_date(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]} {d.year}"


def photos_dir() -> Path:
    p = get_settings().photos_dir / "journal"
    p.mkdir(parents=True, exist_ok=True)
    return p


@tool("journal_add", "Adaugă o intrare în jurnal (o zi poate avea mai multe).",
      {"text": {"type": "string"}, "day": {"type": "string", "description": "YYYY-MM-DD; implicit ziua logică curentă (ziua se termină la 05:00)"}},
      required=["text"], fast=True)
async def add_entry(text: str, day: str | None = None, ctx: ToolContext | None = None) -> dict:
    text = (text or "").strip()
    if not text:
        raise ToolError("Intrarea e goală.")
    db = get_db()
    d = day or clock.logical_day().isoformat()
    date.fromisoformat(d)
    eid = db.insert("journal_entries", {"day": d, "ts": clock.iso(clock.now()), "kind": "entry", "text": text,
                                        "source": ctx.channel if ctx else "web"})
    export_day(d)
    n = db.scalar("SELECT COUNT(*) FROM journal_entries WHERE day = ? AND kind = 'entry'", (d,))
    out = {"message": f"Am scris în jurnal ({n} {'intrare' if n == 1 else 'intrări'} pe {d}).", "id": eid, "day": d}
    if not ctx or ctx.channel not in ("agent", "migration"):
        # Kairo reads it and fills in what it can (things done, promises for the next days)
        from app.agent import observe
        from app.agent.brain import brain
        if brain.backend is None:
            out["noted"] = await observe.journal_entry(text, d)
        else:
            observe.schedule(text, d)
            out["noted"] = "Kairo citește și notează ce reiese."
    return out


@tool("journal_edit", "Modifică textul unei intrări.", {"id": {"type": "integer"}, "text": {"type": "string"}},
      required=["id", "text"])
def edit_entry(id: int, text: str) -> dict:
    db = get_db()
    e = db.one("SELECT * FROM journal_entries WHERE id = ?", (id,))
    if not e:
        raise ToolError("Nu găsesc intrarea.")
    db.update("journal_entries", id, {"text": text})
    export_day(e["day"])
    return {"message": "Am modificat intrarea."}


@tool("journal_delete", "Șterge o intrare din jurnal.", {"id": {"type": "integer"}}, required=["id"])
def delete_entry(id: int) -> dict:
    db = get_db()
    e = db.one("SELECT * FROM journal_entries WHERE id = ?", (id,))
    if not e:
        raise ToolError("Nu găsesc intrarea.")
    db.run("DELETE FROM journal_entries WHERE id = ?", (id,))
    export_day(e["day"])
    return {"message": "Am șters intrarea."}


def _entry_out(e: dict) -> dict:
    e = dict(e)
    e.pop("legacy_json", None)
    if e.get("analysis_json"):
        try:
            e["analysis"] = json.loads(e["analysis_json"])
        except ValueError:
            e["analysis"] = None
    e.pop("analysis_json", None)
    return e


@tool("journal_day", "Citește jurnalul unei zile.", {"day": {"type": "string"}}, required=["day"])
def get_day(day: str) -> dict:
    db = get_db()
    entries = [_entry_out(e) for e in db.all(
        "SELECT * FROM journal_entries WHERE day = ? ORDER BY CASE kind WHEN 'summary' THEN 1 ELSE 0 END, ts", (day,))]
    photos = db.all("SELECT id, filename, caption FROM journal_photos WHERE day = ? ORDER BY id", (day,))
    text = "\n".join(f"- {e['text']}" for e in entries if e["kind"] in ("entry", "period")) or "Nimic scris."
    return {"day": day, "label": ro_date(date.fromisoformat(day)), "entries": entries, "photos": photos, "message": text}


@tool("journal_days", "Lista zilelor cu jurnal (cele mai recente întâi).",
      {"limit": {"type": "integer"}, "before": {"type": "string"}})
def list_days(limit: int = 30, before: str | None = None) -> dict:
    db = get_db()
    rows = db.all("""SELECT day, COUNT(*) FILTER (WHERE kind IN ('entry','period')) AS entries,
                            MAX(CASE WHEN kind = 'summary' THEN 1 ELSE 0 END) AS has_summary,
                            (SELECT text FROM journal_entries j2 WHERE j2.day = j.day AND kind IN ('entry','period') ORDER BY ts LIMIT 1) AS first_text
                     FROM journal_entries j WHERE day < ? GROUP BY day ORDER BY day DESC LIMIT ?""",
                  (before or "9999-12-31", limit))
    pcount = {r["day"]: r["n"] for r in db.all("SELECT day, COUNT(*) n FROM journal_photos GROUP BY day")}
    for r in rows:
        r["photos"] = pcount.get(r["day"], 0)
        r["label"] = ro_date(date.fromisoformat(r["day"]))
    return {"days": rows, "message": f"{len(rows)} zile."}


@tool("journal_search", "Caută în jurnal după cuvinte.", {"query": {"type": "string"}, "limit": {"type": "integer"}},
      required=["query"])
def search(query: str, limit: int = 30) -> dict:
    db = get_db()
    q = " ".join(f'"{w}"*' for w in query.replace('"', " ").split() if w)
    try:
        rows = db.all("""SELECT j.id, j.day, j.kind, snippet(journal_fts, 0, '[', ']', '…', 12) AS snippet
                         FROM journal_fts JOIN journal_entries j ON j.id = journal_fts.rowid
                         WHERE journal_fts MATCH ? ORDER BY j.day DESC LIMIT ?""", (q, limit))
    except Exception:
        rows = db.all("SELECT id, day, kind, substr(text, 1, 160) AS snippet FROM journal_entries WHERE text LIKE ? "
                      "ORDER BY day DESC LIMIT ?", (f"%{query}%", limit))
    return {"results": rows, "message": f"{len(rows)} rezultate pentru „{query}”."}


@tool("journal_on_this_day", "Ce ai scris în aceeași zi acum un an (și mai demult).", {"day": {"type": "string"}}, fast=True)
def on_this_day(day: str | None = None) -> dict:
    d = date.fromisoformat(day) if day else clock.logical_day()
    db = get_db()
    out = []
    for years in range(1, 6):
        try:
            past = d.replace(year=d.year - years)
        except ValueError:
            past = d.replace(year=d.year - years, day=28)
        rows = db.all("SELECT id, text, kind FROM journal_entries WHERE day = ? AND kind IN ('entry','period') ORDER BY ts",
                      (past.isoformat(),))
        if rows:
            out.append({"day": past.isoformat(), "years_ago": years, "entries": rows})
    if not out:
        return {"memories": [], "message": "Nimic scris în ziua asta în anii trecuți."}
    first = out[0]
    return {"memories": out, "message": f"Acum {first['years_ago']} {'an' if first['years_ago'] == 1 else 'ani'}: "
                                        + " / ".join(e["text"][:200] for e in first["entries"])}


def add_photo(data: bytes, ext: str, day: str | None = None, caption: str = "") -> dict:
    d = day or clock.logical_day().isoformat()
    h = hashlib.sha256(data).hexdigest()
    db = get_db()
    existing = db.one("SELECT * FROM journal_photos WHERE sha256 = ?", (h,))
    if existing:
        return {"message": "Poza era deja în jurnal.", "id": existing["id"], "filename": existing["filename"]}
    ext = (ext or "jpg").lower().lstrip(".")
    if ext not in ("jpg", "jpeg", "png", "webp", "heic", "gif"):
        raise ToolError("Format de poză nesuportat.")
    name = f"{d}_{h[:10]}.{ext}"
    (photos_dir() / name).write_bytes(data)
    pid = db.insert("journal_photos", {"day": d, "filename": name, "caption": caption, "sha256": h})
    export_day(d)
    return {"message": "Am pus poza în jurnal.", "id": pid, "filename": name}


@tool("journal_week_material", "Textul brut al ultimelor 7 zile din jurnal, pentru un rezumat.",
      {"end_day": {"type": "string"}})
def week_material(end_day: str | None = None) -> dict:
    end = date.fromisoformat(end_day) if end_day else clock.logical_day()
    start = end - timedelta(days=6)
    rows = get_db().all("SELECT day, text FROM journal_entries WHERE day BETWEEN ? AND ? AND kind IN ('entry','period') "
                        "ORDER BY day, ts", (start.isoformat(), end.isoformat()))
    text = "\n".join(f"[{r['day']}] {r['text']}" for r in rows)
    return {"start": start.isoformat(), "end": end.isoformat(), "days_written": len({r['day'] for r in rows}),
            "message": text or "Nimic scris săptămâna asta."}


@tool("journal_save_summary", "Salvează rezumatul scris de AI pentru o zi sau o săptămână.",
      {"day": {"type": "string"}, "text": {"type": "string"}, "kind": {"type": "string", "enum": ["summary", "period_summary"]}},
      required=["day", "text"])
def save_summary(day: str, text: str, kind: str = "summary") -> dict:
    db = get_db()
    db.run("DELETE FROM journal_entries WHERE day = ? AND kind = ? AND legacy_id IS NULL", (day, kind))
    db.insert("journal_entries", {"day": day, "ts": clock.iso(clock.now()), "kind": kind, "text": text, "source": "agent"})
    export_day(day)
    return {"message": "Am salvat rezumatul."}


def stats() -> dict:
    db = get_db()
    total = db.scalar("SELECT COUNT(*) FROM journal_entries WHERE kind IN ('entry','period')")
    days = db.scalar("SELECT COUNT(DISTINCT day) FROM journal_entries")
    # current streak of written days
    streak, d = 0, clock.logical_day()
    written = {r["day"] for r in db.all("SELECT DISTINCT day FROM journal_entries WHERE day >= ?",
                                        ((d - timedelta(days=400)).isoformat(),))}
    if d.isoformat() not in written:
        d -= timedelta(days=1)
    while d.isoformat() in written:
        streak += 1
        d -= timedelta(days=1)
    return {"entries": total, "days": days, "streak": streak, "photos": db.scalar("SELECT COUNT(*) FROM journal_photos")}


def export_day(day: str) -> Path | None:
    """Write Assistant/Jurnal/YYYY-MM-DD.md in the vault (overwrites; DB is the source of truth)."""
    try:
        db = get_db()
        entries = db.all("SELECT * FROM journal_entries WHERE day = ? ORDER BY CASE kind WHEN 'summary' THEN 1 ELSE 0 END, ts", (day,))
        photos = db.all("SELECT filename, caption FROM journal_photos WHERE day = ?", (day,))
        folder = get_settings().vault / "Assistant" / "Jurnal"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{day}.md"
        if not entries and not photos:
            if path.exists():
                path.unlink()
            return None
        d = date.fromisoformat(day)
        lines = ["---", f"date: {day}", "type: jurnal", "---", "", f"# {ro_date(d)}", ""]
        for e in entries:
            if e["kind"] in ("entry", "period"):
                t = datetime.fromisoformat(e["ts"]).strftime("%H:%M") if e["ts"] else ""
                head = f"**{t}**" if t else ""
                if e["kind"] == "period":
                    head = f"**Perioada {e['period_from']} – {e['period_to']}**"
                lines += [head, "", e["text"], ""]
        for e in entries:
            if e["kind"] in ("summary", "period_summary") and e["text"]:
                lines += ["## Rezumat", "", e["text"], ""]
        if photos:
            lines += ["## Poze", ""]
            lines += [f"![[{p['filename']}]]" + (f" {p['caption']}" if p["caption"] else "") for p in photos]
        path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        return path
    except OSError:
        return None
