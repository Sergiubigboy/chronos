import os
from datetime import datetime
from pathlib import Path

import pytest

os.environ.setdefault("BRAIN_ENABLED", "false")


@pytest.fixture(autouse=True)
def fresh_env(tmp_path, monkeypatch):
    """Every test gets its own data dir + database and a frozen clock."""
    from app.core import clock
    from app.core.config import reset_settings
    from app.core.db import Database, set_db

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    s = reset_settings(data_dir=tmp_path / "data", brain_enabled=False, telegram_bot_token="", wled_url="", ha_url="")
    s.data_dir.mkdir(parents=True, exist_ok=True)
    db = Database(s.db_path)
    db.migrate()
    set_db(db)
    clock.freeze(datetime(2026, 12, 17, 10, 0, 0))
    yield db
    clock.freeze(None)
    set_db(None)
    db.close()


@pytest.fixture
def fixture_data(tmp_path) -> Path:
    from tests.fixtures.make_chronos_data import make
    return make(tmp_path / "src")
