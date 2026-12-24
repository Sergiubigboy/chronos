"""Lists, dates, bills, orders, hours, house rules, calendar, what Kairo notices, search and the recap."""
import asyncio
from datetime import date, datetime, timedelta

import pytest

from app.agent import quickparse
from app.core import clock, prefs
from app.core.db import get_db
from app.core.tools import call
from app.modules import agenda, bills, dates, noticed, recall, rules, studio, work


@pytest.fixture(autouse=True)
def tools():
    from app.core.tools import load_all
    load_all()


async def ok(tool, /, **kw):
    r = await call(tool, kw)
    assert r["ok"], r["message"]
    return r


# ── lists ───────────────────────────────────────────────────────────

async def test_list_from_a_sentence():
    name, args = quickparse.parse("pune lapte, ouă și pâine pe listă")
    assert (await call(name, args))["message"] == "Pe lista de cumpărături: lapte, ouă, pâine."
    await ok("list_add", items="Lapte")                       # already there
    await ok("list_check", text="lapte")
    assert (await call(*quickparse.parse("ce am pe lista de cumpărături?")))["message"] == "Pe lista de cumpărături: ouă, pâine."
    r = await ok("list_add", items="lampă din straturi, cu becul ascuns și cablu textil", list="idei")
    assert len(r["ids"]) == 1                                 # an idea is one thing, commas included


async def test_unknown_list_item_is_refused():
    assert not (await call("list_check", {"text": "caviar"}))["ok"]


# ── dates ───────────────────────────────────────────────────────────

async def test_birthday_comes_every_year_with_the_age():
    r = await ok("dates_add", title="Ziua lui Andrei", date="2006-12-22")
    assert "20 ani" in r["message"] and "peste 5 zile" in r["message"]
    assert [d["days"] for d in dates.soon()] == [5]
    clock.freeze(datetime(2026, 12, 23, 9))
    assert dates.upcoming()[0]["date"] == "2027-12-22" and not dates.soon()


async def test_leap_day_and_one_time_dates():
    await ok("dates_add", title="Bisect", date="2004-02-29")
    assert dates.upcoming()[0]["date"] == "2027-02-28"
    assert not (await call("dates_add", {"title": "x", "date": "2026-01-01", "yearly": False}))["ok"]


# ── bills ───────────────────────────────────────────────────────────

def test_the_31st_survives_february():
    d = bills.step(date(2027, 1, 31), "month", 31)
    assert d == date(2027, 2, 28) and bills.step(d, "month", 31) == date(2027, 3, 31)
    assert bills.step(date(2028, 2, 29), "year", 29) == date(2029, 2, 28)


async def test_paying_moves_the_bill_and_undo_brings_it_back():
    await ok("bills_add", name="Netflix", amount=40, next="pe 18")
    r = await ok("finance_add_transaction", amount=40, direction="out", note="netflix")
    assert "ca plătit" in r["message"] and bills.active()[0]["next_date"] == "2027-01-18"
    await ok("finance_undo_last")
    assert bills.active()[0]["next_date"] == "2026-12-18"
    await ok("bills_paid", name="netflix")
    assert get_db().scalar("SELECT COUNT(*) FROM transactions WHERE deleted_at IS NULL") == 1


async def test_automatic_bill_is_noted_once():
    await ok("bills_add", name="Spotify", amount=25, next="2026-12-17", auto=True)
    assert len(bills.note_automatic()) == 1 and bills.note_automatic() == []


async def test_forecast_counts_what_is_coming():
    await ok("finance_add_account", name="Card", kind="card", opening_balance=1000)
    await ok("bills_add", name="Chirie", amount=300, next="pe 20")
    await ok("bills_add", name="Bursă", amount=100, next="pe 28", direction="in")
    await ok("bills_add", name="Telefon", amount=50, next="pe 5")   # next month: not counted
    f = bills.forecast()
    assert (f["bills_out_minor"], f["bills_in_minor"], f["end_minor"]) == (30000, 10000, 80000)
    prefs.set_pref("month_budget", 600)
    assert bills.forecast()["per_day_minor"] == 2000               # (600 − 300) over 15 days


async def test_a_subscription_is_recognised_and_ordinary_shopping_is_not():
    for m in (9, 10, 11, 12):
        await ok("finance_add_transaction", amount=25, direction="out", note="Spotify", date=f"2026-{m:02d}-10")
        await ok("finance_add_transaction", amount=40 * m, direction="out", note="Lidl", date=f"2026-{m:02d}-11")
    s = bills.suggestions()
    assert [x["name"] for x in s] == ["Spotify"] and s[0]["next"] == "2027-01-10"


