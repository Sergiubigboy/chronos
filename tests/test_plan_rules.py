"""Regressions around moving, matching and insisting on plans."""
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from app.core import clock, prefs
from app.core.db import MIGRATIONS_DIR, Database
from app.core.tools import ToolContext, call
from app.modules import plans as pl


def at(h, m=0, day=17):
    clock.freeze(datetime(2026, 12, day, h, m))


def rows(db, title):
    return [(r["day"][-2:], r["state"]) for r in db.all("SELECT day, state FROM plans WHERE title = ? ORDER BY day, id", (title,))]


async def test_daily_habit_can_be_left_for_tomorrow(fresh_env):
    r = await call("plans_add", {"title": "Sală", "when": "18:00", "repeat": "zilnic"})
    out = await call("plans_postpone", {"id": r["id"], "until": "mâine la 19"})
    assert out["ok"] and out["tokens_left"] == 1
    pl.materialize()
    assert rows(fresh_env, "Sală") == [("17", "skipped"), ("18", "planned")]
    assert pl._get(out["id"])["at"] == "2026-12-18T19:00:00"


async def test_moved_habit_is_not_made_again_for_its_day(fresh_env):
    r = await call("plans_add", {"title": "Citesc", "repeat": "joi"})
    assert (await call("plans_postpone", {"id": r["id"], "until": "mâine"}))["ok"]
    pl.materialize()
    assert rows(fresh_env, "Citesc") == [("18", "postponed")]


async def test_what_he_did_closes_the_right_plan(fresh_env):
    await call("plans_add", {"title": "Cumpăr bilete"})
    assert (await call("life_log", {"what": "am cumpărat lapte"}))["closed"] is None
    assert (await call("life_log", {"what": "am cumpărat biletele"}))["closed"] == "Cumpăr bilete"


async def test_done_without_a_name_never_touches_tomorrow(fresh_env):
    await call("plans_add", {"title": "Sun la bancă", "when": "mâine"})
    r = await call("plans_done", {})
    assert not r["ok"] and rows(fresh_env, "Sun la bancă") == [("18", "planned")]
    await call("plans_add", {"title": "Duc gunoiul"})
    await call("plans_add", {"title": "Spăl mașina"})
    r = await call("plans_done", {})
    assert not r["ok"] and "Care dintre ele" in r["message"]
    assert (await call("plans_done", {"title": "banca"}))["ok"]  # by name it works, even a day early


async def test_hours_in_settings_are_padded_and_old_values_repaired(fresh_env):
    r = await call("system_set_pref", {"key": "flex_checkpoints", "value": "9:00, 17:00"})
    assert r["ok"] and prefs.get("flex_checkpoints") == "09:00,17:00"
    fresh_env.kv_set("prefs", {"flex_checkpoints": "9:00,17:00", "day_end": "9:30"})
    assert prefs.get("day_end") == "09:30" and (await call("plans_add", {"title": "Fără oră"}))["ok"]
    assert not (await call("system_set_pref", {"key": "day_end", "value": "seara"}))["ok"]


async def test_actions_on_a_habit_and_moving_them(fresh_env):
    h = await call("habits_learn", {"title": "Lectură", "repeat": "zilnic", "at": "21:00", "why": "x"})
    r = await call("plans_attach_actions", {"habit_id": h["id"], "template": "seara", "lead_min": 10})
    assert r["ok"], r
    p = fresh_env.one("SELECT * FROM plans WHERE habit_id = ? AND day = '2026-12-17'", (h["id"],))
    assert p["actions_at"] == "2026-12-17T20:50:00"
    await call("plans_postpone", {"id": p["id"], "until": "22:00"})
    assert pl._get(p["id"])["actions_at"] == "2026-12-17T21:50:00"


