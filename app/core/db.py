"""SQLite access: one shared connection (WAL), a lock, numbered SQL migrations."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.core.config import ROOT, get_settings

MIGRATIONS_DIR = ROOT / "migrations" / "sql"


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")
        from app.core.when import ascii_
        self.conn.create_function("plain", 1, ascii_, deterministic=True)  # search "benzina", find "benzină"
        self.lock = threading.RLock()
        self._in_tx = 0

    # ── queries ──────────────────────────────────────────────────────
    def all(self, sql: str, params: Any = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def one(self, sql: str, params: Any = ()) -> dict | None:
        with self.lock:
            row = self.conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def scalar(self, sql: str, params: Any = ()) -> Any:
        with self.lock:
            row = self.conn.execute(sql, params).fetchone()
            return row[0] if row else None

    def run(self, sql: str, params: Any = ()) -> int:
        """Execute a write; returns lastrowid."""
        with self.lock:
            cur = self.conn.execute(sql, params)
            return cur.lastrowid

    def insert(self, table: str, row: dict, or_ignore: bool = False) -> int:
        cols = ", ".join(row)
        qs = ", ".join("?" for _ in row)
        verb = "INSERT OR IGNORE" if or_ignore else "INSERT"
        with self.lock:
            cur = self.conn.execute(f"{verb} INTO {table} ({cols}) VALUES ({qs})", tuple(row.values()))
            return cur.lastrowid if cur.rowcount > 0 else 0

    def update(self, table: str, id_: int, changes: dict) -> None:
        if not changes:
            return
        sets = ", ".join(f"{k} = ?" for k in changes)
        self.run(f"UPDATE {table} SET {sets} WHERE id = ?", (*changes.values(), id_))

    @contextmanager
    def tx(self) -> Iterator["Database"]:
        with self.lock:
            outer = self._in_tx == 0
            if outer:
                self.conn.execute("BEGIN IMMEDIATE")
            self._in_tx += 1
            try:
                yield self
            except BaseException:
                self._in_tx -= 1
                if outer:
                    self.conn.execute("ROLLBACK")
                raise
            else:
                self._in_tx -= 1
                if outer:
                    self.conn.execute("COMMIT")

    # ── kv ───────────────────────────────────────────────────────────
    def kv_get(self, key: str, default: Any = None) -> Any:
        v = self.scalar("SELECT value FROM kv WHERE key = ?", (key,))
        return json.loads(v) if v is not None else default

    def kv_set(self, key: str, value: Any) -> None:
        self.run(
            "INSERT INTO kv(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    # ── migrations ───────────────────────────────────────────────────
    def migrate(self) -> list[str]:
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS schema_version (name TEXT PRIMARY KEY, applied_at TEXT)")
            done = {r[0] for r in self.conn.execute("SELECT name FROM schema_version")}
            applied = []
            for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if f.name in done:
                    continue
                # the version row is part of the same transaction: a file is applied and recorded, or neither
                try:
                    self.conn.executescript("BEGIN;\n" + f.read_text(encoding="utf-8") +
                                            f"\nINSERT INTO schema_version VALUES ('{f.name}', datetime('now'));\nCOMMIT;")
                except sqlite3.Error:
                    if self.conn.in_transaction:
                        self.conn.execute("ROLLBACK")
                    raise
                applied.append(f.name)
            return applied

    def close(self) -> None:
        self.conn.close()


_db: Database | None = None


def get_db() -> Database:
    global _db
    if _db is None:
        _db = Database(get_settings().db_path)
        _db.migrate()
    return _db


def set_db(db: Database | None) -> None:
    """Tests swap in a temporary database."""
    global _db
    _db = db
