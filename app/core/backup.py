"""Daily backup: consistent SQLite copy (VACUUM INTO) + new photos, rotated. Optional extra target
(external disk or synced cloud folder) via BACKUP_DIR."""
from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings
from app.core.db import get_db

KEEP = 14


def run_backup(target: Path | None = None) -> Path:
    s = get_settings()
    root = Path(target or os.environ.get("BACKUP_DIR") or (s.data_dir / "backups"))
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
