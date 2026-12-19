from datetime import date, datetime, timedelta

import pytest

from app.core import clock
from app.core.tools import call
from app.modules import plans as pl


def at(h, m=0, day=17):
    clock.freeze(datetime(2026, 12, day, h, m))


def kinds(now=None):
    return [a["type"] for a in pl.due_actions(now)]


async def test_timed_promise_escalates_then_missed(fresh_env):
    at(9)
    r = await call("plans_add", {"title": "Sală", "when": "10:00", "importance": 3})
    pid = r["id"]
    at(10)
    assert kinds() == ["telegram"]
    assert pl._get(pid)["state"] == "active"
    assert kinds() == []
    at(10, 10); assert kinds() == ["voice"]
    at(10, 20); assert kinds() == ["led"]
    at(10, 30); assert kinds() == ["insist"]
    at(10, 45); assert kinds() == ["missed"]
    assert pl._get(pid)["state"] == "missed"
    assert "1 ratate" in pl.report()["message"]


async def test_promise_without_hour_is_fine_and_nags_through_the_day(fresh_env):
    at(21)
    r = await call("plans_add", {"title": "Termin site-ul", "when": "mâine"})
    assert r["ok"] and "mâine, oricând" in r["message"]
    p = pl._get(r["id"])
    assert p["day"] == "2026-12-18" and p["at"] is None
    seen = []
    t = datetime(2026, 12, 18, 8, 0)
    while t <= datetime(2026, 12, 18, 23, 45):
        seen += kinds(t)
        t += timedelta(minutes=15)
    # a reminder at noon and at 17, a last call in the evening, then missed when the day ends
    assert seen == ["telegram", "telegram", "insist", "missed"]


async def test_vague_part_of_day_becomes_a_window(fresh_env):
    r = await call("plans_add", {"title": "Sun la contabil", "when": "vineri seara"})
    p = pl._get(r["id"])
    assert p["at"] == "2026-12-18T18:00:00" and p["until"] == "2026-12-18T22:00:00"


async def test_negotiation_tokens_are_enforced_in_code(fresh_env):
    at(9)
    for t in ("Mănâncă", "Sală", "Email"):
        await call("plans_add", {"title": t, "when": "10:00"})
    at(10)
    pl.due_actions()
    r1 = await call("plans_postpone", {"title": "Mănâncă", "until": "+30m"})
    assert r1["ok"] and r1["tokens_left"] == 1
    r2 = await call("plans_postpone", {"title": "Sală", "until": "18:00"})
    assert r2["ok"] and r2["tokens_left"] == 0
    r3 = await call("plans_postpone", {"title": "Email", "until": "+10m"})
    assert not r3["ok"] and "jetoane" in r3["message"]
    r4 = await call("plans_cancel", {"title": "Email", "reason": "nu am chef"})
    assert not r4["ok"]
    r5 = await call("plans_cancel", {"title": "Email", "reason": "spital", "emergency": True})
    assert r5["ok"] and "Mai ai 1" in r5["message"]
    at(10, 30)
    acts = pl.due_actions()
    assert [(a["type"], a["plan"]["title"]) for a in acts] == [("telegram", "Mănâncă")]


async def test_unknown_time_is_refused(fresh_env):
    r = await call("plans_add", {"title": "X", "when": "mai încolo"})
    assert not r["ok"] and "Nu înțeleg" in r["message"]


async def test_proof_and_nfc_confirm(fresh_env):
    at(9)
    r = await call("plans_add", {"title": "Ia pastila", "when": "09:30", "proof": "nfc"})
    at(9, 30); pl.due_actions()
    bad = await call("plans_done", {"title": "pastila"})
    assert not bad["ok"] and "NFC" in bad["message"]
    tok = fresh_env.scalar("SELECT confirm_token FROM plans WHERE id = ?", (r["id"],))
    assert pl.confirm_token(tok)["id"] == r["id"]
    assert pl._get(r["id"])["state"] == "done"


async def test_said_habit_makes_daily_plans_and_vacation_excuses(fresh_env):
    at(8)
    r = await call("plans_add", {"title": "Mic dejun", "when": "09:00", "repeat": "zilnic"})
    assert r["habit_id"]
    rows = fresh_env.all("SELECT day, at, strict FROM plans WHERE habit_id = ? ORDER BY day", (r["habit_id"],))
    assert [x["day"] for x in rows] == ["2026-12-17", "2026-12-18"] and rows[0]["strict"] == 1
    at(9); pl.due_actions()
    await call("plans_done", {"title": "Mic dejun"})
    await call("plans_away", {"start": "2026-12-18", "end": "2026-12-20", "reason": "munte"})
    at(9, 0, day=18); pl.due_actions()
    tomorrow = fresh_env.one("SELECT * FROM plans WHERE habit_id = ? AND day = '2026-12-18'", (r["habit_id"],))
    assert tomorrow["state"] == "excused"
    assert pl.stats(7)["missed"] == 0
    # no new occurrences while away
    at(9, 0, day=19); pl.due_actions()
    assert not fresh_env.one("SELECT id FROM plans WHERE habit_id = ? AND day = '2026-12-19'", (r["habit_id"],))


