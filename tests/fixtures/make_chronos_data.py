"""Builds a synthetic chronos_data folder in the exact shapes paznic_project wrote.
No real personal data: names and numbers are invented."""
from __future__ import annotations

import json
from pathlib import Path


def _w(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=4), encoding="utf-8")


def make(root: Path) -> Path:
    root = root / "chronos_data"
    fin = root / "finance"
    _w(fin / "accounts.json", [
        {"id": "acc_1", "name": "Cash", "color": "#7c6aff", "icon": "💰"},
        {"id": "acc_2", "name": "Card BT", "color": "#00aaff", "icon": "💳"},
        {"id": "acc_3", "name": "Revolut", "color": "#ffffff", "icon": "R"},
    ])
    txs = [
        {"id": "tx_1", "account_id": "acc_1", "amount": 500, "type": "in", "note": "sold inițial", "date": "2026-10-01", "created_at": "2026-10-01T10:00:00"},
        {"id": "tx_2", "account_id": "acc_1", "amount": 45.5, "type": "out", "note": "filament PLA", "date": "2026-10-03", "created_at": "2026-10-03T10:00:00"},
        {"id": "tx_3", "account_id": "acc_2", "amount": 2300.10, "type": "in", "note": "salariu cycling", "date": "2026-10-05"},
        {"id": "tx_3", "account_id": "acc_2", "amount": 19.99, "type": "out", "note": "netflix", "date": "2026-10-06"},  # duplicate id (old bug)
        {"id": "tx_5_out", "account_id": "acc_2", "amount": 300, "type": "out", "tag": "transfer", "note": "Transfer → cont", "transfer_ref": "transfer_5", "date": "2026-10-07"},
        {"id": "tx_5_in", "account_id": "acc_3", "amount": 300, "type": "in", "tag": "transfer", "note": "Transfer ← cont", "transfer_ref": "transfer_5", "date": "2026-10-07"},
        {"id": "tx_6", "account_id": "acc_3", "amount": 120, "type": "out", "tag": "invest", "note": "Booster box Pokémon", "date": "2026-10-10"},
        {"id": "tx_7", "account_id": "acc_3", "amount": 210, "type": "in", "tag": "recover", "note": "Vândut booster", "date": "2026-11-02"},
        {"id": "tx_8", "account_id": "acc_1", "amount": "12,30", "type": "out", "note": "kebab", "date": "2026-11-03"},
        {"id": "tx_9", "account_id": "acc_old", "amount": 50, "type": "in", "note": "cont șters", "date": "2026-09-01"},
        {"id": "tx_10", "account_id": "acc_1", "amount": 153, "type": "out", "tag": "project", "note": "Print 3D: imprimantă foto", "date": "2026-12-06"},
    ]
    _w(fin / "transactions.json", txs)
    _w(fin / "debts.json", [
        {"id": "debt_1", "name": "Andrei", "amount": 100, "direction": "owed_to_me", "reason": "bilete", "date": "2026-11-01", "settled": False},
        {"id": "debt_2", "name": "Maria", "amount": 40, "direction": "i_owe", "reason": "pizza", "date": "2026-11-05", "settled": True, "settled_at": "2026-11-08T10:00:00"},
    ])
    _w(fin / "inventory_active.json", [
        {"id": "inv_1", "name": "Hanorac Nike", "cost_basis": 80, "quantity": 2, "unit_cost": 40, "qty_remaining": 2, "estimated_value": 90, "date_bought": "2026-11-10", "status": "active"},
    ])
    _w(fin / "inventory_sold.json", [
        {"id": "inv_2", "name": "Booster box Pokémon", "cost_basis": 120, "quantity": 1, "unit_cost": 120, "qty_remaining": 0, "date_bought": "2026-10-10", "status": "sold"},
        {"id": "inv_3", "name": "Geacă veche", "cost_basis": 30, "date_bought": "2026-09-10", "status": "sold", "sold_amount": 75, "sold_at": "2026-09-20"},
    ])
    _w(fin / "sales.json", [
        {"id": "sale_1", "inventory_id": "inv_2", "name": "Booster box Pokémon", "qty": 1, "unit_cost": 120, "unit_price": 210, "total": 210, "cost_total": 120, "profit": 90, "status": "settled", "date_sold": "2026-11-02", "account_id": "acc_3", "settled_at": "2026-11-02"},
        {"id": "sale_2", "inventory_id": "inv_1", "name": "Hanorac Nike", "qty": 1, "total": 95, "cost_total": 40, "profit": 55, "status": "pending", "date_sold": "2026-12-10"},
    ])
    _w(fin / "investment_log.json", [{"id": "il_1", "action": "buy", "name": "Booster box Pokémon", "amount": 120, "date": "2026-10-10"}])
    _w(fin / "projects.json", [{"id": "prj_1", "name": "Print 3D", "entries": [{"id": "pe_1", "kind": "cheltuiala", "amount": 153, "tx_id": "tx_10"}]}])
    # old single-file format with one extra transaction that the split files lack
    _w(root / "finance.json.bak", {"accounts": [{"id": "acc_1", "name": "Cash"}],
                                    "transactions": [txs[0], {"id": "tx_legacy_only", "account_id": "acc_1", "amount": 7, "type": "out", "note": "cafea", "date": "2026-08-01"}]})

    logs = root / "logs"
    logs.mkdir(parents=True)
    lines_nov = [
        {"timestamp": "2026-11-03T21:10:00", "type": "daily_entry", "logical_date": "2026-11-03", "raw_text": "Am fost la sală, picioare. M-am simțit bine."},
        {"timestamp": "2026-11-04T01:30:00", "type": "daily_entry", "logical_date": "2026-11-03", "raw_text": "Am lucrat târziu la Moviris."},
        {"timestamp": "2026-11-04T08:00:00", "type": "daily_summary", "logical_date": "2026-11-03", "combined_text": "…", "analysis": {"short_summary": "Zi bună, sală + muncă.", "scores": {"dispozitie": 7}}},
        {"timestamp": "2026-11-10T20:00:00", "type": "period_entry", "logical_date": "2026-11-09", "period_from": "2026-11-03", "period_to": "2026-11-09", "raw_text": "Săptămână plină.", "source": "web"},
        {"timestamp": "2026-11-12T08:00:00", "type": "system_note", "text": "ceva vechi"},
    ]
    (logs / "log_2026_11.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines_nov) + "\n\nnot json\n", encoding="utf-8")
    (logs / "log_2025_12.jsonl").write_text(json.dumps({"timestamp": "2025-12-17T22:00:00", "type": "daily_entry", "raw_text": "Acum un an: prima zi cu Chronos."}, ensure_ascii=False) + "\n", encoding="utf-8")

    photos = root / "journal_photos"
    photos.mkdir()
    (photos / "2026-11-03_sala.jpg").write_bytes(b"\xff\xd8\xff fake jpeg 1")
    (photos / "2026-11-03_birou.png").write_bytes(b"\x89PNG fake 2")
    (photos / "notes.txt").write_text("not a photo")

    _w(root / "gym" / "weight_log.json", [{"date": "2026-11-01", "weight": 72.4, "note": ""}, {"date": "2026-12-01", "weight": 73.1}])
    _w(root / "gym" / "measurements.json", {"entries": [{"date": "2026-11-01", "weight": 72.4, "piept": 98, "talie": 78, "brat_incordat": None}]})
    _w(root / "gym" / "profile.json", {"goal_weight": 78, "height": 180})
    _w(root / "transport" / "bus_config.json", {"home_stop": "Piața Trandafirilor", "destinations": [{"name": "Sală", "stop": "Dacia"}]})
    _w(root / "scenes.json", [{"id": "s1", "name": "Seară", "color": [255, 120, 40], "brightness": 80}])
    _w(root / "reminders.json", [{"title": "plătește internetul"}])
    _w(root / "targets.json", {"goals": [{"title": "30k"}]})
    _w(root / "theme.json", {"accent": "#ff6600"})
    _w(root / "user_profile.json", {"rezumat": "Sergiu lucrează la proiecte de robotică.", "preocupari": ["autobuze"]})
    _w(root / "maintenance.json", {"items": [{"name": "Imprimanta", "tasks": [{"name": "Curățat", "interval_days": 30}]}]})
    _w(root / "automations.json", {"automations": [{"name": "Răsărit (școală)"}]})
    (root / ".flask_secret").write_text("old-secret")
    (root / "transport" / "gtfs.zip").write_bytes(b"PK fake gtfs")
    return root
