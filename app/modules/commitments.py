"""Commitments: one model for reminders, tasks, targets and maintenance.

The rules live here, in code. The agent can only call these transitions; it cannot talk
the system out of them (no extra postpone tokens, no silent cancel, no fake "done").

    planned ──activate──▶ active ──done──▶ done
       │                   │  ├──postpone (token, concrete new time)──▶ postponed ──activate──▶ active
       │                   │  ├──ladder exhausted / window over──▶ missed
       │                   │  └──emergency switch (limited, visible)──▶ cancelled
       └──cancel (only if far enough ahead)──▶ cancelled
    away period (vacation) ⇒ excused instead of active (not a failure)
"""
from __future__ import annotations

import re
import secrets
from datetime import date, datetime, time, timedelta

from app.core import clock
from app.core import prefs
from app.core.db import get_db
from app.core.tools import ToolContext, ToolError, tool

STATES = ("planned", "active", "postponed", "done", "missed", "cancelled", "excused")
OPEN = ("planned", "active", "postponed")
CLOSED = ("done", "missed", "cancelled", "excused")
ALLOWED = {
    "planned": {"active", "cancelled", "excused", "done", "postponed"},
    "postponed": {"active", "cancelled", "excused", "done"},
    "active": {"done", "postponed", "missed", "cancelled", "excused"},
}
CANCEL_FREE_HOURS = 12  # a planned commitment further than this can be dropped freely (it's planning, not quitting)
LADDER = ("telegram", "voice", "led", "insist", "missed")


class TransitionError(ToolError):
    pass


# ── helpers ──────────────────────────────────────────────────────────

def _now() -> datetime:
    return clock.now()


def _iso(dt: datetime) -> str:
    return clock.iso(dt)


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def _get(cid: int) -> dict:
    c = get_db().one("SELECT * FROM commitments WHERE id = ?", (cid,))
    if not c:
        raise ToolError(f"Nu găsesc angajamentul #{cid}.")
    return c


def _event(cid: int, event: str, detail: str = "") -> None:
    get_db().insert("commitment_events", {"commitment_id": cid, "ts": _iso(_now()), "event": event, "detail": detail})


def _move(c: dict, new: str, **changes) -> dict:
    if new not in ALLOWED.get(c["state"], set()):
        raise TransitionError(f"„{c['title']}” e {label_state(c['state'])}; nu se poate trece în {label_state(new)}.")
    changes["state"] = new
    if new in CLOSED:
        changes["closed_at"] = _iso(_now())
        changes["next_action_at"] = None
    get_db().update("commitments", c["id"], changes)
    _event(c["id"], new if new != "active" else "activated", changes.get("_detail", "") if "_detail" in changes else "")
    if new in CLOSED and c.get("recurrence"):
        _spawn_next(c)
    from app.core.events import bus
    bus.publish("commitment", {"id": c["id"], "state": new})
    return {**c, **changes}


def label_state(s: str) -> str:
    return {"planned": "planificat", "active": "activ", "postponed": "amânat", "done": "făcut", "missed": "ratat",
            "cancelled": "anulat", "excused": "scuzat (plecat)"}.get(s, s)


def ladder_minutes() -> list[int]:
    return [int(x) for x in prefs.get("escalation_minutes").split(",")]


def is_away(day: date) -> dict | None:
    return get_db().one("SELECT * FROM away_periods WHERE ? BETWEEN start_day AND end_day ORDER BY id DESC LIMIT 1",
                        (day.isoformat(),))


def tokens_left(day: date | None = None) -> int:
    day = day or clock.today()
    used = get_db().scalar("SELECT COUNT(*) FROM commitment_events WHERE event = 'postponed' AND substr(ts, 1, 10) = ?",
                           (day.isoformat(),)) or 0
    return max(0, prefs.get("postpone_tokens_per_day") - used)


def emergency_left() -> int:
    t = clock.today()
    used = get_db().scalar("SELECT COUNT(*) FROM commitment_events WHERE event = 'emergency' AND substr(ts, 1, 7) = ?",
                           (t.strftime("%Y-%m"),)) or 0
    return max(0, prefs.get("emergency_switches_per_month") - used)


# ── recurrence ───────────────────────────────────────────────────────

