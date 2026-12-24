"""The 3D printer: what it is printing, how long it still takes, and a message when it is done or stops."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta

from app.core import clock, prefs
from app.core.db import get_db
from app.core.events import bus
from app.core.money import fmt
from app.core.tasks import spawn
from app.core.tools import ToolError, tool
from app.integrations import bambu

log = logging.getLogger("kairo.printer")

ACTIVE = {"PREPARE", "SLICING", "RUNNING", "PAUSE"}
KNOWN = ACTIVE | {"IDLE", "FINISH", "FAILED"}
CANCELLED = 50348044      # print_error while he stops the print himself; seen for a second or two before FAILED
SHOW_DONE_H = 6           # how long a finished print stays on the Today page
WHY = {"code": "codul de acces nu e bun (se schimbă când îl reîmprospătezi pe ecranul ei)",
       "refused": "imprimanta a refuzat legătura", "lost": "nu răspunde; e pornită și în aceeași rețea?"}

_link: bambu.BambuPrinter | None = None
_watch: asyncio.Task | None = None
_setup = asyncio.Lock()
_raw: dict = {}           # everything reported so far; later reports may carry only what changed
_trays: dict[tuple, dict] = {}   # what is loaded in the AMS, by (unit, slot)
_online = False
_why = ""
_cancelled = False
_shown: tuple = ()


def config() -> dict | None:
    return get_db().kv_get("printer.config")


# ── filament loaded in the AMS ───────────────────────────────────────

COLORS = {"negru": (20, 20, 20), "alb": (250, 250, 250), "gri": (140, 140, 140), "roșu": (205, 30, 35), "portocaliu": (250, 120, 25),
          "galben": (250, 215, 40), "verde": (30, 150, 70), "turcoaz": (30, 180, 180), "albastru": (30, 80, 190), "mov": (125, 60, 175),
          "roz": (240, 130, 175), "maro": (115, 70, 40), "bej": (222, 200, 165)}


def color_name(rgb: str) -> str:
    try:
        c = [int(rgb[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return ""
    return min(COLORS, key=lambda n: sum((a - b) ** 2 for a, b in zip(c, COLORS[n])))


def _load_trays(ams: dict) -> None:
    for unit in ams.get("ams") or []:
        for t in unit.get("tray") or []:
            slot = (str(unit.get("id")), str(t.get("id")))
            if set(t) <= {"id", "state"}:       # only its number: the slot is empty
                _trays.pop(slot, None)
            else:
                _trays[slot] = {**_trays.get(slot, {}), **t}


def trays() -> list[dict]:
    """Rolls in the AMS. Only Bambu's own rolls, with a chip, say how much is left."""
    out = []
    for slot, t in sorted(_trays.items()):
        kind = t.get("tray_sub_brands") or t.get("tray_type")
        if not kind:
            continue
        pct, weight = _int(t.get("remain")), _int(t.get("tray_weight")) or 0
        known = pct is not None and pct >= 0 and weight > 0
        color = str(t.get("tray_color") or "")[:6]
        out.append({"slot": "-".join(slot), "name": f"{kind} {color_name(color)}".strip(), "color": f"#{color}" if len(color) == 6 else None,
                    "pct": pct if known else None, "grams_left": round(weight * pct / 100) if known else None})
    return out


def _grams() -> dict:
    return {t["slot"]: t["grams_left"] for t in trays() if t["grams_left"] is not None}


# ── reports ─────────────────────────────────────────────────────────

def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def job_name(raw: dict) -> str:
    name = str(raw.get("subtask_name") or raw.get("gcode_file") or "").rsplit("/", 1)[-1]
    return re.sub(r"(\.gcode)?(\.3mf)?$", "", name, flags=re.I).strip()[:80]


def on_report(data: dict) -> None:
    """One report from the printer, full or partial."""
    global _cancelled
    if data.get("print_error") == CANCELLED and _raw.get("print_error") != CANCELLED:
        _cancelled = True
    _raw.update(data)
    if isinstance(data.get("ams"), dict):
        _load_trays(data["ams"])
    state = _raw.get("gcode_state")
    if state not in KNOWN:
        return
    _transition(state, job_name(_raw))
    _publish()


