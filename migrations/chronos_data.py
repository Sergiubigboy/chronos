"""Import the old chronos_data folder (paznic_project) into Kairo.

    python -m migrations.chronos_data path/to/chronos_data.zip   # or an extracted folder

* Never writes to the source (a zip is extracted to a temp dir; a folder is only read).
* Backs up the current DB first.
* Idempotent: every row carries a deterministic `legacy_id`; reruns insert nothing new.
* Prints and saves a report (counts, money totals per account before/after).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from app.core.config import get_settings
from app.core.db import Database, get_db
from app.core.money import to_minor

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"}
TAG_TO_KIND = {"transfer": "transfer", "invest": "invest", "recover": "recover", "project": "project"}


# ── helpers ──────────────────────────────────────────────────────────

def _load(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        return default


def _f(v) -> float:
    if isinstance(v, str):
        v = v.strip().replace(" ", "")
        if v.count(",") == 1:
            v = v.replace(".", "").replace(",", ".")
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _day(v, fallback: str = "1970-01-01") -> str:
    s = str(v or "")[:10]
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return s
    except ValueError:
        return fallback


def _unique_ids(items: list[dict], prefix: str) -> list[tuple[str, dict]]:
    """Deterministic legacy ids; duplicate or missing ids get a stable suffix by position."""
    seen: Counter = Counter()
    out = []
    for i, it in enumerate(items):
        base = str(it.get("id") or f"{prefix}@{i}")
        seen[base] += 1
        lid = base if seen[base] == 1 else f"{base}#{seen[base]}"
        out.append((f"{prefix}:{lid}", it))
    return out


def find_root(path: Path) -> Path:
    """The folder that holds finance/, logs/ … (zip may wrap it in chronos_data/)."""
    markers = ("finance", "logs", "finance.json", "gym")
    for cand in [path, *sorted(p for p in path.rglob("*") if p.is_dir())]:
        if any((cand / m).exists() for m in markers):
            return cand
    return path


# ── source readers ───────────────────────────────────────────────────

def read_finance(root: Path) -> dict:
    fdir = root / "finance"
    data = {k: _load(fdir / f"{k}.json", []) for k in
            ("accounts", "transactions", "debts", "inventory_active", "inventory_sold", "sales", "investment_log")}
    data["projects"] = _load(fdir / "projects.json", [])
    if isinstance(data["projects"], dict):
        data["projects"] = data["projects"].get("projects", [])
    legacy = None
    for name in ("finance.json", "finance.json.bak"):
        if (root / name).exists():
            legacy = _load(root / name, None)
            break
    data["legacy"] = legacy if isinstance(legacy, dict) else None
    # merge the old single-file format: anything missing from the new files is imported
    if data["legacy"]:
        for key, target in (("accounts", "accounts"), ("transactions", "transactions"), ("debts", "debts"),
                            ("sales", "sales"), ("investment_log", "investment_log")):
            have = {str(x.get("id")) for x in data[target] if isinstance(x, dict)}
            extra = [x for x in data["legacy"].get(key, []) or [] if isinstance(x, dict) and str(x.get("id")) not in have]
            data.setdefault("legacy_added", {})[key] = len(extra)
            data[target] = data[target] + extra
        inv_have = {str(x.get("id")) for x in data["inventory_active"] + data["inventory_sold"]}
        inv_extra = [x for x in data["legacy"].get("inventory", []) or [] if str(x.get("id")) not in inv_have]
        data.setdefault("legacy_added", {})["inventory"] = len(inv_extra)
        for x in inv_extra:
            (data["inventory_sold"] if x.get("status") == "sold" else data["inventory_active"]).append(x)
    return data


def source_balances(fin: dict) -> dict[str, int]:
    bal: dict[str, int] = defaultdict(int)
    for tx in fin["transactions"]:
        if not isinstance(tx, dict):
            continue
        m = to_minor(abs(_f(tx.get("amount"))))
        bal[str(tx.get("account_id"))] += m if tx.get("type") == "in" else -m
    return dict(bal)


def read_journal(root: Path) -> list[tuple[str, dict]]:
    rows = []
    for f in sorted((root / "logs").glob("*.jsonl")):
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines()):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                obj = {"type": "unparsed", "raw": line}
            lid = "jr:" + hashlib.sha1(f"{f.name}:{n}:{line}".encode()).hexdigest()[:20]
            rows.append((lid, obj))
    return rows


# ── import ───────────────────────────────────────────────────────────

def _project_ids(db: Database) -> dict[str, int]:
    return {p["slug"]: p["id"] for p in db.all("SELECT id, slug FROM projects")}


def _guess_project(text: str, slugs: dict[str, int]) -> int | None:
    from app.modules.finance import infer_category
    _, p = infer_category(text)
    return slugs.get(p) if p else None


def import_finance(db: Database, fin: dict) -> dict:
    stats = Counter()
    slugs = _project_ids(db)
    acc_map: dict[str, int] = {}

    for lid, a in _unique_ids([a for a in fin["accounts"] if isinstance(a, dict)], "acc"):
        existing = db.one("SELECT id FROM accounts WHERE legacy_id = ?", (lid,))
        if existing:
            acc_map.setdefault(str(a.get("id")), existing["id"])
            continue
        name = str(a.get("name") or "Cont").strip() or "Cont"
        base, k = name, 2
        while db.one("SELECT id FROM accounts WHERE name = ?", (name,)):
            name = f"{base} ({k})"
            k += 1
        low = base.lower()
        kind = "revolut" if "revolut" in low else "cash" if "cash" in low or "numerar" in low else "card" if any(
            w in low for w in ("card", "bt", "bcr", "ing", "banca", "bank")) else "other"
        acc_map.setdefault(str(a.get("id")), db.insert("accounts", {
            "name": name, "kind": kind, "currency": "RON", "color": None,
            "legacy_id": lid, "legacy_json": json.dumps(a, ensure_ascii=False)}))
        stats["accounts"] += 1

    def account_for(old_id) -> int:
        key = str(old_id)
        if key not in acc_map:
            lid = f"acc:orphan:{key}"
            ex = db.one("SELECT id FROM accounts WHERE legacy_id = ?", (lid,))
            acc_map[key] = ex["id"] if ex else db.insert("accounts", {
                "name": f"Cont vechi {key}"[:60], "kind": "other", "legacy_id": lid,
                "legacy_json": json.dumps({"id": old_id, "note": "account missing in accounts.json"})})
        return acc_map[key]

    for lid, tx in _unique_ids([t for t in fin["transactions"] if isinstance(t, dict)], "tx"):
        if db.one("SELECT id FROM transactions WHERE legacy_id = ?", (lid,)):
            continue
        note = str(tx.get("note") or "")
        kind = TAG_TO_KIND.get(tx.get("tag") or "", "normal")
        proj = _guess_project(note, slugs)
        if kind == "project" and ":" in note:
            proj = _guess_project(note.split(":", 1)[0], slugs) or proj
        db.insert("transactions", {
            "account_id": account_for(tx.get("account_id")),
            "direction": "in" if tx.get("type") == "in" else "out",
            "amount_minor": to_minor(abs(_f(tx.get("amount")))),
            "currency": "RON", "kind": kind, "project_id": proj,
            "note": note, "date": _day(tx.get("date") or tx.get("created_at")),
            "transfer_ref": tx.get("transfer_ref"), "source": "migration",
            "created_at": str(tx.get("created_at") or "")[:19] or f"{_day(tx.get('date'))}T00:00:00",
            "legacy_id": lid, "legacy_json": json.dumps(tx, ensure_ascii=False)})
        stats["transactions"] += 1

    for lid, d in _unique_ids([d for d in fin["debts"] if isinstance(d, dict)], "debt"):
        if db.one("SELECT id FROM debts WHERE legacy_id = ?", (lid,)):
            continue
        db.insert("debts", {
            "person": str(d.get("name") or d.get("person") or "?"),
            "direction": "i_owe" if d.get("direction") == "i_owe" else "owed_to_me",
            "amount_minor": to_minor(abs(_f(d.get("amount")))), "reason": str(d.get("reason") or ""),
            "date": _day(d.get("date") or d.get("created_at")),
            "settled_at": (str(d.get("settled_at") or "")[:10] or _day(d.get("date"))) if d.get("settled") else None,
            "legacy_id": lid, "legacy_json": json.dumps(d, ensure_ascii=False)})
        stats["debts"] += 1

    item_map: dict[str, int] = {}
    inventory = [i for i in fin["inventory_active"] + fin["inventory_sold"] if isinstance(i, dict)]
    for lid, it in _unique_ids(inventory, "inv"):
        ex = db.one("SELECT id FROM items WHERE legacy_id = ?", (lid,))
        if ex:
            item_map.setdefault(str(it.get("id")), ex["id"])
            continue
        qty = int(it.get("quantity") or 1) or 1
        unit_cost = _f(it.get("unit_cost")) if it.get("unit_cost") is not None else _f(it.get("cost_basis")) / qty
        remaining = it.get("qty_remaining")
        remaining = int(remaining) if remaining is not None else (0 if it.get("status") == "sold" else qty)
        name = str(it.get("name") or "Produs")
        item_map.setdefault(str(it.get("id")), db.insert("items", {
            "name": name, "project_id": _guess_project(name + " " + str(it.get("category") or ""), slugs),
            "quantity": qty, "qty_remaining": remaining, "unit_cost_minor": to_minor(unit_cost),
            "estimated_value_minor": to_minor(_f(it.get("estimated_value")) or unit_cost),
            "date_bought": _day(it.get("date_bought") or it.get("created_at")), "note": str(it.get("note") or ""),
            "legacy_id": lid, "legacy_json": json.dumps(it, ensure_ascii=False)}))
        stats["items"] += 1

    sales = [s for s in fin["sales"] if isinstance(s, dict)]
    sold_with_sale = {str(s.get("inventory_id")) for s in sales}
    # old format: sold items without a sale record (paznic migrated these lazily)
    for it in inventory:
        if it.get("status") == "sold" and str(it.get("id")) not in sold_with_sale and it.get("sold_amount") is not None:
            qty = int(it.get("quantity") or 1) or 1
            total = _f(it.get("sold_amount"))
            cost = _f(it.get("unit_cost") if it.get("unit_cost") is not None else it.get("cost_basis"))
            sales.append({"id": f"derived_{it.get('id')}", "inventory_id": it.get("id"), "name": it.get("name"),
                          "qty": qty, "total": total, "cost_total": cost * qty, "profit": total - cost * qty,
                          "status": "settled", "date_sold": it.get("sold_at") or it.get("date_bought"),
                          "account_id": it.get("sold_to_account_id")})
    for lid, s in _unique_ids(sales, "sale"):
        if db.one("SELECT id FROM sales WHERE legacy_id = ?", (lid,)):
            continue
        qty = int(s.get("qty") or 1) or 1
        total = to_minor(_f(s.get("total")))
        cost = to_minor(_f(s.get("cost_total")))
        db.insert("sales", {
            "item_id": item_map.get(str(s.get("inventory_id"))), "name": str(s.get("name") or ""),
            "qty": qty, "unit_price_minor": to_minor(_f(s.get("unit_price"))) or total // qty, "total_minor": total,
            "fees_minor": 0, "cost_total_minor": cost,
            "profit_minor": to_minor(_f(s.get("profit"))) if s.get("profit") is not None else total - cost,
            "status": "pending" if s.get("status") == "pending" else "settled",
            "buyer": str(s.get("buyer") or ""), "date_sold": _day(s.get("date_sold")),
            "account_id": acc_map.get(str(s.get("account_id"))), "settled_at": _day(s.get("settled_at"), None) if s.get("settled_at") else None,
            "note": str(s.get("note") or ""), "legacy_id": lid, "legacy_json": json.dumps(s, ensure_ascii=False)})
        stats["sales"] += 1

    for src_key in ("investment_log", "projects"):
        for lid, rec in _unique_ids([r for r in fin.get(src_key, []) if isinstance(r, dict)], src_key):
            if db.insert("legacy_records", {"source": f"finance/{src_key}", "legacy_id": lid,
                                            "json": json.dumps(rec, ensure_ascii=False)}, or_ignore=True):
                stats[src_key] += 1
    return dict(stats)


def _journal_row(obj: dict) -> dict | None:
    t = obj.get("type")
    ts = str(obj.get("timestamp") or "")
    day = obj.get("logical_date")
    if not day and ts:
        try:
            day = (datetime.fromisoformat(ts) - timedelta(hours=5)).date().isoformat()
        except ValueError:
            day = None
    if t == "daily_entry":
        return {"kind": "entry", "day": _day(day), "ts": ts or f"{_day(day)}T12:00:00",
                "text": str(obj.get("raw_text") or obj.get("text") or ""), "source": str(obj.get("source") or "voice")}
    if t == "daily_summary":
        a = obj.get("analysis") or {}
        text = a.get("short_summary") or a.get("summary") or a.get("psychologist_feedback") or ""
        return {"kind": "summary", "day": _day(day), "ts": ts or f"{_day(day)}T23:00:00", "text": str(text),
                "analysis_json": json.dumps(a, ensure_ascii=False), "source": "migration"}
    if t in ("period_entry", "period_summary"):
        a = obj.get("analysis") or {}
        text = obj.get("raw_text") or a.get("short_summary") or a.get("summary") or ""
        return {"kind": "period" if t == "period_entry" else "period_summary",
                "day": _day(obj.get("period_to") or day), "ts": ts or f"{_day(day)}T12:00:00", "text": str(text),
                "period_from": obj.get("period_from"), "period_to": obj.get("period_to"),
                "analysis_json": json.dumps(a, ensure_ascii=False) if a else None, "source": str(obj.get("source") or "web")}
    return None


def import_journal(db: Database, root: Path, photos_dest: Path) -> dict:
    stats = Counter()
    for lid, obj in read_journal(root):
        row = _journal_row(obj) if isinstance(obj, dict) else None
        if row is None:
            if db.insert("legacy_records", {"source": "logs", "legacy_id": lid,
                                            "json": json.dumps(obj, ensure_ascii=False)}, or_ignore=True):
                stats["other_log_lines"] += 1
            continue
        if db.one("SELECT id FROM journal_entries WHERE legacy_id = ?", (lid,)):
            continue
        row.update({"legacy_id": lid, "legacy_json": json.dumps(obj, ensure_ascii=False)})
        db.insert("journal_entries", row)
        stats[f"journal_{row['kind']}"] += 1

    src = root / "journal_photos"
    photos_dest.mkdir(parents=True, exist_ok=True)
    if src.exists():
        for f in sorted(src.iterdir()):
            if not f.is_file() or f.suffix.lower() not in IMAGE_EXT:
                continue
            dest = photos_dest / f.name
            if not dest.exists():
                shutil.copy2(f, dest)
            day = _day(f.name.split("_", 1)[0], None) or datetime.fromtimestamp(f.stat().st_mtime).date().isoformat()
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            if db.insert("journal_photos", {"day": day, "filename": f.name, "sha256": sha}, or_ignore=True):
                stats["photos"] += 1
    return dict(stats)


def import_health(db: Database, root: Path) -> dict:
    stats = Counter()
    weights = _load(root / "gym" / "weight_log.json", [])
    if isinstance(weights, dict):
        weights = weights.get("entries", [])
    for w in weights if isinstance(weights, list) else []:
        kg = _f(w.get("weight") or w.get("kg"))
        if not kg:
            continue
        if db.insert("weights", {"date": _day(w.get("date")), "grams": int(round(kg * 1000)),
                                 "note": str(w.get("note") or ""), "legacy_json": json.dumps(w, ensure_ascii=False)},
                     or_ignore=True):
            stats["weights"] += 1
    meas = _load(root / "gym" / "measurements.json", {})
    entries = meas.get("entries", []) if isinstance(meas, dict) else meas if isinstance(meas, list) else []
    for m in entries:
        data = {k: v for k, v in m.items() if k != "date" and v not in (None, "")}
        if db.insert("measurements", {"date": _day(m.get("date")), "data_json": json.dumps(data, ensure_ascii=False)},
                     or_ignore=True):
            stats["measurements"] += 1
    profile = _load(root / "gym" / "profile.json", None)
    if profile:
        db.kv_set("health.legacy_profile", profile)
    return dict(stats)


def import_config(db: Database, root: Path, config_dest: Path) -> dict:
    stats = {}
    config_dest.mkdir(parents=True, exist_ok=True)
    bus = root / "transport" / "bus_config.json"
    if bus.exists():
        shutil.copy2(bus, config_dest / "bus_config.json")
        db.kv_set("transit.legacy_config", _load(bus, {}))
        stats["bus_config"] = 1
    scenes = _load(root / "scenes.json", None)
    if scenes:
        db.kv_set("home.legacy_scenes", scenes)
        stats["scenes"] = len(scenes) if isinstance(scenes, list) else len(scenes.get("scenes", [])) if isinstance(scenes, dict) else 1
    gtfs = root / "transport" / "gtfs.zip"
    gtfs_dest = config_dest.parent / "transit" / "gtfs.zip"
    if gtfs.exists() and not gtfs_dest.exists():
        gtfs_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(gtfs, gtfs_dest)
        stats["gtfs"] = 1
    for name in ("automations.json", "automation.json", "automations"):
        if (root / name).exists():
            stats["automations_archived"] = 1
            autos = _load(root / name, {}) if name.endswith(".json") else {}
            names = [a.get("name") for a in _items(autos, "automations") if a.get("name")]
            db.kv_set("routines.legacy_automations", names)
    return stats


ARCHIVE_README = """# Arhiva chronos_data