async def test_wake_up_can_be_stopped_by_name_for_one_day(fresh_env):
    at(22)
    await call("plans_wake", {"at": "7:30", "when": "zilnic"})
    r = await call("plans_cancel", {"title": "trezirea", "reason": "weekend"})
    assert r["ok"] and "mâine la 07:30" in r["message"]
    pl.materialize()
    assert rows(fresh_env, "Trezire") == [("18", "cancelled")]
    at(22, day=18)
    pl.materialize()
    assert rows(fresh_env, "Trezire")[-1] == ("19", "planned")


async def test_one_other_hour_replaces_the_daily_alarm(fresh_env):
    at(22)
    await call("plans_wake", {"at": "07:00", "when": "zilnic"})
    await call("plans_wake", {"at": "09:00", "when": "mâine"})
    pl.materialize()
    live = fresh_env.all("SELECT at FROM plans WHERE title = 'Trezire' AND state = 'planned'")
    assert [r["at"] for r in live] == ["2026-12-18T09:00:00"]


async def test_paused_habit_leaves_today(fresh_env):
    r = await call("plans_add", {"title": "Întins", "when": "20:00", "repeat": "zilnic"})
    await call("habits_update", {"id": r["habit_id"], "status": "pauză"})
    assert rows(fresh_env, "Întins") == []
    await call("habits_update", {"id": r["habit_id"], "status": "activ", "at": "7 jumate seara"})
    assert [x["at"][11:16] for x in fresh_env.all("SELECT at FROM plans")] == ["19:30", "19:30"]


async def test_an_evening_is_three_reminders_not_sixteen(fresh_env):
    await call("plans_add", {"title": "Spăl mașina", "when": "seara"})
    seen, t = [], datetime(2026, 12, 17, 18, 0)
    while t <= datetime(2026, 12, 17, 22, 0):
        seen += [(t.strftime("%H:%M"), a["type"]) for a in pl.due_actions(t)]
        t += timedelta(minutes=5)
    assert seen == [("18:00", "telegram"), ("20:00", "telegram"), ("21:30", "insist"), ("22:00", "missed")]


async def test_voice_step_is_written_when_nobody_listens(fresh_env):
    from app.core.events import bus
    from app.scheduler.loop import perform
    r = await call("plans_add", {"title": "Sală", "when": "11:00"})
    step = {"type": "voice", "plan": pl._out(pl._get(r["id"])), "tokens_left": 2}
    q = bus.subscribe()
    try:
        await perform(step)
        assert "notify" in [q.get_nowait()["type"] for _ in range(q.qsize())]
        bus.clients["voice"] += 1
        await perform(step)
        assert [q.get_nowait()["type"] for _ in range(q.qsize())] == ["speak"]
    finally:
        bus.clients["voice"] = 0
        bus.unsubscribe(q)


async def test_other_messages_pass_while_kairo_waits_for_an_hour(fresh_env):
    from app.agent.brain import Brain
    from app.core.buttons import handle
    await call("finance_add_account", {"name": "Cash"})
    r = await call("plans_add", {"title": "Sală", "when": "11:00"})
    await handle(f"ask:{r['id']}")
    b = Brain(backend=None)
    assert "45 lei" in (await b.handle("am dat 45 lei pe kebab")).text
    assert "19:30" in (await b.handle("la 7 jumate")).text


async def test_gym_counts_however_he_says_it(fresh_env):
    from app.modules import health
    await call("life_log", {"what": "am fost la sală"})
    await call("health_log_gym", {"date": "2026-12-15"})
    await call("health_log_gym", {})
    assert health.gym_days("2026-12-01") == ["2026-12-15", "2026-12-17"]


async def test_last_days_of_a_habit(fresh_env):
    r = await call("plans_add", {"title": "Sală", "when": "18:00", "repeat": "zilnic"})
    await call("life_log", {"what": "am fost la sală", "when": "ieri"})
    h = fresh_env.one("SELECT * FROM habits WHERE id = ?", (r["habit_id"],))
    days = pl.habit_days(h)
    assert len(days) == 14 and [d["state"] for d in days[-3:]] == [None, "done", "open"]