WEEKDAY_CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def next_occurrence(due: datetime, rule: str) -> datetime | None:
    if not rule:
        return None
    if rule == "daily":
        return due + timedelta(days=1)
    if rule == "weekdays":
        n = due + timedelta(days=1)
        while n.weekday() >= 5:
            n += timedelta(days=1)
        return n
    if rule.startswith("weekly"):
        days = rule.split(":", 1)[1].split(",") if ":" in rule else [WEEKDAY_CODES[due.weekday()]]
        idx = sorted(WEEKDAY_CODES.index(d) for d in days if d in WEEKDAY_CODES)
        for k in range(1, 8):
            n = due + timedelta(days=k)
            if n.weekday() in idx:
                return n
    m = re.match(r"every:(\d+)d", rule)
    if m:
        return due + timedelta(days=int(m.group(1)))
    if rule == "monthly":
        y, mo = (due.year + (due.month // 12), due.month % 12 + 1)
        try:
            return due.replace(year=y, month=mo)
        except ValueError:
            return due.replace(year=y, month=mo, day=28)
    return None


def _spawn_next(c: dict) -> int | None:
    base = _dt(c["due_at"])
    # if the original was postponed, the series keeps its original rhythm
    root_due = get_db().scalar("SELECT detail FROM commitment_events WHERE commitment_id = ? AND event = 'created'", (c["id"],))
    if root_due and root_due.startswith("due="):
        base = _dt(root_due[4:])
    nxt = next_occurrence(base, c["recurrence"])
    if not nxt:
        return None
    while nxt < _now() - timedelta(hours=1):
        nxt = next_occurrence(nxt, c["recurrence"])
    win = None
    if c["window_end"]:
        win = _iso(nxt + (_dt(c["window_end"]) - _dt(c["due_at"])))
    return _create(c["title"], nxt, c["schedule_kind"], win, c["importance"], c["proof"], c["recurrence"],
                   c["notes"], c["source"], parent=c["parent_id"] or c["id"])


def _create(title: str, due: datetime, kind: str, window_end: str | None, importance: int, proof: str,
            recurrence: str | None, notes: str, source: str, parent: int | None = None) -> int:
    db = get_db()
    cid = db.insert("commitments", {
        "title": title.strip(), "notes": notes, "importance": importance, "proof": proof, "schedule_kind": kind,
        "due_at": _iso(due), "window_end": window_end, "recurrence": recurrence, "state": "planned",
        "next_action_at": _iso(due), "confirm_token": secrets.token_urlsafe(9), "parent_id": parent, "source": source})
    _event(cid, "created", f"due={_iso(due)}")
    return cid


# ── time parsing (concrete times only) ───────────────────────────────

def parse_when(s: str | None, base: datetime | None = None) -> datetime:
    """Accepts ISO ('2026-12-17T18:00'), 'HH:MM', 'mâine 7:30', '+30m', 'peste 2 ore'."""
    if not s:
        raise ToolError("Am nevoie de o oră concretă.")
    base = base or _now()
    t = s.strip().lower()
    try:
        return datetime.fromisoformat(t).replace(tzinfo=None, microsecond=0)
    except ValueError:
        pass
    m = re.match(r"^(?:\+|peste\s+)(\d+)\s*(m|min|minute|h|ore|ora|oră)?", t)
    if m:
        n = int(m.group(1))
        unit = m.group(2) or "m"
        return (base + (timedelta(hours=n) if unit.startswith(("h", "o")) else timedelta(minutes=n))).replace(second=0, microsecond=0)
    day = base.date()
    if t.startswith(("maine", "mâine")):
        day += timedelta(days=1)
        t = t.split(" ", 1)[1] if " " in t else "09:00"
    elif t.startswith("poimaine") or t.startswith("poimâine"):
        day += timedelta(days=2)
        t = t.split(" ", 1)[1] if " " in t else "09:00"
    t = t.replace("la ", "").replace("ora ", "").strip()
    m = re.match(r"^(\d{1,2})(?:[:.h](\d{2}))?$", t)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2) or 0)
        if hh > 23 or mm > 59:
            raise ToolError("Oră invalidă.")
        dt = datetime.combine(day, time(hh, mm))
        if dt < base - timedelta(minutes=1) and day == base.date() and not s.lower().startswith(("azi", "today")):
            # "la 6" said at 15:00 means 18:00 if that makes sense, else tomorrow
            if hh < 12 and datetime.combine(day, time(hh + 12, mm)) > base:
                dt = datetime.combine(day, time(hh + 12, mm))
            else:
                dt += timedelta(days=1)
        return dt
    raise ToolError(f"Nu înțeleg ora „{s}”. Spune-mi ceva concret, de exemplu 18:30 sau „peste 30 min”.")


