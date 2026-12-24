"""What Kairo does without being told: automations he offers, payments from the phone, notes from last night's talk."""
from datetime import datetime, timedelta

import pytest

from app.core import clock
from app.core.db import get_db
from app.core.tools import ToolContext, call
from app.modules import agenda, autopilot, noticed, phone, rules
from app.scheduler import rituals

NOW = datetime(2026, 12, 17, 10, 0)


@pytest.fixture(autouse=True)
def tools():
    from app.core.tools import load_all
    load_all()


async def by_hand(when: datetime, tool: str, args: dict, arrived: datetime | None = None):
    if arrived:
        clock.freeze(arrived)
        autopilot.presence("arrive")
    clock.freeze(when)
    assert (await call(tool, args, ToolContext(channel="web")))["ok"]


def offers():
    clock.freeze(NOW)
    return autopilot.suggestions()


async def test_same_light_every_evening_becomes_an_offer_then_a_rule():
    for d in range(1, 5):
        await by_hand(NOW.replace(hour=22, minute=10 + d) - timedelta(days=d), "home_scene", {"name": "Seara"})
    assert offers() == []                                          # four evenings can be chance
    await by_hand(NOW.replace(hour=22, minute=30) - timedelta(days=5), "home_lights_mood", {"mood": "seară"})
    o = offers()[0]
    assert o["title"] == "Pe la 22:15 pui lumina „seara”" and o["rule"]["at"] == "22:15" and "5 din ultimele 14 zile" in o["text"]
    card = next(c for c in noticed.cards() if c["key"] == "auto:scene:seara")
    assert (await call(card["buttons"][0]["tool"], card["buttons"][0]["args"]))["ok"]
    assert rules.all_()[0]["when"].startswith("la ora 22:15") and offers() == []


async def test_after_arriving_and_only_in_that_part_of_the_day():
    for d in range(1, 5):
        at = NOW.replace(hour=18, minute=d * 10) - timedelta(days=d)
        await by_hand(at + timedelta(minutes=2), "home_lights", {"on": True, "color": "cald", "brightness": 70}, arrived=at)
    o = offers()[0]
    assert o["rule"]["event"] == "arrive" and o["rule"]["after"] == "17:40" and o["rule"]["before"] == "19:10"
    assert (await call("rules_add", o["rule"]))["ok"]


async def test_scattered_gestures_dimming_and_rules_teach_nothing():
    for d in range(1, 9):
        await by_hand(NOW.replace(hour=(7 + 2 * d) % 24) - timedelta(days=d), "home_scene", {"name": "film"})
        await by_hand(NOW.replace(hour=21) - timedelta(days=d), "home_lights", {"brightness": 40})
    assert offers() == []
    before = get_db().scalar("SELECT COUNT(*) FROM home_log")
    from app.modules import actions
    await actions.run([{"type": "scene", "name": "seara"}, {"type": "lights", "on": False}])
    assert get_db().scalar("SELECT COUNT(*) FROM home_log") == before


async def test_a_refused_offer_stays_refused():
    for d in range(1, 7):
        await by_hand(NOW.replace(hour=23, minute=55) - timedelta(days=d) + timedelta(minutes=d * 3), "home_lights", {"on": False})
    assert offers()[0]["title"].startswith("Pe la 00:")            # midnight does not split it
    await call("noticed_hide", {"key": "auto:lights:off"})
    clock.freeze(NOW + timedelta(days=1))
    assert not [c for c in noticed.cards() if c["key"].startswith("auto:")]


# ── tomorrow morning ────────────────────────────────────────────────

async def test_early_start_without_an_alarm():
    get_db().insert("calendar_events", {"feed": "g", "day": "2026-12-18", "start": "2026-12-18T08:00:00", "end": "2026-12-18T10:00:00", "title": "Curs"})
    assert agenda.events(NOW.date() + timedelta(days=1))
    assert not [c for c in noticed.cards() if c["key"].startswith("wake")]      # not in the morning before
    clock.freeze(NOW.replace(hour=20))
    c = noticed.cards()[0]
    assert c["title"] == "Mâine începi la 08:00" and c["buttons"][0]["label"] == "Trezește-mă la 06:30"
    assert (await call(c["buttons"][0]["tool"], c["buttons"][0]["args"]))["ok"]
    assert not [c for c in noticed.cards() if c["key"].startswith("wake")]


# ── the phone ───────────────────────────────────────────────────────

