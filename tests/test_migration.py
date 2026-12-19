import json
import zipfile

from migrations import chronos_data


def _balances(db):
    return {r["name"]: r["b"] for r in db.all(
        "SELECT a.name, COALESCE(SUM(CASE t.direction WHEN 'in' THEN t.amount_minor ELSE -t.amount_minor END),0) b "
        "FROM accounts a LEFT JOIN transactions t ON t.account_id = a.id AND t.deleted_at IS NULL GROUP BY a.id")}


def test_migration_matches_source_totals(fresh_env, fixture_data, tmp_path):
    db = fresh_env
    before = {p: p.read_bytes() for p in fixture_data.rglob("*") if p.is_file()}
    rep = chronos_data.run(fixture_data, db=db, data_dir=tmp_path / "data", quiet=True)
    assert rep["ok"], rep
    # hand-computed from the fixture (independent oracle)
    b = _balances(db)
    assert b["Cash"] == 28220          # 500 − 45.50 − 12.30 − 153 − 7 (only in finance.json)
    assert b["Card BT"] == 198011
    assert b["Revolut"] == 39000
    assert b["Cont vechi acc_old"] == 5000
    assert rep["total_minor"]["source"] == rep["total_minor"]["db"] == 270231
    assert rep["transactions"] == {"source": 12, "db": 12}
    # journal: 4 entries in Nov + 1 a year ago; junk lines kept in legacy_records
    assert rep["journal"] == {"source": 5, "db": 5}
    assert db.scalar("SELECT COUNT(*) FROM legacy_records WHERE source='logs'") == 2
    assert db.scalar("SELECT COUNT(*) FROM journal_entries WHERE day='2026-11-03' AND kind='entry'") == 2
    assert db.scalar("SELECT COUNT(*) FROM journal_entries WHERE day='2025-12-17'") == 1  # 22:00 minus the 05:00 cutoff stays on the 17th
    # source untouched
    after = {p: p.read_bytes() for p in fixture_data.rglob("*") if p.is_file()}
    assert before == after


def test_migration_is_idempotent(fresh_env, fixture_data, tmp_path):
    db = fresh_env
    chronos_data.run(fixture_data, db=db, data_dir=tmp_path / "data", quiet=True)
    counts = {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in
              ("accounts", "transactions", "debts", "items", "sales", "journal_entries", "journal_photos", "weights", "legacy_records")}
    rep2 = chronos_data.run(fixture_data, db=db, data_dir=tmp_path / "data", quiet=True)
    counts2 = {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in counts}
    assert counts == counts2
    assert rep2["ok"]
    assert not any(rep2["inserted_this_run"].get(k) for k in ("transactions", "accounts", "journal_entry", "photos"))


def test_migration_from_zip_and_other_data(fresh_env, fixture_data, tmp_path):
    db = fresh_env
    z = tmp_path / "chronos_data.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in fixture_data.rglob("*"):
            zf.write(p, p.relative_to(fixture_data.parent))
    data = tmp_path / "data"
    rep = chronos_data.run(z, db=db, data_dir=data, quiet=True)
    assert rep["ok"]
    # stock and sales
    assert db.scalar("SELECT qty_remaining FROM items WHERE name='Hanorac Nike'") == 2
    assert db.scalar("SELECT COUNT(*) FROM sales") == 3  # 2 records + 1 derived from old sold_amount
    assert db.scalar("SELECT profit_minor FROM sales WHERE name='Geacă veche'") == 4500
    assert db.scalar("SELECT status FROM sales WHERE name='Hanorac Nike'") == "pending"
    # debts
    assert db.scalar("SELECT COUNT(*) FROM debts WHERE settled_at IS NULL") == 1
    # transfers keep their kind so they don't count as spending
    assert db.scalar("SELECT COUNT(*) FROM transactions WHERE kind='transfer'") == 2
    # health
    assert db.scalar("SELECT grams FROM weights WHERE date='2026-12-01'") == 73100
    assert json.loads(db.scalar("SELECT data_json FROM measurements"))["piept"] == 98
    # photos copied, text file ignored
    assert sorted(p.name for p in (data / "photos" / "journal").iterdir()) == ["2026-11-03_birou.png", "2026-11-03_sala.jpg"]
    # archive with README; secondary data present
    assert (data / "archive" / "README.md").exists()
    assert (data / "archive" / "chronos_data" / "reminders.json").exists()
    assert (data / "config" / "bus_config.json").exists()
    assert (data / "migration_report.md").read_text(encoding="utf-8").count("✓") == 4
    # vault export
    md = (data / "vault" / "Assistant" / "Jurnal" / "2026-11-03.md").read_text(encoding="utf-8")
    assert "Am fost la sală" in md and "Rezumat" in md and "![[2026-11-03_sala.jpg]]" in md


def test_migration_memory_gtfs_and_no_old_secrets(fresh_env, fixture_data, tmp_path):
    from app.core.db import get_db
    from migrations.chronos_data import run
    data = tmp_path / "data"
    rep = run(fixture_data, data_dir=data, quiet=True)
    db = get_db()
    facts = {r["text"] for r in db.all("SELECT text FROM facts")}
    assert "Sergiu lucrează la proiecte de robotică." in facts
    assert any("plătește internetul" in f for f in facts) and any("30k" in f for f in facts)
    assert any("Imprimanta" in f for f in facts)
    assert (data / "transit" / "gtfs.zip").read_bytes() == b"PK fake gtfs"
    assert not (data / "archive" / "chronos_data" / ".flask_secret").exists()
    assert rep["legacy_automations"] == ["Răsărit (școală)"]
    assert "Răsărit (școală)" in (data / "migration_report.md").read_text(encoding="utf-8")
    again = run(fixture_data, data_dir=data, quiet=True)
    assert again["inserted_this_run"].get("memory_facts", 0) == 0