# ── tools ────────────────────────────────────────────────────────────

@tool("commitments_add", "Creează un angajament (reminder, task, obicei, termen). Ora trebuie să fie concretă.",
      {"title": {"type": "string"},
       "when": {"type": "string", "description": "ISO, 'HH:MM', 'mâine 7:30', '+30m'"},
       "kind": {"type": "string", "enum": ["at", "window", "deadline"], "description": "at = la ora fixă; window = între when și until; deadline = până la when"},
       "until": {"type": "string", "description": "sfârșitul ferestrei (pentru window)"},
       "importance": {"type": "integer", "description": "1 mic, 2 normal, 3 important"},
       "proof": {"type": "string", "enum": ["none", "reply", "photo", "nfc"]},
       "recurrence": {"type": "string", "description": "daily | weekdays | weekly:MO,WE | every:3d | monthly"},
       "notes": {"type": "string"}},
      required=["title", "when"], fast=True)
def add(title: str, when: str, kind: str = "at", until: str | None = None, importance: int = 2, proof: str = "none",
        recurrence: str | None = None, notes: str = "", ctx: ToolContext | None = None) -> dict:
    due = parse_when(when)
    window_end = None
    if kind == "window":
        window_end = _iso(parse_when(until, base=due)) if until else _iso(due + timedelta(hours=2))
    elif kind == "deadline":
        window_end = _iso(due)
        due = max(_now(), due - timedelta(hours=3))
    if recurrence and not next_occurrence(due, recurrence):
        raise ToolError("Recurență necunoscută. Folosește daily, weekdays, weekly:MO,WE, every:3d sau monthly.")
    cid = _create(title, due, kind, window_end, max(1, min(3, int(importance))), proof, recurrence, notes,
                  ctx.channel if ctx else "web")
    when_s = due.strftime("%H:%M") if due.date() == clock.today() else due.strftime("%d.%m %H:%M")
    rec = f", {describe_recurrence(recurrence)}" if recurrence else ""
    return {"message": f"Notat: {title} – {when_s}{rec}.", "id": cid}


def describe_recurrence(r: str | None) -> str:
    if not r:
        return ""
    if r == "daily":
        return "zilnic"
    if r == "weekdays":
        return "în zilele lucrătoare"
    if r.startswith("weekly"):
        names = {"MO": "luni", "TU": "marți", "WE": "miercuri", "TH": "joi", "FR": "vineri", "SA": "sâmbătă", "SU": "duminică"}
        return "în fiecare " + ", ".join(names.get(d, d) for d in r.split(":", 1)[1].split(",")) if ":" in r else "săptămânal"
    if r.startswith("every:"):
        return f"la fiecare {r[6:-1]} zile"
    return r


def _find(id: int | None, title: str | None, states=OPEN) -> dict:
    db = get_db()
    if id:
        return _get(id)
    rows = db.all(f"SELECT * FROM commitments WHERE state IN ({','.join('?' * len(states))}) ORDER BY "
                  "CASE state WHEN 'active' THEN 0 WHEN 'postponed' THEN 1 ELSE 2 END, due_at", states)
    if title:
        t = title.lower()
        rows = [r for r in rows if t in r["title"].lower() or r["title"].lower() in t] or \
               [r for r in rows if any(w in r["title"].lower() for w in t.split() if len(w) > 3)]
    if not rows:
        raise ToolError("Nu găsesc angajamentul." if title else "Nu ai nimic deschis acum.")
    return rows[0]


@tool("commitments_done", "Marchează un angajament ca făcut (implicit cel activ acum).",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "evidence": {"type": "string", "description": "reply | photo | nfc"}},
      fast=True)
