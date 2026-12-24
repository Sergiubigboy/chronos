"""The 3D printer: what the reports mean, and which messages leave."""
from datetime import timedelta

import pytest

from app.core import clock, prefs
from app.core.db import get_db
from app.core.tools import ToolError, call
from app.integrations import bambu
from app.modules import printer


@pytest.fixture(autouse=True)
def linked():
    get_db().kv_set("printer.config", {"host": "192.168.1.9", "serial": "00M00A000000000", "code": "abcd1234", "name": "X2D"})
    printer._raw.clear()
    printer._cancelled, printer._shown = False, ()
    printer.on_link(True, "")
    yield
    printer._raw.clear()
    printer.on_link(False, "")


def said() -> list[str]:
    return [r["text"] for r in get_db().all("SELECT text FROM messages WHERE channel = 'scheduler' ORDER BY id")]


def report(state=None, **kw):
    printer.on_report({**({"gcode_state": state} if state else {}), **kw})


def start(job="Suport căști.gcode.3mf"):
    report("IDLE", subtask_name="", print_error=0)
    report("PREPARE", subtask_name=job, mc_percent=0)
    report("RUNNING")


async def test_progress_from_partial_reports():
    start()
    report(mc_percent=43, mc_remaining_time=72)
    r = await call("printer_status")
    assert r["message"] == "„Suport căști”: 43%, mai are 1 h 12 min, gata pe la 11:12."
    assert printer.glance()["line"] == "43%, gata pe la 11:12"
    assert "Suport căști" in printer.context()
    assert said() == []


async def test_finish_is_said_once_with_how_long_it_took():
    start()
    clock.advance(timedelta(hours=3, minutes=5))
    report("FINISH", mc_percent=100)
    report("FINISH", mc_percent=100)
    assert said() == ["Gata la imprimantă: „Suport căști”. A durat 3 h 5 min."]
    assert (await call("printer_status"))["recent"][0]["result"] == "gata"
    clock.advance(timedelta(hours=7))
    assert printer.glance() is None


def test_finish_while_kairo_was_restarting_is_still_said():
    start()
    printer._raw.clear()
    report("FINISH", subtask_name="Suport căști", mc_percent=100)
    assert len(said()) == 1


def test_an_old_finished_print_is_not_news():
    report("FINISH", subtask_name="ceva vechi", mc_percent=100)
    assert said() == [] and printer.glance() is None


def test_pause_and_error_are_said():
    start()
    report("PAUSE", mc_percent=20)
    report("RUNNING")
    report("FAILED", mc_percent=31)
    assert "pauză la 20%" in said()[0] and "eroare la 31%" in said()[1] and len(said()) == 2


def test_a_print_he_cancels_is_not_an_error():
    start()
    report(print_error=printer.CANCELLED)
    report("FAILED", print_error=0)
    assert said() == [] and get_db().kv_get("printer.history")[0]["result"] == "oprită"
    start("alta")
    report("FAILED")
    assert len(said()) == 1  # the cancel does not hide the next failure


def test_notifications_can_be_turned_off():
    prefs.set_pref("printer_notify", False)
    start()
    report("FINISH")
    assert said() == [] and get_db().kv_get("printer.history")


def test_silent_mid_print_shows_on_today():
    start()
    printer.on_link(False, "lost")
    assert printer.glance()["was_printing"] and not printer.glance()["online"]


def test_announcement_is_parsed_and_must_be_local():
    msg = ("NOTIFY * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nLocation: {}\r\nNT: urn:bambulab-com:device:3dprinter:1\r\n"
           "USN: 00M00A000000000\r\nDevName.bambu.com: Atelier\r\n\r\n")
    assert bambu.parse_announcement(msg.format("192.168.1.9").encode()) == {
        "host": "192.168.1.9", "serial": "00M00A000000000", "name": "Atelier"}
    assert bambu.parse_announcement(msg.format("8.8.8.8").encode()) is None
    assert bambu.parse_announcement(b"\xff\x00junk") is None


async def test_bad_details_are_refused_before_connecting():
    for host, serial, code in (("8.8.8.8", "00M00A000000000", "abcd1234"), ("192.168.1.9", "x", "abcd1234"),
                               ("192.168.1.9", "00M00A000000000", "")):
        with pytest.raises(ToolError):
            await printer.connect(host, serial, code)


async def test_not_linked():
    get_db().kv_set("printer.config", None)
    r = await call("printer_status")
    assert not r["ok"] and "Setări" in r["message"]