def test_migration_003_keeps_existing_plans(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE schema_version (name TEXT PRIMARY KEY, applied_at TEXT)")
    for f in sorted(MIGRATIONS_DIR.glob("00[12]*.sql")):
        old.executescript(f.read_text(encoding="utf-8"))
        old.execute("INSERT INTO schema_version VALUES (?, '')", (f.name,))
    old.execute("INSERT INTO habits (id, title) VALUES (1, 'Sală')")
    old.execute("INSERT INTO plans (title, day, habit_id) VALUES ('Sală', '2026-12-17', 1), ('Dentist', '2026-12-17', NULL)")
    old.commit()
    old.close()
    db = Database(path)
    assert "003_habit_day.sql" in db.migrate()
    assert [r["habit_day"] for r in db.all("SELECT habit_day FROM plans ORDER BY id")] == ["2026-12-17", None]
    assert db.migrate() == []
    db.close()


@pytest.mark.parametrize("when,ok", [("ieri", False), ("08:00", True), ("2020-01-01", False)])
async def test_plans_only_move_forward(fresh_env, when, ok):
    r = await call("plans_add", {"title": "Dentist", "when": "mâine la 12"})
    assert (await call("plans_move", {"id": r["id"], "when": when}))["ok"] is ok
    assert date.fromisoformat(pl._get(r["id"])["day"]) >= clock.today()


async def test_quiet_at_night(fresh_env):
    from app.core.notify import _notification
    at(3, 30)
    assert _notification(1, "x", None, "habit")["silent"] and not _notification(1, "x", None, "plan")["silent"]
    at(12)
    assert not _notification(1, "x", None, "habit")["silent"]
    assert ToolContext(channel="web").channel == "web"


async def test_a_wrong_tick_can_be_taken_back(fresh_env):
    at(10)
    r = await call("plans_add", {"title": "Sun la notar", "when": "18:00"})
    await call("plans_done", {"id": r["id"]})
    assert fresh_env.scalar("SELECT COUNT(*) FROM moments") == 1
    out = await call("plans_reopen", {"id": r["id"]})
    p = pl._get(r["id"])
    assert out["ok"] and p["state"] == "planned" and p["next_action_at"] == "2026-12-17T18:00:00" and p["closed_at"] is None
    assert fresh_env.scalar("SELECT COUNT(*) FROM moments") == 0
    assert not (await call("plans_reopen", {"id": r["id"]}))["ok"]


async def test_an_emergency_exit_cannot_be_reopened(fresh_env):
    at(17)
    r = await call("plans_add", {"title": "Sună la bancă", "when": "18:00"})
    await call("plans_cancel", {"id": r["id"], "reason": "accident", "emergency": True})
    assert not (await call("plans_reopen", {"id": r["id"]}))["ok"]


async def test_what_others_schedule_costs_no_postponement(fresh_env):
    r = await call("plans_add", {"title": "Repetiție cor", "when": "10:30", "strict": False})
    at(10, 45)
    out = await call("plans_postpone", {"id": r["id"], "until": "18:00"})
    assert out["ok"] and pl.tokens_left() == 2 and pl._get(r["id"])["at"].endswith("18:00:00")

    s = await call("plans_add", {"title": "Repetiție", "when": "11:00"})
    out = await call("plans_postpone", {"id": s["id"], "until": "mâine la 11", "changed_by_others": True})
    p = pl._get(s["id"])
    assert out["ok"] and pl.tokens_left() == 2 and p["day"] == "2026-12-18" and not p["strict"]


async def test_an_active_reminder_moves_and_starts_again(fresh_env):
    r = await call("plans_add", {"title": "Doctor", "when": "11:00", "strict": False})
    fresh_env.update("plans", r["id"], {"state": "active", "escalation_step": 1})
    assert (await call("plans_move", {"id": r["id"], "when": "17:00"}))["ok"]
    p = pl._get(r["id"])
    assert p["state"] == "planned" and p["escalation_step"] == 0