def done(id: int | None = None, title: str | None = None, evidence: str = "reply", ctx: ToolContext | None = None) -> dict:
    c = _find(id, title)
    if c["proof"] == "photo" and evidence not in ("photo", "nfc"):
        raise ToolError(f"Pentru „{c['title']}” am nevoie de o poză ca dovadă. Trimite-o pe Telegram.")
    if c["proof"] == "nfc" and evidence != "nfc":
        raise ToolError(f"„{c['title']}” se confirmă doar atingând tag-ul NFC.")
    _move(c, "done")
    _event(c["id"], "evidence", evidence)
    return {"message": f"✓ {c['title']}. {praise(c)}", "id": c["id"]}


def praise(c: dict) -> str:
    s = stats(days=7)
    if s["done"] >= 5 and s["rate"] >= 80:
        return f"{s['done']} din {s['closed']} săptămâna asta."
    return "Bravo."


@tool("commitments_postpone", "Amână un angajament la o oră nouă concretă. Folosește un jeton (limitat pe zi).",
      {"id": {"type": "integer"}, "title": {"type": "string"},
       "until": {"type": "string", "description": "noua oră: 'HH:MM', '+30m', 'mâine 9:00'"},
       "reason": {"type": "string"}}, required=["until"], fast=True)
def postpone(until: str, id: int | None = None, title: str | None = None, reason: str = "",
             ctx: ToolContext | None = None) -> dict:
    c = _find(id, title)
    new = parse_when(until)
    if new <= _now():
        raise TransitionError("Ora nouă trebuie să fie în viitor.")
    left = tokens_left()
    if left <= 0:
        raise TransitionError(f"Nu mai ai jetoane de amânare azi ({prefs.get('postpone_tokens_per_day')}/zi). "
                              f"„{c['title']}” rămâne acum. Poți să-l faci sau, dacă e o urgență reală, "
                              f"să folosești comutatorul de urgență (mai ai {emergency_left()} luna asta).")
    if c["window_end"] and new > _dt(c["window_end"]) and c["schedule_kind"] == "deadline":
        raise TransitionError(f"Termenul pentru „{c['title']}” e {c['window_end'][11:16]}; nu-l pot muta după termen.")
    db = get_db()
    changes = {"due_at": _iso(new), "next_action_at": _iso(new), "escalation_step": 0,
               "postponed_count": c["postponed_count"] + 1}
    if c["window_end"] and c["schedule_kind"] == "window" and new >= _dt(c["window_end"]):
        changes["window_end"] = _iso(new + timedelta(hours=1))
    if c["state"] == "planned":
        db.update("commitments", c["id"], {**changes, "state": "postponed"})
    else:
        db.update("commitments", c["id"], {**changes, "state": "postponed"})
    _event(c["id"], "postponed", f"to={_iso(new)};reason={reason}")
    from app.core.events import bus
    bus.publish("commitment", {"id": c["id"], "state": "postponed"})
    left -= 1
    when = new.strftime("%H:%M") if new.date() == clock.today() else new.strftime("%d.%m %H:%M")
    return {"message": f"Bine, „{c['title']}” la {when}. Îți mai rămâne {left} {'jeton' if left == 1 else 'jetoane'} azi.",
            "tokens_left": left}


@tool("commitments_cancel", "Renunță la un angajament. Permis liber doar dacă e planificat la peste 12 ore; altfel cere comutatorul de urgență.",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "reason": {"type": "string"},
       "emergency": {"type": "boolean", "description": "folosește comutatorul de urgență (limitat, apare în raport)"}},
      required=["reason"])
def cancel(reason: str, id: int | None = None, title: str | None = None, emergency: bool = False) -> dict:
    c = _find(id, title)
    far = _dt(c["due_at"]) - _now() > timedelta(hours=CANCEL_FREE_HOURS)
    if c["state"] == "planned" and far:
        _move(c, "cancelled")
        _event(c["id"], "cancel_reason", reason)
        return {"message": f"Am scos „{c['title']}” din plan."}
    if not emergency:
        raise TransitionError(f"„{c['title']}” e prea aproape ca să renunți pur și simplu. Îl poți amâna cu un jeton "
                              f"(mai ai {tokens_left()}) sau folosi comutatorul de urgență (mai ai {emergency_left()} luna asta).")
    if emergency_left() <= 0:
        raise TransitionError("Ai folosit toate comutatoarele de urgență luna asta.")
    _event(c["id"], "emergency", reason)
    _move(c, "cancelled")
    return {"message": f"Urgență folosită pentru „{c['title']}” ({reason}). Apare în raportul săptămânal. "
                       f"Mai ai {emergency_left()} luna asta."}


