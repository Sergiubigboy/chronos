import json
import zipfile
from datetime import datetime

import pytest

from app.core import clock
from app.core.tools import call
from app.integrations import home_assistant, wled
from app.modules import routines


@pytest.fixture(autouse=True)
def sims():
    w, h = wled.SimWLED(), home_assistant.SimHA()
    wled.set_wled(w)
    home_assistant.set_ha(h)
    yield w, h
    wled.set_wled(None)
    home_assistant.set_ha(None)


async def test_wake_routine_from_one_sentence(fresh_env, sims):
    w, h = sims
    r = await call("routines_wake", {"at": "07:00", "when": "mâine"})
    assert r["ok"] and "06:50" in r["message"]
    assert r["next_at"] == "2026-12-18T06:50:00"
    tl = routines.timeline("2026-12-18")
    steps = tl["items"][0]["steps"]
    assert [s["at"] for s in steps] == ["06:50", "06:50", "07:00", "07:00", "07:04"]
    # simulate the morning
    clock.freeze(datetime(2026, 12, 18, 6, 50))
    rid = routines.due(clock.now())
    assert rid == [r["id"]]
    res = await routines.run_routine(rid[0], speed=0)
    assert w.history[0]["bri"] == 1 and w.history[1]["tt"] == 600 and w.history[1]["bri"] == round(85 * 2.55)
    played = [c for c in h.calls if c["service"] == "music_assistant.play_media"]
    assert played and played[0]["data"]["media_id"] == "Morning Chill"
    vols = [c["data"]["volume_level"] for c in h.calls if c["service"] == "media_player.volume_set"]
    assert vols[0] == 0.08 and abs(vols[-1] - 0.35) < 1e-9
    assert any("Briefing" in line for line in res["log"])
    # one-shot: disabled after running
    assert fresh_env.scalar("SELECT enabled FROM routines WHERE id = ?", (r["id"],)) == 0


async def test_music_falls_back_to_google_assistant(fresh_env, sims):
    _, h = sims
    h.fail_services.add("music_assistant.play_media")
    r = await call("home_music_play", {"query": "Daft Punk"})
    assert r["ok"] and "rezervă" in r["backend"]
    assert h.calls[-1] == {"service": "google_assistant_sdk.send_text_command", "data": {"command": "play Daft Punk on Sergiu speaker"}}


async def test_lights_scene_ac(fresh_env, sims):
    w, h = sims
    assert (await call("home_lights", {"brightness": 50, "color": "albastru"}))["ok"]
    assert w.bri == 127 and w.rgb == (0, 90, 255)
    assert (await call("home_scene", {"name": "seară"}))["ok"]
    await call("home_ac", {"mode": "heat", "temperature": 23})
    assert h.states["climate.ac"]["state"] == "heat"
    st = await call("home_status")
    assert st["simulated"] == {"wled": True, "ha": True}


def test_sun_times_are_plausible(fresh_env):
    from datetime import date
    sr = routines.sun_time(date(2026, 12, 21))
    ss = routines.sun_time(date(2026, 12, 21), "sunset")
    assert "07:40" <= sr.strftime("%H:%M") <= "08:05"
    assert "16:20" <= ss.strftime("%H:%M") <= "16:45"


def _gtfs(path):
    files = {
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nH1,Acasă Nord,46.5500,24.5600\nG1,Spital,46.5600,24.5800\nC1,Centru,46.5450,24.5620\n",
        "routes.txt": "route_id,route_short_name\nR23,23\nR44,44\n",
        "trips.txt": "route_id,service_id,trip_id,trip_headsign\nR23,WK,T1,Spital\nR23,WK,T2,Spital\nR44,WE,T3,Spital\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                        "WK,1,1,1,1,1,0,0,20260101,20271231\nWE,0,0,0,0,0,1,1,20260101,20271231\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                          "T1,10:05:00,10:05:00,H1,1\nT1,10:15:00,10:15:00,G1,2\n"
                          "T2,17:20:00,17:20:00,H1,1\nT2,17:31:00,17:31:00,G1,2\n"
                          "T3,10:10:00,10:10:00,H1,1\nT3,10:20:00,10:20:00,G1,2\n",
    }
    with zipfile.ZipFile(path, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)


async def test_transit_next_and_leave_by(fresh_env, tmp_path):
    from app.core.config import get_settings
    from app.modules import transit
    s = get_settings()
    cfg_dir = s.data_dir / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "bus_config.json").write_text(json.dumps({
        "home": {"lat": 46.5501, "lon": 24.5601}, "origins": [{"stop_id": "H1"}],
        "destinations": {"sala": {"label": "Sala", "aliases": ["gym"], "lat": 46.5605, "lon": 24.5805, "stops": [{"stop_id": "G1"}]}}}))
    _gtfs(tmp_path / "g.zip")
    s.gtfs_path = str(tmp_path / "g.zip")
    transit._index = None
    clock.freeze(datetime(2026, 12, 17, 10, 0))  # Thursday
    r = await call("transit_next", {"destination": "gym"})
    assert r["ok"] and r["options"][0]["route"] == "23" and r["options"][0]["departs"] == "10:05"
    assert r["walk_min"] > 20 and not r["walk_better"]
    lb = await call("transit_leave_by", {"destination": "sala", "arrive_by": "18:00", "create_commitment": True})
    # walking (~32 min) lets him leave later than the 17:20 bus, so walking wins
    assert lb["leave"] == "17:28" and lb["walk"] and lb["commitment_id"]


def test_old_chronos_env_names_are_understood(tmp_path):
    from app.core.config import Settings
    f = tmp_path / "old.env"
    f.write_text("HA_URL=http://10.0.0.2:8123/api/services/google_assistant_sdk/send_text_command\n"
                 "WLED_IP_MAIN=10.0.0.11\nWLED_IP_FLOOR=10.0.0.10\nTELEGRAM_CHAT_ID=42\n")
    s = Settings(_env_file=str(f))
    assert s.ha_url == "http://10.0.0.2:8123"
    assert s.wled_url == "http://10.0.0.11,http://10.0.0.10"
    assert s.telegram_owner_id == 42


async def test_wled_group_survives_one_offline_strip():
    from app.integrations import wled

    class Ok:
        async def set(self, **kw):
            return {"on": True}

    class Down:
        async def set(self, **kw):
            raise wled.httpx.ConnectError("down")

    g = wled.WLEDGroup([])
    g.strips = [Down(), Ok()]
    assert (await g.set(on=True)) == {"on": True}
