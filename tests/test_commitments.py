from datetime import datetime, timedelta

import pytest

from app.core import clock
from app.core.tools import call
from app.modules import commitments as cm


def at(h, m=0, day=17):
    clock.freeze(datetime(2026, 12, day, h, m))


async def test_ignored_commitment_escalates_then_missed(fresh_env):
    at(9)
    r = await call("commitments_add", {"title": "Sală", "when": "10:00", "importance": 3})
    cid = r["id"]
    at(10)
    acts = cm.due_actions()
    assert [a["type"] for a in acts] == ["telegram"]
    assert cm._get(cid)["state"] == "active"
    assert cm.due_actions() == []          # nothing until the next step
    at(10, 10); assert [a["type"] for a in cm.due_actions()] == ["voice"]
    at(10, 20); assert [a["type"] for a in cm.due_actions()] == ["led"]
    at(10, 30); assert [a["type"] for a in cm.due_actions()] == ["insist"]
    at(10, 45); assert [a["type"] for a in cm.due_actions()] == ["missed"]
    assert cm._get(cid)["state"] == "missed"
    assert "1 ratate" in cm.report()["message"]


async def test_negotiation_tokens_are_enforced_in_code(fresh_env):
    at(9)
    for t in ("Mănâncă", "Sală", "Email"):
        await call("commitments_add", {"title": t, "when": "10:00"})
    at(10)
    cm.due_actions()
    r1 = await call("commitments_postpone", {"title": "Mănâncă", "until": "+30m"})
    assert r1["ok"] and r1["tokens_left"] == 1
    r2 = await call("commitments_postpone", {"title": "Sală", "until": "18:00"})
    assert r2["ok"] and r2["tokens_left"] == 0
    r3 = await call("commitments_postpone", {"title": "Email", "until": "+10m"})
    assert not r3["ok"] and "jetoane" in r3["message"]
    # cannot just cancel something that's due now
    r4 = await call("commitments_cancel", {"title": "Email", "reason": "nu am chef"})
    assert not r4["ok"]
    r5 = await call("commitments_cancel", {"title": "Email", "reason": "spital", "emergency": True})
    assert r5["ok"] and "Mai ai 1" in r5["message"]
    # postponed one comes back at the new time
    at(10, 30)
    acts = cm.due_actions()
    assert [(a["type"], a["commitment"]["title"]) for a in acts] == [("telegram", "Mănâncă")]


async def test_vague_time_is_refused(fresh_env):
    r = await call("commitments_add", {"title": "X", "when": "mai încolo"})
    assert not r["ok"] and "concret" in r["message"]


async def test_proof_and_nfc_confirm(fresh_env):
    at(9)
    r = await call("commitments_add", {"title": "Ia pastila", "when": "09:30", "proof": "nfc"})
    at(9, 30); cm.due_actions()
    bad = await call("commitments_done", {"title": "pastila"})
    assert not bad["ok"] and "NFC" in bad["message"]
    tok = fresh_env.scalar("SELECT confirm_token FROM commitments WHERE id = ?", (r["id"],))
    assert cm.confirm_token(tok)["id"] == r["id"]
    assert cm._get(r["id"])["state"] == "done"


async def test_recurring_spawns_next_and_vacation_excuses(fresh_env):
    at(8)
    r = await call("commitments_add", {"title": "Mic dejun", "when": "09:00", "recurrence": "daily"})
    at(9); cm.due_actions()
    await call("commitments_done", {"title": "Mic dejun"})
    nxt = fresh_env.one("SELECT * FROM commitments WHERE parent_id = ?", (r["id"],))
    assert nxt["due_at"] == "2026-12-18T09:00:00" and nxt["state"] == "planned"
    await call("commitments_away", {"start": "2026-12-18", "end": "2026-12-20", "reason": "munte"})
    at(9, 0, day=18); cm.due_actions()
    assert cm._get(nxt["id"])["state"] == "excused"
    # the series continues after vacation without counting failures
    assert cm.stats(7)["missed"] == 0


async def test_window_keeps_insisting_until_end(fresh_env):
    at(12)
    await call("commitments_add", {"title": "Prânz", "when": "12:00", "kind": "window", "until": "14:00"})
    seen = []
    t = datetime(2026, 12, 17, 12, 0)
    while t <= datetime(2026, 12, 17, 14, 5):
        clock.freeze(t)
        seen += [a["type"] for a in cm.due_actions()]
        t += timedelta(minutes=5)
    assert seen[:4] == ["telegram", "voice", "led", "insist"]
    assert seen[-1] == "missed" and seen.count("insist") >= 3


@pytest.mark.parametrize("s,expected", [
    ("18:30", datetime(2026, 12, 17, 18, 30)), ("+30m", datetime(2026, 12, 17, 10, 30)),
    ("peste 2 ore", datetime(2026, 12, 17, 12, 0)), ("mâine 7:30", datetime(2026, 12, 18, 7, 30)),
    ("la 6", datetime(2026, 12, 17, 18, 0)), ("9", datetime(2026, 12, 17, 21, 0)),
])
def test_parse_when(fresh_env, s, expected):
    assert cm.parse_when(s) == expected