@tool("commitments_update", "Schimbă titlul, notițele, importanța, dovada sau recurența unui angajament (nu ora – pentru oră folosește amânarea).",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "notes": {"type": "string"}, "importance": {"type": "integer"},
       "proof": {"type": "string"}, "recurrence": {"type": "string"}}, required=["id"])
def update(id: int, title: str | None = None, notes: str | None = None, importance: int | None = None,
           proof: str | None = None, recurrence: str | None = None) -> dict:
    c = _get(id)
    ch = {k: v for k, v in {"title": title, "notes": notes, "importance": importance, "proof": proof,
                            "recurrence": recurrence}.items() if v is not None}
    if c["state"] == "active" and "proof" in ch and ch["proof"] == "none" and c["proof"] != "none":
        raise TransitionError("Nu pot scoate dovada cât timp angajamentul e activ.")
    get_db().update("commitments", id, ch)
    return {"message": "Am modificat angajamentul."}


@tool("commitments_reschedule", "Mută un angajament PLANIFICAT (încă neactiv) la altă oră, fără jeton.",
      {"id": {"type": "integer"}, "when": {"type": "string"}}, required=["id", "when"])
def reschedule(id: int, when: str) -> dict:
    c = _get(id)
    if c["state"] != "planned":
        raise TransitionError("Se poate muta liber doar înainte să înceapă. Acum folosește amânarea.")
    new = parse_when(when)
    if _dt(c["due_at"]) - _now() < timedelta(hours=1):
        raise TransitionError("Începe în mai puțin de o oră; folosește amânarea.")
    get_db().update("commitments", id, {"due_at": _iso(new), "next_action_at": _iso(new)})
    _event(id, "rescheduled", f"to={_iso(new)}")
    return {"message": f"Mutat la {new:%d.%m %H:%M}."}


def _out(c: dict) -> dict:
    return {k: c[k] for k in ("id", "title", "notes", "importance", "proof", "schedule_kind", "due_at", "window_end",
                              "recurrence", "state", "escalation_step", "postponed_count")}


@tool("commitments_list", "Angajamentele: azi (implicit), săptămâna, sau istoricul.",
      {"scope": {"type": "string", "enum": ["today", "week", "open", "history"]}}, fast=True)
def list_(scope: str = "today") -> dict:
    db = get_db()
    t = clock.today()
    if scope == "today":
        rows = db.all("SELECT * FROM commitments WHERE (substr(due_at,1,10) <= ? AND state IN ('planned','active','postponed')) "
                      "OR substr(due_at,1,10) = ? OR substr(closed_at,1,10) = ? ORDER BY due_at",
                      (t.isoformat(), t.isoformat(), t.isoformat()))
    elif scope == "week":
        rows = db.all("SELECT * FROM commitments WHERE substr(due_at,1,10) BETWEEN ? AND ? ORDER BY due_at",
                      (t.isoformat(), (t + timedelta(days=7)).isoformat()))
    elif scope == "open":
        rows = db.all("SELECT * FROM commitments WHERE state IN ('planned','active','postponed') ORDER BY due_at")
    else:
        rows = db.all("SELECT * FROM commitments WHERE state IN ('done','missed','cancelled','excused') "
                      "ORDER BY closed_at DESC LIMIT 100")
    out = [_out(r) for r in rows]
    msg = "; ".join(f"{r['due_at'][11:16]} {r['title']} ({label_state(r['state'])})" for r in out) or "Nimic."
    return {"commitments": out, "tokens_left": tokens_left(), "emergency_left": emergency_left(), "message": msg}


@tool("commitments_away", "Mod vacanță / plecat: angajamentele din perioadă nu contează ca eșec.",
      {"start": {"type": "string", "description": "YYYY-MM-DD"}, "end": {"type": "string"}, "reason": {"type": "string"}},
      required=["start", "end"])