# ── orders, filament, price ─────────────────────────────────────────

async def test_order_from_promise_to_money():
    r = await ok("order_add", what="suport căști", customer="Andrei", qty=2, price=120, due="mâine")
    assert r["message"] == "Comandă: 2 × suport căști pentru Andrei, 120 lei, mâine."
    assert noticed.cards()[0]["key"] == f"order:{r['id']}"
    end = studio.print_ended("Suport_casti_v4", "gata", "2026-12-17T10:00:00", 200, 85)
    assert end["order"]["id"] == r["id"] and end["cost_minor"] > 0
    await ok("order_update", name="Andrei", status="gata")
    await ok("order_update", name="Andrei", status="livrat")
    sale = get_db().one("SELECT * FROM sales")
    assert sale["buyer"] == "Andrei" and sale["total_minor"] == 12000 and studio.orders() == []
    await ok("finance_undo_last")                                   # the sale is taken back: the order is open again
    assert studio.orders()[0]["status"] == "gata"


async def test_price_uses_the_rolls_he_bought():
    await ok("filament_add", name="PETG negru", grams=1000, cost=100)
    r = await ok("print_price", grams=100, hours=10)
    assert r["cost_minor"] == 1195 and r["price_minor"] == 3000    # 10 lei filament + 1,95 power, × 2.5, up to 5 lei
    await ok("filament_use", name="petg", grams=900)
    assert studio.filament()[0]["low"] and any(c["key"].startswith("filament") for c in noticed.cards())


# ── hours ───────────────────────────────────────────────────────────

async def test_hours_and_what_an_hour_brings():
    await ok("work_start", project="moviris", what="fotografii")
    clock.advance(timedelta(hours=1, minutes=30))
    r = await ok("work_start", project="print3d")                   # switching closes the first one
    assert "1 h 30 min" in r["message"]
    clock.advance(timedelta(hours=6))
    assert any(c["key"].startswith("work:") for c in noticed.cards())
    await ok("work_stop", at="13:00")
    await ok("finance_add_transaction", amount=300, direction="in", note="fotografii", project="moviris")
    rows = {p["slug"]: p for p in work.by_project("2026-12-01", "2026-12-31")}
    assert rows["moviris"]["hour_minor"] == 20000 and rows["print3d"]["minutes"] == 90
    assert not (await call("work_stop", {}))["ok"]


# ── house rules ─────────────────────────────────────────────────────

async def test_rules_fire_in_their_hours_and_only_once():
    await ok("rules_add", title="Lumină seara", event="arrive", steps=[{"type": "scene", "name": "seara"}], after="18", before="23:00")
    assert rules.fire("arrive") == []                               # it is 10 in the morning
    clock.freeze(datetime(2026, 12, 17, 19, 0))
    assert rules.fire("arrive") == ["Lumină seara"]
    assert rules.fire("arrive") == []                               # the sensor blinked
    await ok("rules_add", title="Apus", event="sunset", steps=[{"type": "lights", "on": True}])
    clock.freeze(datetime(2026, 12, 17, 16, 45))
    assert rules.tick(clock.now()) == ["Apus"] and rules.tick(clock.now()) == []
    await asyncio.sleep(0)


async def test_sleep_mode_keeps_the_house_still_and_bad_steps_are_refused():
    from app.modules import desk
    await ok("rules_add", title="Gata printul", event="print_done", steps=[{"type": "pulse", "color": "verde", "times": 1}])
    desk.set_focus(True)
    assert rules.fire("print_done") == []
    desk.set_focus(False)
    assert rules.fire("print_done") == ["Gata printul"]
    assert not (await call("rules_add", {"title": "x", "event": "arrive", "steps": [{"type": "explode"}]}))["ok"]