def _transition(state: str, job: str) -> None:
    """Compare with the last state saved in the database, so a print that ends while Kairo restarts is still announced."""
    global _cancelled
    db, now = get_db(), clock.now()
    prev = db.kv_get("printer.job")
    if prev and prev["state"] == state and prev["job"] == job:
        return
    was_active = bool(prev) and prev["state"] in ACTIVE
    same = was_active and (prev["job"] == job or not prev["job"] or not job)
    cur = {"state": state, "job": job or (prev["job"] if same else ""), "started": prev["started"] if same else None, "ended": None,
           "grams": prev.get("grams") if same else None}
    if state in ACTIVE and prev and not same:
        cur["started"] = clock.iso(now)
        cur["grams"] = _grams()
        _cancelled = False
    if state in ("FINISH", "FAILED"):
        cur["ended"] = clock.iso(now) if was_active else (prev or {}).get("ended")
    db.kv_set("printer.job", cur)
    if not was_active:
        return
    if state == "PAUSE" and prev["state"] != "PAUSE":
        _say(f"Imprimanta e pe pauză{_at_percent()}: {_quoted(cur['job'])}. Dacă n-ai oprit-o tu, uită-te la ea.")
    elif state == "FINISH":
        took = _minutes_between(cur["started"], now)
        end = _remember(cur, "gata", took)
        text = f"Gata la imprimantă: {_quoted(cur['job'])}." + (f" A durat {duration(took)}." if took else "")
        if end["grams"]:
            text += f" Cam {end['grams']} g de filament" + (f", {fmt(end['cost_minor'])} cu tot cu curent." if end["cost_minor"] else ".")
        if end["order"]:
            text += f" E pentru comanda {end['order']['label']}?"
        _say(text, [[{"text": "Da, comanda e gata", "data": f"order_ready:{end['order']['id']}"}]] if end["order"] else None)
        _rules("print_done")
    elif state == "FAILED":
        _remember(cur, "oprită" if _cancelled else "eșuată", _minutes_between(cur["started"], now))
        if not _cancelled:
            _say(f"Imprimarea s-a oprit cu eroare{_at_percent()}: {_quoted(cur['job'])}. Vezi pe ecranul imprimantei ce zice.")
            _rules("print_problem")


def _rules(event: str) -> None:
    from app.modules import rules
    rules.fire(event)


def _say(text: str, buttons: list | None = None) -> None:
    if prefs.get("printer_notify"):
        from app.core.notify import send
        send(text, buttons=buttons, kind="printer")


def _remember(cur: dict, result: str, minutes: int | None) -> dict:
    from app.modules import studio
    now = _grams()
    used = sum(max(0, g - now[slot]) for slot, g in (cur.get("grams") or {}).items() if slot in now)
    return {"grams": used or None, **studio.print_ended(cur["job"], result, cur["ended"], minutes, used or None)}


def on_link(online: bool, why: str) -> None:
    global _online, _why
    if online != _online or why != _why:
        log.info("printer %s %s", "connected" if online else "not connected", why)
    _online, _why = online, why
    _publish()


def _publish() -> None:
    """The printer talks every second; the screens only hear about it when something they show has changed."""
    global _shown
    now = (_online, _why, _raw.get("gcode_state"), _raw.get("mc_percent"), job_name(_raw))
    if now != _shown:
        _shown = now
        bus.publish("printer", {"online": _online})


# ── words ───────────────────────────────────────────────────────────

def _quoted(job: str) -> str:
    return f"„{job}”" if job else "piesa"


def _at_percent() -> str:
    p = _int(_raw.get("mc_percent"))
    return f" la {p}%" if p else ""


def _minutes_between(start: str | None, end: datetime) -> int | None:
    return max(1, round((end - datetime.fromisoformat(start)).total_seconds() / 60)) if start else None


def duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return " ".join(x for x in (f"{h} h" if h else "", f"{m} min" if m or not h else "") if x)


def _when(at: datetime) -> str:
    days = (at.date() - clock.today()).days
    return ("" if days <= 0 else "mâine " if days == 1 else f"peste {days} zile ") + f"pe la {at:%H:%M}"


def status() -> dict:
    """What the page, the tool and the brain show. `line` is the short version."""
    if not config():
        return {"configured": False, "online": False, "active": False, "line": "nu e legată"}
    db = get_db()
    state = _raw.get("gcode_state")
    out = {"configured": True, "online": _online, "active": False, "state": state, "job": job_name(_raw)}
    if not _online or state not in KNOWN:
        last = db.kv_get("printer.job") or {}
        out["line"] = WHY.get(_why, "mă conectez la ea")
        out["was_printing"] = last.get("state") in ACTIVE
        out["job"] = last.get("job", "")
        return out
    if state in ACTIVE:
        out["active"] = True
        out["percent"] = _int(_raw.get("mc_percent")) or 0
        left = _int(_raw.get("mc_remaining_time"))
        if state in ("PREPARE", "SLICING"):
            out["line"] = "se pregătește"
        elif state == "PAUSE":
            out["line"] = f"pauză la {out['percent']}%"
        else:
            out["line"] = f"{out['percent']}%"
            if left:
                eta = clock.now() + timedelta(minutes=left)
                out |= {"left_min": left, "eta": clock.iso(eta), "line": f"{out['percent']}%, gata {_when(eta)}"}
        return out
    last = db.kv_get("printer.job") or {}
    out["ended"] = last.get("ended")
    out["line"] = {"FINISH": "a terminat", "FAILED": "s-a oprit"}.get(state, "nu printează")
    if out["ended"]:
        out["line"] += f" la {out['ended'][11:16]}"
    return out