def away(start: str, end: str, reason: str = "") -> dict:
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    if e < s:
        raise ToolError("Sfârșitul e înainte de început.")
    if (e - s).days > 45:
        raise ToolError("Maxim 45 de zile odată.")
    get_db().insert("away_periods", {"start_day": start, "end_day": end, "reason": reason})
    return {"message": f"Mod plecat {s:%d.%m} – {e:%d.%m}. Nu te bat la cap; reluăm după."}


@tool("commitments_away_end", "Oprește modul vacanță de azi.")
def away_end() -> dict:
    t = clock.today()
    get_db().run("UPDATE away_periods SET end_day = ? WHERE ? BETWEEN start_day AND end_day",
                 ((t - timedelta(days=1)).isoformat(), t.isoformat()))
    return {"message": "Bine ai revenit. Reluăm de azi."}


def confirm_token(token: str) -> dict:
    """Physical proof: an NFC tag / iOS Shortcut hits /confirm/{token}."""
    db = get_db()
    c = db.one("SELECT * FROM commitments WHERE confirm_token = ? AND state IN ('planned','active','postponed')", (token,))
    if not c:
        tags = db.kv_get("nfc_tags", {})
        if token in tags:
            c = db.one("SELECT * FROM commitments WHERE state = 'active' AND proof IN ('nfc','none','reply') ORDER BY due_at LIMIT 1") \
                or db.one("SELECT * FROM commitments WHERE state IN ('active','postponed') ORDER BY due_at LIMIT 1")
    if not c:
        raise ToolError("Niciun angajament deschis pentru tokenul ăsta.")
    _move(c, "done")
    _event(c["id"], "evidence", "nfc")
    return {"message": f"✓ {c['title']} (confirmat fizic).", "id": c["id"]}


@tool("commitments_register_tag", "Înregistrează un tag NFC / scurtătură iOS care confirmă angajamentul activ.",
      {"name": {"type": "string"}}, required=["name"])
def register_tag(name: str) -> dict:
    db = get_db()
    tags = db.kv_get("nfc_tags", {})
    token = secrets.token_urlsafe(12)
    tags[token] = name
    db.kv_set("nfc_tags", tags)
    return {"message": f"Tag „{name}” creat. Programează-l cu URL-ul /confirm/{token}.", "token": token,
            "path": f"/confirm/{token}"}


# ── stats, tone, patterns ────────────────────────────────────────────

def stats(days: int = 7) -> dict:
    db = get_db()
    since = _iso(_now() - timedelta(days=days))
    rows = db.all("SELECT event, COUNT(*) n FROM commitment_events WHERE ts >= ? GROUP BY event", (since,))
    c = {r["event"]: r["n"] for r in rows}
    closed = c.get("done", 0) + c.get("missed", 0)
    stopped = db.scalar("SELECT COALESCE(SUM(amount),0) FROM usage WHERE kind = 'assistant_stopped' AND day >= ?",
                        (since[:10],)) or 0
    return {"done": c.get("done", 0), "missed": c.get("missed", 0), "postponed": c.get("postponed", 0),
            "cancelled": c.get("cancelled", 0), "excused": c.get("excused", 0), "emergency": c.get("emergency", 0),
            "closed": closed, "rate": round(100 * c.get("done", 0) / closed) if closed else 0, "assistant_stopped": stopped}


def tone() -> str:
    """gentle at the start and after a hard stretch; firmer when things go well."""
    db = get_db()
    forced = prefs.get("tone")
    if forced != "auto":
        return forced
    first = db.scalar("SELECT MIN(ts) FROM commitment_events")
    if not first or (_now() - _dt(first)).days < 14:
        return "gentle"
    s = stats(7)
    if s["closed"] < 3 or s["rate"] < 50:
        return "gentle"
    return "firm" if s["rate"] >= 80 else "normal"