@pytest.mark.parametrize("title, text, want", [
    ("BT Pay", "Ai plătit 45,50 RON la LIDL 0123 cu cardul Visa", ("out", 4550, "RON", "LIDL")),
    ("Revolut", "Paid RON 1,234.50 at eMAG", ("out", 123450, "RON", "eMAG")),
    ("Kaufland", "Tranzacție de 1.234,5 lei. Sold: 200 lei", ("out", 123450, "RON", "Kaufland")),
    ("George", "Ai primit 200 RON de la Mihai Pop", ("in", 20000, "RON", "Mihai Pop")),
    ("Revolut", "You spent €12.99 at Steam", ("out", 1299, "EUR", "Steam")),
    ("BT", "Codul tău pentru plata de 45 RON este 123456", None),
    ("BT", "Plata de 45 RON la LIDL a fost respinsă: fonduri insuficiente", None),
    ("BT", "Ofertă: 20% reducere la plata de 100 lei", None),
    ("Revolut", "Vremea e frumoasă", None),
    ("Magazin", "Produsul costă acum 99 lei", None),
])
def test_reading_a_bank_notification(title, text, want):
    got = phone.read(title, text)
    assert (got and (got["direction"], got["amount_minor"], got["currency"], got["merchant"])) == want


def test_wallet_gives_a_bare_number():
    assert phone.read("", "45.50", "Lidl")["amount_minor"] == 4550


async def test_one_payment_is_one_movement_however_many_say_it():
    live = lambda: get_db().all("SELECT * FROM transactions WHERE deleted_at IS NULL AND kind = 'normal'")  # noqa: E731
    assert phone.receive("BT Pay", "Ai plătit 45 RON la LIDL")["noted"]
    assert not phone.receive(merchant="Lidl", text="45,00 RON", card="Visa")["noted"]      # Wallet says it too
    r = await call("finance_add_transaction", {"amount": 45, "direction": "out", "note": "filament PETG"})
    assert "de pe telefon" in r["message"] and len(live()) == 1 and live()[0]["note"] == "filament PETG"
    await call("finance_undo_last")
    assert live()[0]["note"] == "LIDL"
    clock.advance(timedelta(hours=1))
    await call("finance_add_transaction", {"amount": 30, "direction": "out", "note": "benzină"})
    assert not phone.receive("BT Pay", "Ai plătit 30 RON la OMV")["noted"] and len(live()) == 2
    await call("finance_add_transaction", {"amount": 30, "direction": "out", "note": "cafea"})    # a second, different 30
    assert len(live()) == 3


async def test_a_phone_payment_closes_its_bill():
    from app.modules import bills
    await call("bills_add", {"name": "Netflix", "amount": 40, "next": "pe 18"})
    phone.receive("Revolut", "Ai plătit 40 RON la Netflix.com")
    assert bills.active()[0]["next_date"] == "2027-01-18"


def test_phone_needs_the_key(fresh_env):
    from fastapi.testclient import TestClient
    from app import main
    main._wrong_pins.clear()
    with TestClient(main.app) as c:
        assert c.post("/api/phone", json={"title": "BT", "text": "Ai plătit 45 RON la Lidl"}).status_code == 403
        c.post("/api/auth/login", json={"pin": "0000"})
        key = c.post("/api/shortcut", json={}).json()["key"]
        c.cookies.clear()
        assert c.post("/api/phone", json={"text": "x"}, headers={"x-kairo-key": "no"}).status_code == 401
        assert c.post("/api/phone", json={"title": "BT", "text": "Ai plătit 45 RON la Lidl"}, headers={"x-kairo-key": key}).json()["noted"]
    main._wrong_pins.clear()


# ── last night's conversation ───────────────────────────────────────

def test_the_nightly_answer_is_split():
    items, s = rituals._split("NOTAT:\n- Ziua mamei, 8 martie.\n- Netflix, 40 lei.\nREZUMAT: Am vorbit despre rame.")
    assert items == ["Ziua mamei, 8 martie.", "Netflix, 40 lei."] and s == "Am vorbit despre rame."
    assert rituals._split("NOTAT: nimic\nREZUMAT: Liniște.") == ([], "Liniște.")
    assert rituals._split("Doar un text.") == ([], "Doar un text.") and rituals._split(None) == ([], "")


def test_what_was_noted_at_night_is_shown():
    get_db().kv_set("reflect.last", {"day": "2026-12-17", "items": ["Ziua mamei, 8 martie."]})
    assert [c["text"] for c in noticed.cards()] == ["Ziua mamei, 8 martie."]
    clock.advance(timedelta(days=1))
    assert noticed.cards() == []