# ── calendar ────────────────────────────────────────────────────────

ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//t//t//EN
BEGIN:VEVENT
UID:1
DTSTART;TZID=Europe/Bucharest:20261203T140000
DTEND;TZID=Europe/Bucharest:20261203T153000
RRULE:FREQ=WEEKLY
SUMMARY:Curs
LOCATION:Sala 3
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART:20261217T180000Z
DTEND:20261217T190000Z
SUMMARY:Film
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTART;VALUE=DATE:20261216
DTEND;VALUE=DATE:20261219
SUMMARY:Târg
END:VEVENT
END:VCALENDAR
""".encode()


async def test_calendar_repeats_time_zones_and_whole_days(monkeypatch):
    async def download(url):
        return ICS
    monkeypatch.setattr(agenda, "_download", download)
    await agenda.connect("Google", "webcal://calendar.example/secret.ics")
    today = agenda.events(clock.today())
    assert [(e["time"], e["title"]) for e in today] == [(None, "Târg"), ("14:00", "Curs"), ("20:00", "Film")]
    assert [e["title"] for e in agenda.events(date(2026, 12, 24))] == ["Curs"]
    r = await ok("plans_add", title="Sună la bancă", when="14:30")
    assert "Curs" in r["message"]
    agenda.disconnect("Google")
    assert agenda.events(clock.today()) == [] and agenda.feeds() == []


async def test_calendar_links_stay_on_the_internet():
    from app.core.tools import ToolError
    for bad in ("http://x.com/a.ics", "file:///etc/passwd", "https://127.0.0.1/a.ics", "https://localhost/a.ics"):
        with pytest.raises(ToolError):
            await agenda.connect("x", bad)
    assert agenda.feeds() == []
    with pytest.raises(ToolError):
        agenda.parse(b"<html>hello</html>", clock.today(), clock.today())


# ── noticed, search, recap ──────────────────────────────────────────

async def test_hidden_cards_come_back_later():
    await ok("bills_add", name="Chirie", amount=900, next="mâine")
    key = noticed.cards()[0]["key"]
    await ok("noticed_hide", key=key)
    assert noticed.cards() == []
    clock.advance(timedelta(days=1))
    assert noticed.cards()[0]["key"] == key


async def test_every_button_of_a_card_exists():
    from app.core.tools import REGISTRY
    await ok("bills_add", name="Chirie", amount=900, next="mâine")
    await ok("order_add", what="vază", due="azi")
    await ok("filament_add", name="PLA alb")
    await ok("filament_use", name="PLA alb", left=50)
    await ok("finance_sell", name="tricou", price=50, pending=True, date="2026-12-01")
    await ok("finance_add_debt", person="Mihai", amount=50, direction="owed_to_me")
    get_db().run("UPDATE debts SET date = '2026-11-01'")
    cards = noticed.cards()
    assert len(cards) == 5
    for c in cards:
        for b in c["buttons"]:
            if "tool" in b:
                t = REGISTRY[b["tool"]]
                assert set(b["args"]) <= set(t.params), (c["key"], b)


async def test_search_ignores_accents_and_guards_the_journal():
    await ok("finance_add_transaction", amount=30, direction="out", note="benzină Lukoil")
    await ok("journal_add", text="Am pus benzină și am plecat")
    assert [g["title"] for g in recall.find("BENZINA")] == ["Bani"]
    assert "Jurnal" in [g["title"] for g in recall.find("benzina", journal=True)]
    assert recall.find("%") == [] and recall.find("") == []


async def test_recap_of_an_empty_and_of_a_real_year():
    assert recall.recap("2025")["done"]["count"] == 0
    await ok("life_log", what="am fost la sală")
    await ok("finance_add_transaction", amount=30, direction="out", note="benzină")
    r = recall.recap("2026")
    assert r["money"]["out_minor"] == 3000 and r["gym"] == 1 and len(r["months"]) == 12
    assert "2026" in (await ok("recap", period="2026"))["message"]
    assert not (await call("recap", {"period": "nu"}))["ok"]


# ── the phone shortcut ──────────────────────────────────────────────

def test_say_needs_its_own_key(fresh_env):
    from fastapi.testclient import TestClient
    from app import main
    main.app.state.no_scheduler = True
    main._wrong_pins.clear()
    with TestClient(main.app) as c:
        assert c.post("/api/say", json={"text": "salut"}).status_code == 403
        assert c.post("/api/shortcut", json={}).status_code == 401
        c.post("/api/auth/login", json={"pin": "0000"})
        key = c.post("/api/shortcut", json={}).json()["key"]
        c.cookies.clear()
        assert c.post("/api/say", json={"text": "salut"}, headers={"x-kairo-key": "x"}).status_code == 401
        r = c.post("/api/say", json={"text": "pune lapte pe listă"}, headers={"x-kairo-key": key})
        assert r.text == "Pe lista de cumpărături: lapte."
        assert c.get("/api/today").status_code == 401       # and it opens nothing else
    main._wrong_pins.clear()