def patterns(days: int = 28) -> list[str]:
    """'marțea la 15:00 amâni mereu' – postpones/misses grouped by weekday and hour of the original time."""
    db = get_db()
    since = _iso(_now() - timedelta(days=days))
    rows = db.all("""SELECT e.event, c.title, (SELECT detail FROM commitment_events x WHERE x.commitment_id = c.id AND x.event='created') AS created
                     FROM commitment_events e JOIN commitments c ON c.id = e.commitment_id
                     WHERE e.ts >= ? AND e.event IN ('postponed','missed')""", (since,))
    from collections import Counter
    cnt: Counter = Counter()
    for r in rows:
        d = r["created"][4:] if r["created"] and r["created"].startswith("due=") else None
        if not d:
            continue
        dt = _dt(d)
        cnt[(dt.weekday(), dt.hour, r["event"])] += 1
    names = ["lunea", "marțea", "miercurea", "joia", "vinerea", "sâmbăta", "duminica"]
    out = []
    for (wd, h, ev), n in cnt.most_common(5):
        if n >= 2:
            out.append(f"{names[wd]} la {h:02d}:00 {'amâni' if ev == 'postponed' else 'ratezi'} des ({n}×)")
    return out


@tool("commitments_report", "Raportul săptămânal: făcute, amânate, ratate, urgențe, tipare.")
def report() -> dict:
    s = stats(7)
    pats = patterns()
    lines = [f"📋 Săptămâna: {s['done']} făcute, {s['postponed']} amânări, {s['missed']} ratate"
             + (f", {s['excused']} scuzate (plecat)" if s["excused"] else "") + f". Rată: {s['rate']}%."]
    if s["emergency"]:
        lines.append(f"Comutator de urgență folosit de {s['emergency']} ori.")
    if s["assistant_stopped"]:
        lines.append(f"M-ai oprit de {s['assistant_stopped']} ori.")
    if pats:
        lines.append("Tipare: " + "; ".join(pats) + ".")
    missed = get_db().all("SELECT title FROM commitments WHERE state='missed' AND closed_at >= ? ORDER BY closed_at",
                          (_iso(_now() - timedelta(days=7)),))
    if missed:
        lines.append("Ratate: " + ", ".join(m["title"] for m in missed) + ".")
    return {"message": "\n".join(lines), "stats": s, "patterns": pats}


# ── the scheduler step (called every tick) ───────────────────────────

def due_actions(now: datetime | None = None) -> list[dict]:
    """Advance every commitment whose next_action_at has come. Returns the actions to perform
    (notify / speak / led / missed) – the scheduler executes them. Pure state logic lives here."""
    now = now or _now()
    db = get_db()
    actions = []
    ladder = ladder_minutes()
    rows = db.all("SELECT * FROM commitments WHERE state IN ('planned','postponed','active') AND next_action_at <= ? "
                  "ORDER BY next_action_at", (_iso(now),))
    for c in rows:
        if c["state"] in ("planned", "postponed"):
            if is_away(_dt(c["due_at"]).date()):
                _move(c, "excused")
                continue
            c = _move(c, "active", escalation_step=0, next_action_at=_iso(now))
        step = c["escalation_step"]
        start = _dt(c["due_at"])
        end = _dt(c["window_end"]) if c["window_end"] else None
        if step >= len(ladder) - 1:
            if end and now < end:
                # windows / deadlines keep insisting every 15 min until the end
                db.update("commitments", c["id"], {"next_action_at": _iso(min(end, now + timedelta(minutes=15)))})
                actions.append({"type": "insist", "commitment": _out(c), "step": step})
                _event(c["id"], "nudged", "insist")
                continue
            _move(c, "missed")
            actions.append({"type": "missed", "commitment": _out(c), "step": step})
            continue
        kind = LADDER[min(step, len(LADDER) - 1)]
        if c["importance"] == 1 and kind in ("voice", "led", "insist"):
            kind = "telegram_soft"  # low importance never shouts
        elif (kind == "voice" and not prefs.get("ladder_voice")) or (kind == "led" and not prefs.get("ladder_led")):
            kind = "telegram_soft"
        actions.append({"type": kind, "commitment": _out(c), "step": step, "tokens_left": tokens_left()})
        _event(c["id"], "nudged", kind)
        nxt = start + timedelta(minutes=ladder[step + 1])
        if nxt <= now:
            nxt = now + timedelta(minutes=max(1, ladder[step + 1] - ladder[step]))
        db.update("commitments", c["id"], {"escalation_step": step + 1, "next_action_at": _iso(nxt)})
    return actions
