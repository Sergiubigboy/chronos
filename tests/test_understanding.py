"""How plain Romanian sentences are read: hours, money, journal, promises."""
from datetime import date, datetime

import pytest

from app.agent import observe
from app.agent.quickparse import parse
from app.core.match import best, make_key, same_thing
from app.core.tools import ToolError
from app.core.when import parse_when

TODAY, TOMORROW, FRIDAY = date(2026, 12, 17), date(2026, 12, 18), date(2026, 12, 18)  # Thursday 10:00


@pytest.mark.parametrize("said,day,at", [
    ("mâine la 8 dimineața", TOMORROW, "08:00"),
    ("mâine dimineață la 8", TOMORROW, "08:00"),
    ("la 8 seara", TODAY, "20:00"),
    ("diseară la 8", TODAY, "20:00"),
    ("vineri la 5 după-amiaza", FRIDAY, "17:00"),
    ("vineri după-amiază pe la 5", FRIDAY, "17:00"),
    ("peste o oră", TODAY, "11:00"),
    ("peste o jumătate de oră", TODAY, "10:30"),
    ("peste o oră și jumătate", TODAY, "11:30"),
    ("peste două ore", TODAY, "12:00"),
    ("în 20 de minute", TODAY, "10:20"),
    ("peste 45", TODAY, "10:45"),
    ("la 7 jumate", TODAY, "19:30"),
    ("la 7 și jumătate", TODAY, "19:30"),
    ("mâine la 8 fără un sfert", TOMORROW, "07:45"),
    ("mâine la opt", TOMORROW, "08:00"),
    ("mâine la 3", TOMORROW, "15:00"),
    ("mâine la 03:00", TOMORROW, "03:00"),
    ("la prânz la 1", TODAY, "13:00"),
    ("luni la 9", date(2026, 12, 21), "09:00"),
    ("pe 5 ianuarie la 12", date(2027, 1, 5), "12:00"),
    ("2026-12-20T18:30", date(2026, 12, 20), "18:30"),
    ("08:00", TOMORROW, "08:00"),
])
def test_hours_as_people_say_them(said, day, at):
    d, t, _ = parse_when(said)
    assert (d, t.strftime("%H:%M")) == (day, at) and t.date() == day


def test_days_without_an_hour_and_windows():
    assert parse_when("peste 3 zile")[:2] == (date(2026, 12, 20), None)
    assert parse_when("peste o săptămână")[:2] == (date(2026, 12, 24), None)
    d, a, b = parse_when("diseară")
    assert (d, a.hour, b.hour) == (TODAY, 18, 22)
    from app.core import clock
    clock.freeze(datetime(2026, 12, 17, 19, 0))
    assert parse_when("diseară")[1] == datetime(2026, 12, 17, 19, 5)  # it has begun already


@pytest.mark.parametrize("said", ["mai încolo", "am dat 45 lei", "nu știu", "ok", "la 27", "când pot"])
def test_what_is_not_an_hour_is_refused(said):
    with pytest.raises(ToolError):
        parse_when(said)


def test_past_hours_stay_in_the_past():
    from app.core import clock
    clock.freeze(datetime(2026, 12, 17, 21, 0))
    assert parse_when("azi la 9", past=True)[1] == datetime(2026, 12, 17, 9, 0)
    assert parse_when("la 6", past=True)[1] == datetime(2026, 12, 17, 18, 0)
    assert parse_when("ieri la 18", past=True)[1] == datetime(2026, 12, 16, 18, 0)


@pytest.mark.parametrize("a,b,same", [
    ("am cumpărat lapte", "Cumpăr bilete", False),
    ("am cumpărat biletele", "Cumpăr bilete", True),
    ("am luat bilete", "Cumpăr bilete", True),
    ("am sunat la contabil", "Sun la contabil", True),
    ("am terminat site-ul", "Lucrez la site", True),
    ("am printat 3 suporturi", "Termin designul pentru suport", False),
    ("am fost la sală", "Sală – picioare", True),
])
def test_same_thing(a, b, same):
    assert same_thing(make_key(a), make_key(b)) is same


def test_the_best_match_wins_not_the_first():
    rows = [{"key": make_key(t)} for t in ("Sun la bancă pentru card", "Card nou pentru sală", "Sală")]
    assert best(make_key("am fost la sală"), rows) is rows[2]


@pytest.mark.parametrize("text", [
    "am făcut 10 flotări", "am luat trenul la 18", "am luat 3 bilete la film", "am primit 2 colete",
    "anulează sala de mâine", "am 45 kg de filament", "jurnalul de ieri ce zice", "am dat 3 ture de parc",
    "scrie în jurnalul de ieri ceva", "am 80 de pagini de citit",
])
def test_not_every_number_is_money(text):
    assert parse(text) is None


@pytest.mark.parametrize("text,amount,note", [
    ("am dat 1.500 pe laptop", 1500, "laptop"), ("am dat 1.500,50 lei pe laptop", 1500.5, "laptop"),
    ("am plătit 12.000 lei la dentist", 12000, "dentist"), ("am dat 1 200 lei pe chirie", 1200, "chirie"),
    ("am dat 45 pe filament", 45, "filament"), ("am cheltuit 12.50 la kebab", 12.5, "kebab"),
])
def test_amounts_in_romanian_style(text, amount, note):
    tool, args = parse(text)
    assert tool == "finance_add_transaction" and (args["amount"], args["note"]) == (amount, note)


def test_long_journal_keeps_its_lines():
    body = "Azi a fost lung.\n\n" + "Am lucrat mult la site și a ieșit bine. " * 8
    assert parse("Jurnal: " + body) == ("journal_add", {"text": body.strip()})
    assert parse("notează în jurnal că am terminat")[1]["text"] == "am terminat"


@pytest.mark.parametrize("text", ["Mâine o să plouă.", "Nu trebuie să merg mâine la curs.", "Mâine trebuie să merg la curs?",
                                  "Mâine n-o să fac nimic."])
def test_weather_and_negations_are_not_promises(text):
    assert observe.read(text) == []


def test_until_the_23rd_is_a_date(fresh_env):
    from datetime import date, datetime

    from app.core import clock
    from app.core.when import parse_when
    clock.freeze(datetime(2026, 12, 20, 11, 0))
    for said in ("până în 23", "pe 23", "in 23"):
        assert parse_when(said) == (date(2026, 12, 23), None, None), said
    assert parse_when("pe 5")[0] == date(2027, 1, 5)
    assert parse_when("pe 23 la 18")[1] == datetime(2026, 12, 23, 18, 0)
    assert parse_when("până la 23")[1] == datetime(2026, 12, 20, 23, 0)
    assert parse_when("în 20 de minute")[1] == datetime(2026, 12, 20, 11, 20)
    assert parse_when("pe la 8")[1].hour in (8, 20)
