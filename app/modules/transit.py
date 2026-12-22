"""Buses in Târgu Mureș from the static GTFS feed (transportlocal.ro).

Same idea as the old app, rewritten: direct connections home → destination are
pre-computed once into a compact JSON cache; queries sort by ARRIVAL time at the destination
(including the walk from the stop) and always compare with walking.

Config: data/config/bus_config.json (personal: home + destinations; not in git).
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import logging
import math
import time
import unicodedata
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from app.core import clock
from app.core.config import get_settings
from app.core.tasks import spawn
from app.core.tools import ToolContext, ToolError, tool
from app.core.when import parse_when

log = logging.getLogger("kairo.transit")
GTFS_URL = "https://new.transportlocal.ro/live/gtfs.zip"
WALK_M_PER_MIN = 80.0
WALK_DETOUR = 1.3
MAX_AGE_DAYS = 7


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().strip()


def dist_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def walk_min(a, b) -> int:
    return max(1, round(dist_m(a, b) * WALK_DETOUR / WALK_M_PER_MIN))


def config_path() -> Path:
    return get_settings().data_dir / "config" / "bus_config.json"


def load_config() -> dict:
    p = config_path()
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def gtfs_zip_path() -> Path:
    s = get_settings()
    if s.gtfs_path and not s.gtfs_path.startswith("http"):
        return Path(s.gtfs_path)
    return s.data_dir / "transit" / "gtfs.zip"


def download_gtfs(force: bool = False) -> Path:
    p = gtfs_zip_path()
    if p.exists() and not force and time.time() - p.stat().st_mtime < MAX_AGE_DAYS * 86400:
        return p
    url = get_settings().gtfs_path if get_settings().gtfs_path.startswith("http") else GTFS_URL
    p.parent.mkdir(parents=True, exist_ok=True)
    r = httpx.get(url, timeout=60, follow_redirects=True)
    r.raise_for_status()
    tmp = p.with_suffix(".new")
    tmp.write_bytes(r.content)
    with zipfile.ZipFile(tmp) as z:     # a broken download never replaces a good one
        z.getinfo("stop_times.txt")
    tmp.replace(p)
    return p


async def refresh() -> None:
    """Nightly: fetch the timetable again when it is a week old, and rebuild the index away from the event loop."""
    if not load_config() and not gtfs_zip_path().exists():
        return
    try:
        await asyncio.to_thread(download_gtfs)
        if load_config():
            await asyncio.to_thread(get_index)
        for old in sorted((get_settings().data_dir / "transit").glob("index_*.json"), key=lambda f: f.stat().st_mtime)[:-2]:
            old.unlink()
    except Exception as e:  # noqa: BLE001
        log.warning("timetable: %s", e)


def _secs(hms: str) -> int:
    h, m, s = (int(x) for x in hms.strip().split(":"))
    return h * 3600 + m * 60 + s


def _read(z: zipfile.ZipFile, name: str) -> list[dict]:
    if name not in z.namelist():
        return []
    return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig")))


def _services(calendar: list[dict], cal_dates: list[dict]) -> tuple[dict, list]:
    """Which days each service runs, and the days that differ."""
    week = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    return ({c["service_id"]: {"days": [int(c[d]) for d in week], "start": c["start_date"], "end": c["end_date"]} for c in calendar},
            [[c["service_id"], c["date"], int(c["exception_type"])] for c in cal_dates])


def build_index(zip_path: Path, cfg: dict) -> dict:
    """Pre-compute every direct connection origin stop → destination stop."""
    with zipfile.ZipFile(zip_path) as z:
        stops = {r["stop_id"]: r for r in _read(z, "stops.txt")}
        routes = {r["route_id"]: r.get("route_short_name") or r.get("route_long_name") or r["route_id"] for r in _read(z, "routes.txt")}
        trips = {r["trip_id"]: r for r in _read(z, "trips.txt")}
        calendar = _read(z, "calendar.txt")
        cal_dates = _read(z, "calendar_dates.txt")
        by_trip: dict[str, list] = {}
        for r in _read(z, "stop_times.txt"):
            by_trip.setdefault(r["trip_id"], []).append(
                (int(r["stop_sequence"]), r["stop_id"], _secs(r["departure_time"] or r["arrival_time"]),
                 _secs(r["arrival_time"] or r["departure_time"])))
    home = (cfg["home"]["lat"], cfg["home"]["lon"])

    def stop_ll(sid):
        s = stops.get(sid)
        return (float(s["stop_lat"]), float(s["stop_lon"])) if s else None

    origins = {}
    for o in cfg.get("origins", []):
        ll = stop_ll(o["stop_id"])
        if ll:
            origins[o["stop_id"]] = o.get("walk_min") or walk_min(home, ll)
    dests = {}
    for key, d in cfg.get("destinations", {}).items():
        dll = (d["lat"], d["lon"])
        dests[key] = {"label": d.get("label", key), "aliases": d.get("aliases", []), "lat": d["lat"], "lon": d["lon"],
                      "walk_direct_min": walk_min(home, dll),
                      "stops": {s["stop_id"]: s.get("walk_min") or walk_min(stop_ll(s["stop_id"]) or dll, dll)
                                for s in d.get("stops", []) if stop_ll(s["stop_id"])}}
    conns: dict[str, list] = {k: [] for k in dests}
    for tid, st in by_trip.items():
        st.sort()
        trip = trips.get(tid, {})
        for i, (seq, sid, dep, _) in enumerate(st):
            if sid not in origins:
                continue
            for key, d in dests.items():
                for seq2, sid2, _, arr2 in st[i + 1:]:
                    if sid2 in d["stops"]:
                        conns[key].append([trip.get("service_id", ""), routes.get(trip.get("route_id"), "?"),
                                           trip.get("trip_headsign", ""), sid, dep, sid2, arr2])
                        break
    services, exceptions = _services(calendar, cal_dates)
    return {"stops": {k: stops[k]["stop_name"] for k in set(origins) | {s for d in dests.values() for s in d["stops"]}},
            "origins": origins, "dests": dests, "conns": conns, "services": services, "exceptions": exceptions,
            "home": list(home)}


_index: dict | None = None
_fetching: asyncio.Task | None = None
_index_key: str | None = None


def get_index() -> dict:
    global _index, _index_key
    cfg = load_config()
    if not cfg:
        raise ToolError("Nu am configurat stațiile (data/config/bus_config.json).")
    zp = gtfs_zip_path()
    if not zp.exists():
        global _fetching
        try:
            asyncio.get_running_loop()
        except RuntimeError:        # already in a worker thread: wait for it
            zp = download_gtfs()
        else:                       # answering a request: never block it on a download
            if _fetching is None or _fetching.done():
                _fetching = spawn(refresh())
            raise ToolError("Aduc acum programul autobuzelor. Încearcă peste un minut.")
    key = hashlib.sha1((json.dumps(cfg, sort_keys=True) + str(zp.stat().st_mtime)).encode()).hexdigest()
    if _index_key == key and _index:
        return _index
    cache = get_settings().data_dir / "transit" / f"index_{key[:12]}.json"
    if cache.exists():
        _index = json.loads(cache.read_text())
    else:
        _index = build_index(zp, cfg)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(_index))
    _index_key = key
    return _index


def active_services(idx: dict, d: date) -> set[str]:
    ds = d.strftime("%Y%m%d")
    out = {sid for sid, s in idx["services"].items() if s["days"][d.weekday()] and s["start"] <= ds <= s["end"]}
    for sid, day, typ in idx["exceptions"]:
        if day == ds:
            (out.add if typ == 1 else out.discard)(sid)
    return out


def find_dest(idx: dict, name: str) -> str:
    n = _norm(name)
    for k, d in idx["dests"].items():
        if n == _norm(k) or n in [_norm(a) for a in d["aliases"]] or n in _norm(d["label"]):
            return k
    for k, d in idx["dests"].items():
        if _norm(k) in n or any(_norm(a) in n for a in d["aliases"]):
            return k
    raise ToolError(f"Nu știu destinația „{name}”. Am: {', '.join(idx['dests'])}.")


def options(dest: str, at: datetime | None = None, n: int = 3) -> dict:
    idx = get_index()
    key = find_dest(idx, dest)
    d = idx["dests"][key]
    at = at or clock.now()
    svc = active_services(idx, at.date())
    now_s = at.hour * 3600 + at.minute * 60
    rows = []
    seen = set()
    for service, route, head, o_sid, dep, d_sid, arr in idx["conns"][key]:
        if service not in svc:
            continue
        leave = dep - idx["origins"][o_sid] * 60
        if leave < now_s:
            continue
        arrive = arr + d["stops"][d_sid] * 60
        sig = (route, dep)
        if sig in seen:
            continue
        seen.add(sig)
        rows.append({"route": route, "headsign": head, "from": idx["stops"][o_sid], "to": idx["stops"][d_sid],
                     "leave_s": leave, "dep_s": dep, "arrive_s": arrive})
    rows.sort(key=lambda r: (r["arrive_s"], r["leave_s"]))
    best = rows[:n]

    def hm(s):
        return f"{(s // 3600) % 24:02d}:{(s // 60) % 60:02d}"
    for r in best:
        r.update(leave=hm(r["leave_s"]), departs=hm(r["dep_s"]), arrives=hm(r["arrive_s"]),
                 wait_min=(r["leave_s"] - now_s) // 60)
    walk = d["walk_direct_min"]
    walk_arrive = hm(now_s + walk * 60)
    return {"dest": key, "label": d["label"], "options": best, "walk_min": walk, "walk_arrives": walk_arrive,
            "walk_better": not best or best[0]["arrive_s"] >= now_s + walk * 60}


@tool("transit_next", "Următoarele autobuze spre o destinație (sală, centru, școală…), sortate după ora de sosire, comparate cu mersul pe jos.",
      {"destination": {"type": "string"}, "at": {"type": "string", "description": "HH:MM, implicit acum"}},
      required=["destination"], fast=True)
def next_bus(destination: str, at: str | None = None) -> dict:
    when = None
    if at:
        when = parse_when(at)[1] or clock.now()
    o = options(destination, when)
    if not o["options"]:
        return {**o, "message": f"Nu mai e autobuz direct spre {o['label']}. Pe jos: {o['walk_min']} min."}
    b = o["options"][0]
    msg = (f"Linia {b['route']} din {b['from']} la {b['departs']} (pleci la {b['leave']}), ajungi {b['arrives']}. "
           f"Pe jos: {o['walk_min']} min, ajungi {o['walk_arrives']}.")
    if o["walk_better"]:
        msg += " Mai repede pe jos."
    return {**o, "message": msg}


_network: tuple[float, dict] | None = None


def network() -> dict:
    """The whole timetable, for trips between any two stops. Kept in memory until the feed changes."""
    global _network
    zp = gtfs_zip_path()
    if not zp.exists():
        zp = download_gtfs()
    stamp = zp.stat().st_mtime
    if _network and _network[0] == stamp:
        return _network[1]
    with zipfile.ZipFile(zp) as z:
        stops = {r["stop_id"]: r["stop_name"] for r in _read(z, "stops.txt")}
        routes = {r["route_id"]: r.get("route_short_name") or r.get("route_long_name") or r["route_id"] for r in _read(z, "routes.txt")}
        trips = {r["trip_id"]: (r.get("service_id", ""), routes.get(r.get("route_id"), "?")) for r in _read(z, "trips.txt")}
        times: dict[str, list] = {}
        for r in _read(z, "stop_times.txt"):
            times.setdefault(r["trip_id"], []).append((int(r["stop_sequence"]), r["stop_id"], _secs(r["departure_time"] or r["arrival_time"])))
        services, exceptions = _services(_read(z, "calendar.txt"), _read(z, "calendar_dates.txt"))
    for st in times.values():
        st.sort()
    _network = (stamp, {"stops": stops, "trips": trips, "times": times, "services": services, "exceptions": exceptions})
    return _network[1]


def find_stops(stops: dict[str, str], name: str) -> set[str]:
    """Stops whose name has all the words he said ("piata mare" finds "Piața Mare 2")."""
    words = [w[:6] for w in _norm(name).replace("-", " ").split() if len(w) > 2 and w not in ("statia", "autobuz")]
    hit = {sid for sid, n in stops.items() if words and all(w in _norm(n) for w in words)}
    if hit:
        return hit
    some = sorted({n for n in stops.values() if any(w in _norm(n) for w in words)})
    raise ToolError(f"Nu găsesc stația „{name}”." + (f" Poate: {', '.join(some[:6])}?" if some else ""))


def _hm(s: int) -> str:
    return f"{(s // 3600) % 24:02d}:{(s // 60) % 60:02d}"


def _between(origin: str, destination: str, when: datetime) -> dict:
    net = network()
    a, b = find_stops(net["stops"], origin), find_stops(net["stops"], destination)
    svc, now_s, rows = active_services(net, when.date()), when.hour * 3600 + when.minute * 60, {}
    for tid, st in net["times"].items():
        service, route = net["trips"].get(tid, ("", "?"))
        if service not in svc:
            continue
        start = None
        for _, sid, t in st:
            if sid in a:
                start = (sid, t)        # the last matching stop before the destination: the shortest ride
            elif sid in b and start and start[1] >= now_s:
                rows.setdefault((route, start[1]), (t, {"route": route, "from": net["stops"][start[0]], "to": net["stops"][sid],
                                                        "departs": _hm(start[1]), "arrives": _hm(t)}))
                break
    best = [r for _, r in sorted(rows.values(), key=lambda x: x[0])[:4]]
    if not best:
        return {"options": [], "message": f"Nu mai găsesc un autobuz direct de la {origin} la {destination} în ziua aceea."}
    f = best[0]
    later = ", ".join(f"{r['route']} la {r['departs']}" for r in best[1:])
    return {"options": best, "message": f"Linia {f['route']} din {f['from']} la {f['departs']}, ajunge la {f['to']} la {f['arrives']}."
                                        + (f" Apoi: {later}." if later else "")}


@tool("transit_between", "Autobuzul direct între oricare două stații din oraș („de la gară la piață”).",
      {"origin": {"type": "string"}, "destination": {"type": "string"},
       "at": {"type": "string", "description": "de la ce oră, implicit acum"}}, required=["origin", "destination"], fast=True)
async def between(origin: str, destination: str, at: str | None = None) -> dict:
    when = (parse_when(at)[1] if at else None) or clock.now()
    try:
        return await asyncio.to_thread(_between, origin, destination, when)
    except httpx.HTTPError as e:
        raise ToolError("Nu pot aduce acum programul autobuzelor.") from e


@tool("transit_leave_by", "Când plec ca să ajung la o destinație la o oră dată. Poate crea un plan „pleacă”.",
      {"destination": {"type": "string"}, "arrive_by": {"type": "string", "description": "HH:MM"},
       "create_commitment": {"type": "boolean"}}, required=["destination", "arrive_by"], fast=True)
def leave_by(destination: str, arrive_by: str, create_commitment: bool = False, ctx: ToolContext | None = None) -> dict:
    idx = get_index()
    key = find_dest(idx, destination)
    d = idx["dests"][key]
    t = parse_when(arrive_by, day=clock.today().isoformat())[1]
    if not t:
        raise ToolError(f"Nu înțeleg ora „{arrive_by}”.")
    target = t.hour * 3600 + t.minute * 60
    today = clock.today()
    svc = active_services(idx, today)
    best = None
    for service, route, head, o_sid, dep, d_sid, arr in idx["conns"][key]:
        if service not in svc:
            continue
        arrive = arr + d["stops"][d_sid] * 60
        if arrive <= target:
            leave = dep - idx["origins"][o_sid] * 60
            if not best or leave > best["leave_s"]:
                best = {"route": route, "leave_s": leave, "dep_s": dep, "arrive_s": arrive, "from": idx["stops"][o_sid]}
    walk_leave = target - d["walk_direct_min"] * 60
    use_walk = not best or walk_leave >= best["leave_s"]
    leave_s = walk_leave if use_walk else best["leave_s"]
    leave = datetime.combine(today, datetime.min.time()) + timedelta(seconds=leave_s)
    how = f"pe jos ({d['walk_direct_min']} min)" if use_walk else \
        f"cu {best['route']} din {best['from']} la {best['dep_s'] // 3600:02d}:{best['dep_s'] // 60 % 60:02d}"
    msg = f"Ca să ajungi la {d['label']} la {arrive_by}: pleacă la {leave:%H:%M}, {how}."
    out = {"leave": leave.strftime("%H:%M"), "walk": use_walk, "message": msg}
    if create_commitment and leave > clock.now():
        from app.modules.plans import add
        r = add(f"Pleacă spre {d['label'].split('(')[0].strip()}", leave.strftime("%H:%M"), importance=2, ctx=ctx)
        out["plan_id"] = r["id"]
        out["message"] += " Îți dau de știre la timp."
    return out


@tool("transit_destinations", "Destinațiile configurate pentru autobuze.")
def destinations() -> dict:
    cfg = load_config()
    ds = cfg.get("destinations", {})
    return {"destinations": [{"key": k, "label": v.get("label", k)} for k, v in ds.items()],
            "message": ", ".join(v.get("label", k) for k, v in ds.items()) or "Nimic configurat."}
