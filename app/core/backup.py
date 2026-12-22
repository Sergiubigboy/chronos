"""Daily backup: consistent SQLite copy (VACUUM INTO) + new photos, rotated. Optional extra target
(external disk or synced cloud folder) via BACKUP_DIR."""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings
from app.core.db import get_db

KEEP = 14


def folder(target: Path | None = None) -> Path:
    s = get_settings()
    return Path(target or s.backup_dir or (s.data_dir / "backups"))


def existing() -> list[Path]:
    """Backups on disk, oldest first."""
    return sorted(folder().glob("kairo-*.db"))


def run_backup(target: Path | None = None) -> Path:
    s = get_settings()
    root = folder(target)
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = root / f"kairo-{stamp}.db"
    db = get_db()
    with db.lock:
        db.conn.execute("VACUUM INTO ?", (str(out),))
    photos = s.photos_dir
    if photos.exists():
        dest = root / "photos"
        for f in photos.rglob("*"):
            if f.is_file():
                d = dest / f.relative_to(photos)
                if not d.exists():
                    d.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, d)
    for old in sorted(root.glob("kairo-*.db"))[:-KEEP]:
        old.unlink()
    return out