async def test_window_keeps_insisting_until_end(fresh_env):
    at(12)
    await call("plans_add", {"title": "Prânz", "when": "12:00", "until": "14:00"})
    seen = []
    t = datetime(2026, 12, 17, 12, 0)
    while t <= datetime(2026, 12, 17, 14, 5):
        seen += kinds(t)
        t += timedelta(minutes=5)
    assert seen[:4] == ["telegram", "voice", "led", "insist"]
    assert seen[-1] == "missed" and seen.count("insist") >= 3


async def test_saying_what_you_did_closes_the_plan(fresh_env):
    at(9)
    r = await call("plans_add", {"title": "Sală – picioare", "when": "18:00"})
    at(19)
    out = await call("life_log", {"what": "am fost la sală"})
    assert out["closed"] == "Sală – picioare"
    assert pl._get(r["id"])["state"] == "done"
    # the gym tool does the same
    await call("plans_add", {"title": "Sală", "when": "mâine 18:00"})
    at(18, 30, day=18)
    g = await call("health_log_gym", {})
    assert "✓ Sală" in g["message"]


async def test_kairo_learns_a_habit_from_what_you_did(fresh_env):
    # gym on Monday, Wednesday, Friday for two weeks, always around 18
    for d in (date(2026, 12, 7), date(2026, 12, 9), date(2026, 12, 11), date(2026, 12, 14), date(2026, 12, 16)):
        clock.freeze(datetime.combine(d, datetime.min.time()).replace(hour=18, minute=10))
        await call("life_log", {"what": "am fost la sală"})
    at(3, 30)
    made = pl.learn()
    assert len(made) == 1
    h = made[0]
    assert h["repeat"] == "weekly:MO,WE,FR" and h["at"] == "18:10" and h["title"] == "Sală"
    # gentle by default: one check-in, skipped (not failed) when ignored
    at(17)
    tomorrow = fresh_env.one("SELECT * FROM plans WHERE habit_id = ? AND day = '2026-12-18'", (h["id"],))
    assert tomorrow and tomorrow["strict"] == 0
    assert pl.learn() == []  # nothing learned twice
    at(18, 10, day=18); assert kinds() == ["checkin"]
    at(23, 31, day=18); assert kinds() == []
    assert pl._get(tomorrow["id"])["state"] == "skipped"
    assert pl.stats(7)["missed"] == 0
    # "ține-mă strict de asta"
    r = await call("habits_update", {"title": "sala", "strict": True})
    assert "strict" in r["message"]
    # a habit he says isn't one is never proposed again
    await call("habits_forget", {"id": h["id"]})
    assert pl.learn() == []


async def test_wake_up_is_a_plan_where_only_kairo_acts(fresh_env):
    at(22)
    r = await call("plans_wake", {"at": "07:00", "when": "mâine"})
    assert r["ok"] and "06:50" in r["message"]
    p = pl._get(r["id"])
    assert p["mine"] == 0 and p["actions_at"] == "2026-12-18T06:50:00"
    at(6, 50, day=18)
    acts = pl.due_actions()
    assert [a["type"] for a in acts] == ["run_actions"] and acts[0]["steps"][0]["type"] == "lights"
    assert pl._get(r["id"])["state"] == "done"
    # every day: a habit with the same actions
    r2 = await call("plans_wake", {"at": "07:30", "when": "zilnic"})
    assert r2["ok"] and "zilnic" in r2["message"]


async def test_journal_is_read_without_the_brain(fresh_env):
    at(21)
    from app.core.db import get_db
    r = await call("journal_add", {"text": "Azi am fost la sală, a mers greu. Mâine vreau să termin designul pentru suport. "
                                           "Vreau să sun la contabil vineri la 10."})
    assert r["ok"] and "noted" in r
    titles = [p["title"] for p in get_db().all("SELECT title FROM plans ORDER BY id")]
    assert titles == ["Termin designul pentru suport", "Sun la contabil"]
    assert get_db().one("SELECT * FROM plans WHERE title = 'Sun la contabil'")["at"] == "2026-12-18T10:00:00"
    assert get_db().scalar("SELECT COUNT(*) FROM moments WHERE key LIKE '%sala%'") == 1


@pytest.mark.parametrize("s,expected", [
    ("18:30", (date(2026, 12, 17), datetime(2026, 12, 17, 18, 30))),
    ("+30m", (date(2026, 12, 17), datetime(2026, 12, 17, 10, 30))),
    ("peste 2 ore", (date(2026, 12, 17), datetime(2026, 12, 17, 12, 0))),
    ("mâine 7:30", (date(2026, 12, 18), datetime(2026, 12, 18, 7, 30))),
    ("mâine", (date(2026, 12, 18), None)),
    ("luni", (date(2026, 12, 21), None)),
    ("la 6", (date(2026, 12, 17), datetime(2026, 12, 17, 18, 0))),
    ("9", (date(2026, 12, 17), datetime(2026, 12, 17, 21, 0))),
])
def test_parse_when(fresh_env, s, expected):
    d, a, _ = pl.parse_when(s)
    assert (d, a) == expected


def test_keys_match_inflections(fresh_env):
    assert pl.same_thing(pl.make_key("am fost la sală"), pl.make_key("Sală – picioare"))
    assert pl.same_thing(pl.make_key("Mă duc la sălii"), pl.make_key("sala"))
    assert not pl.same_thing(pl.make_key("Postează reel"), pl.make_key("Sună contabilul"))