Copie neatinsă a folderului `chronos_data` din proiectul vechi (paznic_project), făcută de
`migrations/chronos_data.py` la {when}.

Ce a fost migrat în baza nouă (data/kairo.db) și unde:

| Sursă | Unde a ajuns |
|---|---|
| finance/*.json, finance.json | tabelele accounts, transactions, debts, items, sales; investment_log și projects.json în legacy_records |
| logs/*.jsonl | journal_entries (intrări, rezumate, perioade); alte linii în legacy_records |
| journal_photos/ | data/photos/journal (copiate, nu mutate) |
| gym/weight_log.json, measurements.json, profile.json | weights, measurements, kv health.legacy_profile |
| transport/bus_config.json | data/config/bus_config.json |
| scenes.json | kv home.legacy_scenes |

Restul (targets, reminders, daily_tasks, maintenance, electronics, theme, logs de sistem,
chromadb etc.) nu are încă un loc nou și stă aici exact cum era. Fișierele de aici nu sunt
citite de aplicație.

Fișiere în arhivă:

{listing}
"""


# photos are imported separately; old secrets and the vector index are not worth keeping
SKIP_ARCHIVE = {"journal_photos", ".flask_secret", ".spotify_token_cache", "vector_db"}


def archive_rest(root: Path, dest: Path) -> int:
    target = dest / "chronos_data"
    n = 0
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root)
        if f.is_dir() or rel.parts[0] in SKIP_ARCHIVE or rel.name in SKIP_ARCHIVE:
            continue
        out = target / rel
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, out)
            n += 1
    top = sorted({p.relative_to(target).parts[0] for p in target.rglob("*")}) if target.exists() else []
    (dest / "README.md").write_text(ARCHIVE_README.format(
        when=datetime.now().strftime("%Y-%m-%d %H:%M"), listing="\n".join(f"- `{t}`" for t in top)), encoding="utf-8")
    return n


def _items(data, key: str) -> list[dict]:
    """Old files are either {key: [...]} or a bare list."""
    if isinstance(data, dict):
        data = data.get(key, [])
    return [x for x in (data or []) if isinstance(x, dict)]


def legacy_facts(root: Path) -> list[tuple[str, str]]:
    """Stable things the old app knew about Sergiu, as (topic, text) for the memory."""
    out: list[tuple[str, str]] = []
    prof = _load(root / "user_profile.json", {})
    prof = prof if isinstance(prof, dict) else {}
    if prof.get("rezumat"):
        out.append(("profil", str(prof["rezumat"]).strip()))
    for p in prof.get("preocupari") or []:
        out.append(("profil", f"Îl preocupă: {p}"))
    for g in _items(_load(root / "targets.json", {}), "goals"):
        when = f" (termen {g['deadline']})" if g.get("deadline") else ""
        out.append(("proiecte", f"Obiectiv: {g.get('title', '').strip()}{when}. {g.get('description', '').strip()}".strip()))
    for r in _items(_load(root / "reminders.json", {}), "reminders"):
        if not r.get("checked"):
            out.append(("altele", f"De făcut (din aplicația veche): {r.get('title', '').strip()}"))
    for t in _items(_load(root / "daily_tasks.json", {}), "tasks"):
        out.append(("preferinte", f"Obicei zilnic urmărit: {t.get('name', '').strip()}"))
    for it in _items(_load(root / "maintenance.json", {}), "items"):
        for t in it.get("tasks", []):
            out.append(("altele", f"Mentenanță {it.get('name', '').strip()}: {t.get('name', '').strip()} la {t.get('interval_days')} zile "
                                  f"(ultima dată {t.get('last_done') or '?'})"))
    for pr in _items(_load(root / "electronics_data.json", {}), "projects"):
        desc = (pr.get("description") or "").strip()
        out.append(("proiecte", f"Proiect electronică: {pr.get('name', '').strip()} ({pr.get('status', '')}){': ' + desc[:300] if desc else ''}"))
    music = _load(root / "music_taste.json", {})
    music = music if isinstance(music, dict) else {}
    recent = [f"{m.get('artist')} – {m.get('track')}" for m in music.get("recent", [])[-8:] if m.get("track")]
    if recent:
        out.append(("preferinte", "Muzică ascultată recent: " + "; ".join(recent)))
    for n in music.get("notes", []) or []:
        out.append(("preferinte", f"Muzică: {n}"))
    return [(t, x) for t, x in out if x and len(x) > 3]


def import_memory(db: Database, root: Path) -> dict:
    n = 0
    for topic, text in legacy_facts(root):
        if not db.one("SELECT id FROM facts WHERE topic = ? AND text = ?", (topic, text)):
            db.insert("facts", {"topic": topic, "text": text})
            n += 1
    return {"memory_facts": n}


def export_memory_vault(db: Database) -> None:
    """Mirror the imported facts into the Obsidian memory files (best effort)."""
    from app.modules.memory import _topic_file
    for topic in {r["topic"] for r in db.all("SELECT DISTINCT topic FROM facts")}:
        f = _topic_file(topic)
        existing = f.read_text(encoding="utf-8") if f.exists() else f"# {topic.capitalize()}\n\n"
        new = [r["text"] for r in db.all("SELECT text FROM facts WHERE topic = ? ORDER BY id", (topic,))
               if f"- {r['text']}" not in existing]
        if new:
            f.write_text(existing + "".join(f"- {t}\n" for t in new), encoding="utf-8")


# ── report ───────────────────────────────────────────────────────────

def build_report(db: Database, fin: dict, journal_src: list, stats: dict) -> dict:
    src_bal = source_balances(fin)
    rows = []
    ok = True
    for acc in db.all("SELECT id, name, legacy_json FROM accounts WHERE legacy_id IS NOT NULL"):
        old_id = str(json.loads(acc["legacy_json"]).get("id")) if acc["legacy_json"] else None
        before = src_bal.get(old_id, 0)
        after = db.scalar("SELECT COALESCE(SUM(CASE direction WHEN 'in' THEN amount_minor ELSE -amount_minor END),0) "
                          "FROM transactions WHERE account_id = ? AND legacy_id IS NOT NULL", (acc["id"],)) or 0
        ok &= before == after
        rows.append({"account": acc["name"], "before_minor": before, "after_minor": after, "match": before == after})
    src_tx = len([t for t in fin["transactions"] if isinstance(t, dict)])
    db_tx = db.scalar("SELECT COUNT(*) FROM transactions WHERE legacy_id LIKE 'tx:%'")
    src_total = sum(src_bal.values())
    db_total = db.scalar("SELECT COALESCE(SUM(CASE direction WHEN 'in' THEN amount_minor ELSE -amount_minor END),0) "
                         "FROM transactions WHERE legacy_id LIKE 'tx:%'") or 0
    src_j = sum(1 for _, o in journal_src if isinstance(o, dict) and _journal_row(o))
    db_j = db.scalar("SELECT COUNT(*) FROM journal_entries WHERE legacy_id LIKE 'jr:%'")
    ok &= src_tx == db_tx and src_total == db_total and src_j == db_j
    return {"ok": bool(ok), "accounts": rows, "transactions": {"source": src_tx, "db": db_tx},
            "total_minor": {"source": src_total, "db": db_total}, "journal": {"source": src_j, "db": db_j},
            "inserted_this_run": stats, "legacy_added_from_finance_json": fin.get("legacy_added", {})}


def report_markdown(r: dict) -> str:
    def lei(m):
        return f"{m / 100:,.2f}".replace(",", " ")
    lines = [f"# Raport migrare chronos_data – {datetime.now():%Y-%m-%d %H:%M}", "",
             f"**Rezultat: {'OK, totul se potrivește' if r['ok'] else 'ATENȚIE: diferențe'}**", "",
             "| Cont | Sold sursă | Sold Kairo | |", "|---|---:|---:|---|"]
    for a in r["accounts"]:
        lines.append(f"| {a['account']} | {lei(a['before_minor'])} | {lei(a['after_minor'])} | {'✓' if a['match'] else '✗'} |")
    lines += ["", f"Tranzacții: sursă {r['transactions']['source']}, Kairo {r['transactions']['db']}",
              f"Total net: sursă {lei(r['total_minor']['source'])} lei, Kairo {lei(r['total_minor']['db'])} lei",
              f"Jurnal: sursă {r['journal']['source']} înregistrări, Kairo {r['journal']['db']}", "",
              "Inserate la rularea asta: " + (", ".join(f"{k} {v}" for k, v in sorted(r["inserted_this_run"].items()) if v) or "nimic (deja migrat)")]
    if any(r["legacy_added_from_finance_json"].values()):
        lines.append("Importate din finance.json vechi (lipseau din finance/): " +
                     ", ".join(f"{k} {v}" for k, v in r["legacy_added_from_finance_json"].items() if v))
    lines.append("")
    lines.append("**Ce nu se mută automat:** automatizările vechi"
                 + (f" ({', '.join(r['legacy_automations'])})" if r.get("legacy_automations") else "")
                 + " se refac vorbind cu Kairo, de ex. „fă-mi trezirea la 6:30 în zilele de școală”. "
                 "Fișierele originale sunt în `data/archive/chronos_data/`.")
    return "\n".join(lines) + "\n"


# ── entry point ──────────────────────────────────────────────────────

def run(source: str | Path, db: Database | None = None, data_dir: Path | None = None, quiet: bool = False) -> dict:
    s = get_settings()
    data_dir = Path(data_dir or s.data_dir)
    db = db or get_db()
    source = Path(source)
    tmp = None
    if source.suffix == ".zip":
        tmp = tempfile.TemporaryDirectory()
        with zipfile.ZipFile(source) as z:
            z.extractall(tmp.name)
        root = find_root(Path(tmp.name))
    else:
        root = find_root(source)
    try:
        backups = data_dir / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        if db.path != ":memory:" and Path(db.path).exists():
            target = backups / f"pre-migration-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
            with db.lock:
                db.conn.execute("VACUUM INTO ?", (str(target),))

        fin = read_finance(root)
        journal_src = read_journal(root)
        stats: dict = {}
        with db.tx():
            stats.update(import_finance(db, fin))
            stats.update(import_journal(db, root, data_dir / "photos" / "journal"))
            stats.update(import_health(db, root))
            stats.update(import_config(db, root, data_dir / "config"))
            stats.update(import_memory(db, root))
        stats["archived_files"] = archive_rest(root, data_dir / "archive")
        report = build_report(db, fin, journal_src, stats)
        report["legacy_automations"] = db.kv_get("routines.legacy_automations", []) or []
        md = report_markdown(report)
        (data_dir / "migration_report.md").write_text(md, encoding="utf-8")
        if not quiet:
            print(md)
        try:
            from app.modules.journal import export_day
            for r in db.all("SELECT DISTINCT day FROM journal_entries WHERE legacy_id IS NOT NULL"):
                export_day(r["day"])
            export_memory_vault(db)
        except Exception as e:  # vault export is best-effort
            print("vault export:", e, file=sys.stderr)
        return report
    finally:
        if tmp:
            tmp.cleanup()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    rep = run(sys.argv[1])
    sys.exit(0 if rep["ok"] else 1)