def glance() -> dict | None:
    """The Today row: only while it prints, a few hours after it is done, or when it went silent mid-print."""
    s = status()
    if s["active"] or s.get("was_printing"):
        return s
    if s.get("ended") and clock.now() - datetime.fromisoformat(s["ended"]) < timedelta(hours=SHOW_DONE_H):
        return s
    return None


def context() -> str:
    """For the brain's context line; empty when there is nothing to know."""
    s = glance()
    return f"; imprimanta: {_quoted(s['job'])}, {s['line']}" if s else ""


@tool("printer_status", "Imprimanta 3D: ce printează acum, cât la sută, cât mai are, când e gata și ultimele printuri. "
      "Doar citește; nu o poate porni sau opri.", fast=True)
def printer_status() -> dict:
    s = status()
    if not s["configured"]:
        raise ToolError("Imprimanta nu e legată încă. Se leagă din Setări, Imprimantă, cu codul de acces de pe ecranul ei.")
    from app.modules.studio import prints
    recent = prints(8)
    if s["active"]:
        msg = f"{_quoted(s['job'])}: {s['line']}."
        if s.get("left_min"):
            msg = f"{_quoted(s['job'])}: {s['percent']}%, mai are {duration(s['left_min'])}, gata {_when(datetime.fromisoformat(s['eta']))}."
    elif not s["online"]:
        msg = f"Nu văd imprimanta: {s['line']}."
    elif s.get("ended"):
        msg = f"{_quoted(s['job'])}: {s['line']}. Acum nu printează."
    else:
        msg = "Imprimanta e pornită și nu printează."
    return {**s, "recent": recent, "message": msg[:1].upper() + msg[1:]}


# ── connection ──────────────────────────────────────────────────────

def _open(cfg: dict) -> None:
    global _link, _online, _why, _shown
    _raw.clear()
    _trays.clear()
    _online, _why, _shown = False, "", ()
    _link = bambu.BambuPrinter(cfg["host"], cfg["serial"], cfg["code"], on_report, on_link)
    _link.start()


async def _close() -> None:
    global _link, _online
    link, _link = _link, None
    _online = False
    if link:
        await link.stop()


async def _follow_address() -> None:
    """The router may give the printer another address: when it stays silent, listen for its serial and follow it."""
    while True:
        await asyncio.sleep(120)
        cfg = config()
        if _online or not cfg or _why == "code" or _setup.locked():
            continue
        for p in await bambu.discover(15, cfg["serial"]):
            if p["serial"] == cfg["serial"] and p["host"] != cfg["host"] and not _online and config() == cfg:
                async with _setup:
                    cfg = {**cfg, "host": p["host"]}
                    get_db().kv_set("printer.config", cfg)
                    await _close()
                    _open(cfg)


async def start() -> None:
    global _watch
    if cfg := config():
        try:
            _open(cfg)
        except Exception:  # noqa: BLE001 - a printer problem must not keep Kairo from starting
            log.exception("cannot open the printer connection")
    _watch = spawn(_follow_address())


async def stop() -> None:
    if _watch:
        _watch.cancel()
    await _close()


async def connect(host: str, serial: str, code: str, name: str = "", wait_s: float = 15) -> dict:
    """Try the printer and keep the settings only if it answers."""
    host, serial, code = host.strip(), serial.strip().upper(), code.strip()
    if not bambu.private_ip(host):
        raise ToolError("Adresa IP nu e bună. Arată ca 192.168.1.50 și o găsești pe ecranul imprimantei, la rețea.")
    if not bambu.SERIAL.fullmatch(serial):
        raise ToolError("Seria nu e bună. O găsești pe ecranul imprimantei, la informații despre dispozitiv.")
    if not re.fullmatch(r"\w{6,16}", code):
        raise ToolError("Codul de acces nu e bun. Are 8 caractere și e pe ecranul imprimantei, la rețea.")
    if _setup.locked():
        raise ToolError("Încerc deja să mă conectez. Mai așteaptă puțin.")
    async with _setup:
        old, cfg = config(), {"host": host, "serial": serial, "code": code, "name": name.strip()[:60]}
        await _close()
        _open(cfg)
        end = asyncio.get_running_loop().time() + wait_s
        while _raw.get("gcode_state") not in KNOWN and _why != "code" and asyncio.get_running_loop().time() < end:
            await asyncio.sleep(0.1)
        if _raw.get("gcode_state") in KNOWN:
            if old and old["serial"] != serial:
                get_db().kv_set("printer.job", None)
            get_db().kv_set("printer.config", cfg)
            return {"message": "Gata, văd imprimanta.", **status()}
        why = "M-am conectat, dar nu trimite nimic. Verifică seria." if _online else f"N-am reușit: {WHY.get(_why, WHY['lost'])}"
        await _close()
        if old:
            _open(old)
        raise ToolError(why)


async def forget() -> dict:
    async with _setup:
        await _close()
        _raw.clear()
        _trays.clear()
        for k in ("printer.config", "printer.job"):
            get_db().kv_set(k, None)
    _publish()
    return {"message": "Am uitat imprimanta și codul ei."}
