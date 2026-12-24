"""Plans: the one concept for everything that happens at a time.

Sergiu only talks. From what he says, writes in the journal or does, Kairo keeps three things:

    moment  – something he did ("am fost la sală", a plan marked done, a gym session)
    habit   – what usually happens. Learned by Kairo from the moments (≥ 3 days in 3 weeks), or said
              once ("în fiecare luni"). Learned habits are gentle (a check-in, never a failure);
              said ones, or ones he promotes, are strict.
    plan    – one day's thing: a promise ("mâine vreau să termin site-ul", with or without an hour)
              or today's occurrence of a habit. Plans can also carry what Kairo does by itself at
              that time (lights, music, the briefing) – that is what "routines" were.

Rules live in code (the agent can only call these transitions):

    planned ──▶ active ──done──▶ done
       │          ├─postpone (concrete new time or day; costs a postponement only for strict plans)──▶ postponed ──▶ active
       │          ├─ladder exhausted / day over──▶ missed (strict) | skipped (gentle)
       │          └─emergency switch (limited, visible)──▶ cancelled
       └─cancel (only if far enough ahead)──▶ cancelled
    away period (vacation) ⇒ excused instead of active
"""
from __future__ import annotations

import json
import re
import secrets
import statistics
from collections import Counter
from datetime import date, datetime, time, timedelta

from app.core import clock, prefs
from app.core.db import get_db
from app.core.match import best, make_key, same_thing, topic
from app.core.tools import ToolContext, ToolError, tool
from app.core.when import DAY_NAMES, ascii_, parse_day, parse_when
from app.modules import actions as house

OPEN = ("planned", "active", "postponed")
CLOSED = ("done", "missed", "skipped", "cancelled", "excused")
ALLOWED = {
    "planned": {"active", "cancelled", "excused", "done", "postponed", "skipped", "missed"},
    "postponed": {"active", "cancelled", "excused", "done", "skipped", "missed"},
    "active": {"done", "postponed", "missed", "skipped", "cancelled", "excused"},
}
CANCEL_FREE_HOURS = 12
LONG_WINDOW = timedelta(hours=2, minutes=30)
LADDER = ("telegram", "voice", "led", "insist", "missed")
WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


class TransitionError(ToolError):
    pass




def _now() -> datetime:
    return clock.now()


def _iso(dt: datetime | None) -> str | None:
    return clock.iso(dt) if dt else None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


# ── repeat rules ──────────────────────────────────────────────────────

def repeat_ok(rule: str, d: date, anchor: date | None = None) -> bool:
    if not rule or rule == "daily":
        return True
    if rule == "weekdays":
        return d.weekday() < 5
    if rule == "weekend":
        return d.weekday() >= 5
    if rule.startswith("weekly"):
        days = rule.split(":", 1)[1].split(",") if ":" in rule else []
        return WEEKDAYS[d.weekday()] in days
    m = re.match(r"every:(\d+)d", rule)
    if m:
        anchor = anchor or d
        return (d - anchor).days % int(m.group(1)) == 0
    if rule == "monthly":
        return anchor is not None and d.day == anchor.day
    return False


def normalize_repeat(rule: str | None) -> str | None:
    if not rule:
        return None
    r = ascii_(rule).strip()
    simple = {"zilnic": "daily", "daily": "daily", "in fiecare zi": "daily", "weekdays": "weekdays",
              "in timpul saptamanii": "weekdays", "lucratoare": "weekdays", "weekend": "weekend", "monthly": "monthly"}
    if r in simple:
        return simple[r]
    if r.startswith("weekly:"):
        return "weekly:" + r[7:].upper().replace(" ", "")
    if re.match(r"every:\d+d$", r):
        return r
    found = [WEEKDAYS[i] for i, n in enumerate(DAY_NAMES) if ascii_(n)[:3] in r]
    if found:
        return "weekly:" + ",".join(found)
    raise ToolError("Repetare necunoscută. Merge: zilnic, weekdays, weekend, „luni, miercuri”, every:3d.")


def describe_repeat(r: str | None) -> str:
    if not r:
        return ""
    if r == "daily":
        return "zilnic"
    if r == "weekdays":
        return "luni–vineri"
    if r == "weekend":
        return "în weekend"
    if r.startswith("weekly:"):
        names = [DAY_NAMES[WEEKDAYS.index(x)] for x in r[7:].split(",") if x in WEEKDAYS]
        return f"în fiecare {names[0]}" if len(names) == 1 else " și ".join(filter(None, [", ".join(names[:-1]), names[-1] if names else ""]))
    if r.startswith("every:"):
        return f"la {r[6:-1]} zile"
    return r


# ── rows ──────────────────────────────────────────────────────────────

def _get(pid: int) -> dict:
    p = get_db().one("SELECT * FROM plans WHERE id = ?", (pid,))
    if not p:
        raise ToolError(f"Nu găsesc planul #{pid}.")
    return p


def _event(pid: int, event: str, detail: str = "") -> None:
    get_db().insert("plan_events", {"plan_id": pid, "ts": _iso(_now()), "event": event, "detail": detail})


def label_state(s: str) -> str:
    return {"planned": "planificat", "active": "acum", "postponed": "amânat", "done": "făcut", "missed": "ratat",
            "skipped": "sărit", "cancelled": "anulat", "excused": "scuzat (plecat)"}.get(s, s)


def checkpoints() -> list[time]:
    return [time.fromisoformat(x) for x in str(prefs.get("flex_checkpoints")).split(",")]


def day_end(d: date) -> datetime:
    t = time.fromisoformat(prefs.get("day_end"))
    return datetime.combine(d if t.hour >= 5 else d + timedelta(days=1), t)


def _first_action_at(p: dict) -> datetime:
    """When a plan first asks for attention."""
    if p["at"]:
        return _dt(p["at"])
    d = date.fromisoformat(p["day"])
    for c in checkpoints():
        dt = datetime.combine(d, c)
        if not p.get("strict") and c != checkpoints()[-1]:
            continue  # gentle, flexible: one check-in in the evening
        if dt > _now() or d > _now().date():
            return dt
    return _now() + timedelta(minutes=30)  # said late in the day: one reminder in half an hour


def _create_plan(title: str, d: date, at: datetime | None = None, until: datetime | None = None, *, mine: int = 1,
                 strict: int = 1, importance: int = 2, proof: str = "none", actions: list | None = None,
                 lead_min: int = 0, habit_id: int | None = None, origin: str = "spus", source: str = "web",
                 notes: str = "") -> int:
    db = get_db()
    row = {"title": title.strip(), "key": make_key(title), "notes": notes, "day": d.isoformat(), "at": _iso(at),
           "until": _iso(until), "mine": mine, "strict": strict, "importance": importance, "proof": proof,
           "actions_json": json.dumps(actions, ensure_ascii=False) if actions else None, "lead_min": lead_min,
           "habit_id": habit_id, "habit_day": d.isoformat() if habit_id else None, "origin": origin, "source": source, "state": "planned",
           "confirm_token": secrets.token_urlsafe(9)}
    if actions:
        start = at or datetime.combine(d, time(9))
        row["actions_at"] = _iso(start - timedelta(minutes=lead_min))
    row["next_action_at"] = _iso(_first_action_at(row)) if mine else None
    pid = db.insert("plans", row)
    _event(pid, "created", f"due={row['at'] or row['day']}")
    return pid


def _move(p: dict, new: str, **changes) -> dict:
    if new not in ALLOWED.get(p["state"], set()):
        raise TransitionError(f"„{p['title']}” e {label_state(p['state'])}; nu se poate trece în {label_state(new)}.")
    changes["state"] = new
    if new in CLOSED:
        changes["closed_at"] = _iso(_now())
        changes["next_action_at"] = None
    get_db().update("plans", p["id"], changes)
    _event(p["id"], new, "")
    if new == "done" and p["mine"]:
        _moment(p["title"], source="plan", plan_id=p["id"])
    from app.core.events import bus
    bus.publish("plan", {"id": p["id"], "state": new})
    return {**p, **changes}


def _moment(title: str, source: str = "spus", plan_id: int | None = None, when: datetime | None = None,
            time_known: bool = True) -> int:
    when = when or _now()
    return get_db().insert("moments", {"day": when.date().isoformat(), "ts": _iso(when), "time_known": int(time_known),
                                       "title": title.strip(), "key": make_key(title), "source": source,
                                       "plan_id": plan_id})


def is_away(day: date) -> dict | None:
    return get_db().one("SELECT * FROM away_periods WHERE ? BETWEEN start_day AND end_day ORDER BY id DESC LIMIT 1",
                        (day.isoformat(),))


def tokens_left(day: date | None = None) -> int:
    day = day or clock.today()
    used = get_db().scalar("SELECT COUNT(*) FROM plan_events WHERE event = 'postponed' AND substr(ts, 1, 10) = ?",
                           (day.isoformat(),)) or 0
    return max(0, prefs.get("postpone_tokens_per_day") - used)


def emergency_left() -> int:
    t = clock.today()
    used = get_db().scalar("SELECT COUNT(*) FROM plan_events WHERE event = 'emergency' AND substr(ts, 1, 7) = ?",
                           (t.strftime("%Y-%m"),)) or 0
    return max(0, prefs.get("emergency_switches_per_month") - used)


def ladder_minutes() -> list[int]:
    return [int(x) for x in prefs.get("escalation_minutes").split(",")]


def _out(p: dict) -> dict:
    o = {k: p[k] for k in ("id", "title", "notes", "day", "at", "until", "mine", "strict", "importance", "proof",
                           "habit_id", "state", "escalation_step", "postponed_count", "origin")}
    steps = json.loads(p["actions_json"]) if p.get("actions_json") else None
    o["actions"] = house.summary(steps) if steps else ""
    o["actions_at"] = p.get("actions_at")
    o["free_move"] = _free_to_move(p)
    o["time"] = p["at"][11:16] if p["at"] else None
    o["until_time"] = p["until"][11:16] if p["until"] else None
    return o


def _habit_out(h: dict) -> dict:
    steps = json.loads(h["actions_json"]) if h.get("actions_json") else None
    return {**{k: h[k] for k in ("id", "title", "repeat", "at", "until", "mine", "strict", "importance", "origin",
                                  "status", "why", "lead_min", "created_at")},
            "repeat_text": describe_repeat(h["repeat"]), "actions": house.summary(steps) if steps else ""}


def _drop(where: str, params: tuple) -> None:
    """Remove plans nobody touched yet, with their history rows."""
    db = get_db()
    with db.tx():
        db.run(f"DELETE FROM plan_events WHERE plan_id IN (SELECT id FROM plans WHERE {where})", params)
        db.run(f"UPDATE moments SET plan_id = NULL WHERE plan_id IN (SELECT id FROM plans WHERE {where})", params)
        db.run(f"DELETE FROM plans WHERE {where}", params)


# ── habits → plans ────────────────────────────────────────────────────

def materialize(days: int = 2, now: datetime | None = None) -> int:
    """Make sure today's (and tomorrow's) plan exists for every active habit."""
    now = now or _now()
    db = get_db()
    n = 0
    for h in db.all("SELECT * FROM habits WHERE status = 'activ'"):
        anchor = date.fromisoformat(h["created_at"][:10])
        for k in range(days):
            d = now.date() + timedelta(days=k)
            if not repeat_ok(h["repeat"], d, anchor) or is_away(d):
                continue
            if db.one("SELECT id FROM plans WHERE habit_id = ? AND habit_day = ?", (h["id"], d.isoformat())):
                continue  # already made (even if it was moved to another day since)
            at = datetime.combine(d, time.fromisoformat(h["at"])) if h["at"] else None
            until = datetime.combine(d, time.fromisoformat(h["until"])) if h["until"] else None
            if at and at + timedelta(minutes=30) < now and not h["actions_json"]:
                continue  # don't create something already well in the past
            if at and h["actions_json"] and at - timedelta(minutes=h["lead_min"]) < now - timedelta(minutes=30):
                continue
            steps = json.loads(h["actions_json"]) if h["actions_json"] else None
            _create_plan(h["title"], d, at, until, mine=h["mine"], strict=h["strict"], importance=h["importance"],
                         actions=steps, lead_min=h["lead_min"], habit_id=h["id"], origin="obicei", source="obicei")
            n += 1
    return n


def _create_habit(title: str, repeat: str, at: str | None = None, until: str | None = None, *, mine: int = 1,
                  strict: int = 0, importance: int = 2, actions: list | None = None, lead_min: int = 0,
                  origin: str = "spus", why: str = "") -> int:
    hid = get_db().insert("habits", {
        "title": title.strip(), "key": make_key(title), "repeat": repeat, "at": at, "until": until, "mine": mine,
        "strict": strict, "importance": importance,
        "actions_json": json.dumps(actions, ensure_ascii=False) if actions else None, "lead_min": lead_min,
        "origin": origin, "why": why, "status": "activ"})
    materialize()
    return hid


# ── tools: promises and plans ─────────────────────────────────────────

@tool("plans_add",
      "Notează ceva ce Sergiu vrea/trebuie să facă (promisiune). Fără oră e OK: rămâne pe ziua respectivă și "
      "Kairo îi amintește singur. Dacă se repetă („în fiecare luni”), dă `repeat` și devine obicei.",
      {"title": {"type": "string"},
       "when": {"type": "string", "description": "'mâine', 'vineri seara', 'mâine 7:30', '18:00', '+30m', ISO. Gol = azi, oricând"},
       "until": {"type": "string", "description": "sfârșitul ferestrei, o oră (HH:MM). Un termen pe o zi („până în 23”) se dă în `when`: 'pe 23'"},
       "repeat": {"type": "string", "description": "zilnic | weekdays | weekend | 'luni, miercuri' | every:3d"},
       "strict": {"type": "boolean", "description": "implicit da: Kairo insistă. Nu = doar o amintire, se mută liber: pentru ce fixează alții (școală, doctor, repetiții, ieșiri) și ce zice el că nu e strict"},
       "importance": {"type": "integer", "description": "1 mic, 2 normal, 3 important"},
       "proof": {"type": "string", "enum": ["none", "reply", "photo", "nfc"]},
       "notes": {"type": "string"}},
      required=["title"], fast=True)
def add(title: str, when: str | None = None, until: str | None = None, repeat: str | None = None, strict: bool = True,
        importance: int = 2, proof: str = "none", notes: str = "", ctx: ToolContext | None = None,
        origin: str = "spus") -> dict:
    d, at, win = parse_when(when)
    if until:
        win = parse_when(until, day=d.isoformat())[1] or win
        if win and at and win <= at:
            win += timedelta(days=1)
    rep = normalize_repeat(repeat)
    importance = max(1, min(3, int(importance or 2)))
    src = ctx.channel if ctx else "web"
    if rep:
        hid = _create_habit(title, rep, at.strftime("%H:%M") if at else None, win.strftime("%H:%M") if win else None,
                            strict=int(bool(strict)), importance=importance, origin="spus")
        nxt = get_db().one("SELECT * FROM plans WHERE habit_id = ? ORDER BY day LIMIT 1", (hid,))
        return {"message": f"Obicei nou: {title}, {describe_repeat(rep)}" + (f" la {at:%H:%M}" if at else "") + ".",
                "habit_id": hid, "id": nxt["id"] if nxt else None}
    if at and at < _now() - timedelta(minutes=1):
        raise ToolError("Ora e deja trecută.")
    pid = _create_plan(title, d, at, win, strict=int(bool(strict)), importance=importance, proof=proof, notes=notes,
                       origin=origin, source=src)
    from app.modules import agenda
    clash = agenda.clash(at)
    return {"message": f"Notat: {title} – {when_text(d, at, win)}." + (f" Atunci ai în calendar „{clash}”." if clash else ""), "id": pid}


def when_text(d: date, at: datetime | None, until: datetime | None = None) -> str:
    t = clock.today()
    day = "azi" if d == t else "mâine" if d == t + timedelta(days=1) else \
        DAY_NAMES[d.weekday()] if 0 < (d - t).days < 7 else f"{d:%d.%m}"
    if not at:
        return f"{day}, oricând"
    if until:
        return f"{day} {at:%H:%M}–{until:%H:%M}"
    return f"{day} la {at:%H:%M}"


def _find(id: int | None, title: str | None, states=OPEN, day: date | None = None, house_too: bool = False) -> dict:
    """The plan he means. `day` = prefer what is due until then; `house_too` = also what only Kairo does (the wake-up)."""
    if id:
        return _get(id)
    rows = get_db().all(f"SELECT * FROM plans WHERE mine >= ? AND state IN ({','.join('?' * len(states))}) ORDER BY "
                        "CASE state WHEN 'active' THEN 0 WHEN 'postponed' THEN 1 ELSE 2 END, day, at IS NULL, at",
                        (0 if house_too and title else 1, *states))
    due = [r for r in rows if not day or r["day"] <= day.isoformat()]
    if title:
        t = ascii_(title).strip()
        for pool in (due, rows):
            hit = next((r for r in pool if ascii_(r["title"]) == t), None) or best(make_key(title), pool) or \
                next((r for r in pool if len(t) >= 3 and t in ascii_(r["title"])), None)
            if hit:
                return hit
        raise ToolError(f"Nu găsesc „{title}” printre planuri.")
    if not due:
        raise ToolError("Nu ai nimic deschis acum.")
    if due[0]["state"] != "active" and len(due) > 1:
        started = [r for r in due if r["at"] and _dt(r["at"]) <= _now() + timedelta(minutes=30)]
        if len(started) != 1:
            raise ToolError("Care dintre ele? " + ", ".join(f"„{r['title']}”" for r in due[:4]) + ".")
        return started[0]
    return due[0]


@tool("plans_done", "Marchează un plan ca făcut (implicit cel activ acum). Merge și pentru obiceiuri.",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "evidence": {"type": "string", "description": "reply | photo | nfc"}},
      fast=True)
def done(id: int | None = None, title: str | None = None, evidence: str = "reply", ctx: ToolContext | None = None) -> dict:
    p = _find(id, title, day=clock.today())
    if p["proof"] == "photo" and evidence not in ("photo", "nfc"):
        raise ToolError(f"Pentru „{p['title']}” am nevoie de o poză ca dovadă.")
    if p["proof"] == "nfc" and evidence != "nfc":
        raise ToolError(f"„{p['title']}” se confirmă doar atingând tag-ul NFC.")
    _move(p, "done")
    _event(p["id"], "evidence", evidence)
    return {"message": f"✓ {p['title']}. {praise()}", "id": p["id"]}


def praise() -> str:
    s = stats(7)
    if s["done"] >= 5 and s["rate"] >= 80:
        return f"{s['done']} din {s['closed']} săptămâna asta."
    return "Bravo."


@tool("plans_postpone", "Amână un plan la o oră sau zi nouă concretă. Planurile stricte costă o amânare (limitate pe zi); "
      "cele blânde și cele mutate de alții nu costă nimic.",
      {"id": {"type": "integer"}, "title": {"type": "string"},
       "until": {"type": "string", "description": "'HH:MM', '+30m', 'mâine', 'mâine 9:00'"},
       "changed_by_others": {"type": "boolean", "description": "ora n-a schimbat-o el, ci programul altora: nu costă o amânare și "
                             "planul rămâne doar amintire"},
       "reason": {"type": "string"}}, required=["until"], fast=True)
def postpone(until: str, id: int | None = None, title: str | None = None, reason: str = "",
             changed_by_others: bool = False, ctx: ToolContext | None = None) -> dict:
    p = _find(id, title)
    d, at, win = parse_when(until)
    if p["state"] not in OPEN:
        raise TransitionError(f"„{p['title']}” e deja {label_state(p['state'])}.")
    if (at and at <= _now()) or d < clock.today():
        raise TransitionError("Ora nouă trebuie să fie în viitor.")
    if not at and d <= date.fromisoformat(p["day"]) and p["at"] is None:
        raise TransitionError("E deja pe ziua asta, oricând. Spune-mi o oră sau o altă zi.")
    if changed_by_others and p["strict"]:   # someone else sets the hour, so there is nothing for him to be held to
        get_db().update("plans", p["id"], {"strict": 0})
        p["strict"] = 0
    if not p["strict"]:
        return _shift(p, d, at, win, reason)
    left = tokens_left()
    if left <= 0:
        raise TransitionError(f"Nu mai ai amânări azi ({prefs.get('postpone_tokens_per_day')} pe zi). "
                              f"„{p['title']}” rămâne. Îl poți face acum sau, dacă e o urgență reală, "
                              f"folosi ieșirea de urgență (mai ai {emergency_left()} luna asta).")
    if p["until"] and p["at"] and at and not win:
        win = at + (_dt(p["until"]) - _dt(p["at"]))
    twin = _twin(p, d)
    _event(p["id"], "postponed", f"to={_iso(at) or d.isoformat()};reason={reason}")
    left -= 1
    tail = (f" Mai ai {left} {'amânare' if left == 1 else 'amânări'} azi." if left else " A fost ultima amânare pe azi.")
    if twin:  # a daily habit moved to tomorrow meets tomorrow's own occurrence: one is enough
        if at:
            _reschedule(twin, d, at, win)
        _move(p, "skipped")
        return {"message": f"Bine, azi sărim. „{p['title']}” rămâne {when_text(d, at or _dt(twin['at']))}.{tail}",
                "tokens_left": left, "id": twin["id"]}
    _reschedule(p, d, at, win, state="postponed", escalation_step=0, postponed_count=p["postponed_count"] + 1)
    from app.core.events import bus
    bus.publish("plan", {"id": p["id"], "state": "postponed"})
    return {"message": f"Bine, „{p['title']}” {when_text(d, at)}.{tail}", "tokens_left": left, "id": p["id"]}


def _twin(p: dict, d: date) -> dict | None:
    """The same habit's own open plan on that day."""
    if not p["habit_id"] or d.isoformat() == p["day"]:
        return None
    return get_db().one("SELECT * FROM plans WHERE habit_id = ? AND day = ? AND id != ? AND state IN ('planned','postponed')",
                        (p["habit_id"], d.isoformat(), p["id"]))


def _reschedule(p: dict, d: date, at: datetime | None, until: datetime | None, **changes) -> dict:
    """New day/hour for a plan; what Kairo does with it (lights, music) moves along if it hasn't run yet."""
    ch = {"day": d.isoformat(), "at": _iso(at), "until": _iso(until), **changes}
    ch["next_action_at"] = _iso(_first_action_at({**p, **ch})) if p["mine"] else None
    if p["actions_json"] and p["actions_at"]:
        ch["actions_at"] = _iso((at or datetime.combine(d, time(9))) - timedelta(minutes=p["lead_min"]))
    get_db().update("plans", p["id"], ch)
    return {**p, **ch}


@tool("plans_cancel", "Renunță la un plan. Liber doar dacă e la peste 12 ore sau e un obicei blând; altfel cere ieșirea de urgență.",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "reason": {"type": "string"},
       "emergency": {"type": "boolean", "description": "folosește ieșirea de urgență (limitată, apare în raport)"}},
      required=["reason"])
def cancel(reason: str, id: int | None = None, title: str | None = None, emergency: bool = False) -> dict:
    p = _find(id, title, house_too=True)
    start = _dt(p["at"]) or datetime.combine(date.fromisoformat(p["day"]), time(9))
    if not p["mine"]:  # the wake-up, a scene: Kairo's own part, free to stop
        _move(p, "cancelled", actions_at=None)
        return {"message": f"Am oprit „{p['title']}” de {when_text(date.fromisoformat(p['day']), _dt(p['at']))}."}
    if not p["strict"]:
        _move(p, "skipped")
        _event(p["id"], "cancel_reason", reason)
        day = "azi" if p["day"] <= clock.today().isoformat() else when_text(date.fromisoformat(p["day"]), None).split(",")[0]
        return {"message": f"Ok, sărim peste „{p['title']}” {day}."}
    if p["state"] == "planned" and start - _now() > timedelta(hours=CANCEL_FREE_HOURS):
        _move(p, "cancelled")
        _event(p["id"], "cancel_reason", reason)
        return {"message": f"Am scos „{p['title']}” din plan."}
    if not emergency:
        raise TransitionError(f"„{p['title']}” e prea aproape ca să renunți pur și simplu. Îl poți amâna "
                              f"(mai ai {tokens_left()} azi) sau folosi ieșirea de urgență (mai ai {emergency_left()} luna asta).")
    if emergency_left() <= 0:
        raise TransitionError("Ai folosit toate ieșirile de urgență luna asta.")
    _event(p["id"], "emergency", reason)
    _move(p, "cancelled")
    return {"message": f"Urgență folosită pentru „{p['title']}” ({reason}). Apare în raportul săptămânal. "
                       f"Mai ai {emergency_left()} luna asta."}


@tool("plans_reopen", "Redeschide un plan de azi bifat, sărit sau anulat din greșeală („nu l-am făcut de fapt”).",
      {"id": {"type": "integer"}}, required=["id"])
def reopen(id: int) -> dict:
    p = _get(id)
    if p["state"] not in ("done", "skipped", "cancelled"):
        raise TransitionError(f"„{p['title']}” e {label_state(p['state'])}, n-am ce să redeschid.")
    if p["day"] < clock.today().isoformat():
        raise TransitionError("E dintr-o zi care a trecut; rămâne cum e.")
    db = get_db()
    emergency = db.one("SELECT id FROM plan_events WHERE plan_id = ? AND event = 'emergency'", (id,))
    if emergency:
        raise TransitionError("Ai renunțat la el prin ieșirea de urgență. Spune-mi din nou ce vrei să faci și îl pun la loc.")
    at = _dt(p["at"])
    back = {**p, "state": "planned", "closed_at": None, "escalation_step": 0}
    with db.tx():
        db.run("DELETE FROM moments WHERE plan_id = ? AND source = 'plan'", (id,))
        db.update("plans", id, {"state": "planned", "closed_at": None, "escalation_step": 0,
                                "next_action_at": _iso(max(_first_action_at(back) or _now(), _now() + timedelta(minutes=10)))
                                if p["mine"] else None})
        _event(id, "reopened", p["state"])
    from app.core.events import bus
    bus.publish("plan", {"id": id, "state": "planned"})
    return {"message": f"„{p['title']}” e din nou deschis" + (f", {when_text(date.fromisoformat(p['day']), at)}." if at and at > _now() else "."),
            "id": id}


@tool("plans_update", "Schimbă titlul, notițele, importanța sau dovada unui plan (nu ora: pentru oră, amânare sau mutare).",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "notes": {"type": "string"}, "importance": {"type": "integer"},
       "proof": {"type": "string"}, "strict": {"type": "boolean"}}, required=["id"])
def update(id: int, title: str | None = None, notes: str | None = None, importance: int | None = None,
           proof: str | None = None, strict: bool | None = None) -> dict:
    p = _get(id)
    ch = {k: v for k, v in {"title": title, "notes": notes, "importance": importance, "proof": proof,
                            "strict": None if strict is None else int(strict)}.items() if v is not None}
    if p["state"] == "active" and ch.get("proof") == "none" and p["proof"] != "none":
        raise TransitionError("Nu pot scoate dovada cât timp planul e activ.")
    if p["state"] == "active" and ch.get("strict") == 0 and p["strict"]:
        raise TransitionError("Nu-l pot face blând chiar acum, când e activ. Amână-l sau fă-l.")
    if "title" in ch:
        ch["key"] = make_key(ch["title"])
    get_db().update("plans", id, ch)
    return {"message": "Am modificat planul."}


def _shift(p: dict, d: date, at: datetime | None, win: datetime | None, reason: str = "") -> dict:
    """Move a plan at no cost: it hasn't started yet, or Kairo only reminds of it."""
    if not win and at and p["until"] and p["at"]:
        win = at + (_dt(p["until"]) - _dt(p["at"]))
    twin = _twin(p, d)
    _event(p["id"], "moved", f"to={_iso(at) or d.isoformat()}" + (f";reason={reason}" if reason else ""))
    if twin:
        if at:
            _reschedule(twin, d, at, win)
        _move(p, "skipped")
        return {"message": f"Bine, îl facem {when_text(d, at or _dt(twin['at']))}.", "id": twin["id"]}
    _reschedule(p, d, at, win, state="planned", escalation_step=0)
    from app.core.events import bus
    bus.publish("plan", {"id": p["id"], "state": "planned"})
    return {"message": f"Mutat: {p['title']}, {when_text(d, at, win)}.", "id": p["id"]}


def _free_to_move(p: dict) -> bool:
    """More than an hour before it starts, changing the hour is planning, not postponing. A gentle plan always moves freely."""
    if not p["strict"]:
        return p["state"] in OPEN
    start = _dt(p["at"]) or datetime.combine(date.fromisoformat(p["day"]), checkpoints()[0] if checkpoints() else time(12))
    return p["state"] == "planned" and start - _now() >= timedelta(hours=1)


@tool("plans_move", "Mută un plan care încă n-a început (la peste o oră), fără să coste o amânare.",
      {"id": {"type": "integer"}, "when": {"type": "string"}}, required=["id", "when"])
def move(id: int, when: str) -> dict:
    p = _get(id)
    if p["state"] != "planned" and p["strict"]:
        raise TransitionError("Se poate muta liber doar înainte să înceapă. Acum folosește amânarea.")
    if not _free_to_move(p):
        raise TransitionError("Începe în mai puțin de o oră; folosește amânarea." if p["state"] in OPEN else
                              f"„{p['title']}” e deja {label_state(p['state'])}.")
    d, at, win = parse_when(when)
    if (at and at <= _now()) or d < clock.today():
        raise TransitionError("Ora nouă trebuie să fie în viitor.")
    return _shift(p, d, at, win)


@tool("plans_list", "Planurile: azi (implicit), mâine, săptămâna, deschise sau istoricul.",
      {"scope": {"type": "string", "enum": ["today", "tomorrow", "week", "open", "history"]}}, fast=True)
def list_(scope: str = "today") -> dict:
    materialize()
    db = get_db()
    t = clock.today()
    if scope == "today":
        rows = db.all("SELECT * FROM plans WHERE (day < ? AND state IN ('planned','active','postponed') AND mine = 1) "
                      "OR day = ? ORDER BY at IS NULL, COALESCE(at, day)", (t.isoformat(), t.isoformat()))
    elif scope == "tomorrow":
        rows = db.all("SELECT * FROM plans WHERE day = ? ORDER BY at IS NULL, at", ((t + timedelta(days=1)).isoformat(),))
    elif scope == "week":
        rows = db.all("SELECT * FROM plans WHERE day BETWEEN ? AND ? ORDER BY day, at IS NULL, at",
                      (t.isoformat(), (t + timedelta(days=7)).isoformat()))
    elif scope == "open":
        rows = db.all("SELECT * FROM plans WHERE state IN ('planned','active','postponed') ORDER BY day, at IS NULL, at")
    else:
        rows = db.all("SELECT * FROM plans WHERE state IN ('done','missed','skipped','cancelled','excused') "
                      "ORDER BY closed_at DESC LIMIT 100")
    out = [_out(r) for r in rows]
    msg = "; ".join(f"{r['time'] or 'oricând'} {r['title']} ({label_state(r['state'])})" for r in out) or "Nimic."
    return {"plans": out, "tokens_left": tokens_left(), "emergency_left": emergency_left(), "message": msg}


# ── tools: things you did ─────────────────────────────────────────────

@tool("life_log",
      "Notează ceva ce Sergiu A FĂCUT (din ce spune sau scrie în jurnal): „am fost la sală”, „am ținut cursul”, "
      "„am printat 3 suporturi”. Închide planul potrivit dacă e deschis. Din astea Kairo învață obiceiurile.",
      {"what": {"type": "string"}, "when": {"type": "string", "description": "'ieri', 'azi 18:00', ISO; gol = acum"}},
      required=["what"], fast=True)
def life_log(what: str, when: str | None = None, ctx: ToolContext | None = None, source: str = "spus") -> dict:
    if when:
        d, at, _ = parse_when(when, past=True)
        if d > clock.today() or (at and at > _now() + timedelta(minutes=5)):
            raise ToolError("Asta e în viitor; o notez ca plan?")
        ts, known = (at, True) if at else (datetime.combine(d, time(12)), False)
    else:
        ts, known = _now(), True
    key = make_key(what)
    closed = None
    p = best(key, get_db().all("SELECT * FROM plans WHERE mine = 1 AND state IN ('planned','active','postponed') AND day = ? "
                               "ORDER BY CASE state WHEN 'active' THEN 0 ELSE 1 END, at IS NULL, at", (ts.date().isoformat(),)))
    if p:
        _move(p, "done")
        _event(p["id"], "evidence", "spus")
        closed = p["title"]
    if not closed:
        _moment(what, source=source, when=ts, time_known=known)
    return {"message": f"Notat: {what}." + (f" ✓ {closed}" if closed else ""), "closed": closed}


# ── tools: habits ─────────────────────────────────────────────────────

def habit_days(h: dict, n: int = 14) -> list[dict]:
    """The last n days of a habit, oldest first: done, missed, skipped, open, or None when it wasn't due."""
    today = clock.today()
    since = today - timedelta(days=n - 1)
    seen = {p["d"]: p["state"] for p in get_db().all(
        "SELECT COALESCE(habit_day, day) d, state FROM plans WHERE habit_id = ? AND COALESCE(habit_day, day) >= ? ORDER BY id",
        (h["id"], since.isoformat()))}
    key = make_key(h["title"])
    did = {m["day"] for m in get_db().all("SELECT day, key FROM moments WHERE day >= ?", (since.isoformat(),))
           if same_thing(m["key"], key)} if h["mine"] else set()
    out = []
    for k in range(n):
        d = (since + timedelta(days=k)).isoformat()
        state = "done" if d in did else seen.get(d)
        out.append({"day": d, "state": "open" if state in OPEN else state})
    return out


@tool("habits_list", "Obiceiurile: cele învățate de Kairo și cele spuse.", fast=True)
def habits_list() -> dict:
    rows = [_habit_out(h) for h in get_db().all("SELECT * FROM habits WHERE status != 'oprit' ORDER BY at IS NULL, at, id")]
    msg = "; ".join(f"{h['title']} ({h['repeat_text']}{' ' + h['at'] if h['at'] else ''}, "
                    f"{'strict' if h['strict'] else 'blând'})" for h in rows) or "Niciun obicei încă."
    return {"habits": rows, "message": msg}


def _clock_text(at: str | None) -> str | None:
    """'7 jumate', '18:00' → 'HH:MM'; 'oricând' → None."""
    if not at or ascii_(at).strip() in ("", "oricand", "none", "null"):
        return None
    t = parse_when(at, day=clock.today().isoformat())[1]
    if not t:
        raise ToolError(f"Nu înțeleg ora „{at}”.")
    return t.strftime("%H:%M")


def _find_habit(id: int | None, title: str | None) -> dict:
    db = get_db()
    if id:
        h = db.one("SELECT * FROM habits WHERE id = ?", (id,))
    else:
        rows = db.all("SELECT * FROM habits WHERE status != 'oprit' ORDER BY id DESC")
        t = ascii_(title).strip()
        h = next((x for x in rows if ascii_(x["title"]) == t), None) or best(make_key(title or ""), rows) or \
            next((x for x in rows if len(t) >= 3 and t in ascii_(x["title"])), None)
    if not h:
        raise ToolError("Nu găsesc obiceiul.")
    return h


@tool("habits_update", "Schimbă un obicei: strict (Kairo insistă) sau blând, ora, zilele, pauză/reluare.",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "strict": {"type": "boolean"},
       "at": {"type": "string", "description": "HH:MM sau 'oricând'"}, "repeat": {"type": "string"},
       "status": {"type": "string", "enum": ["activ", "pauză"]}, "new_title": {"type": "string"}}, fast=True)
def habits_update(id: int | None = None, title: str | None = None, strict: bool | None = None, at: str | None = None,
                  repeat: str | None = None, status: str | None = None, new_title: str | None = None) -> dict:
    h = _find_habit(id, title)
    ch: dict = {}
    if strict is not None:
        ch["strict"] = int(strict)
    if at is not None:
        ch["at"] = _clock_text(at)
        if h["until"]:
            ch["until"] = None
    if repeat:
        ch["repeat"] = normalize_repeat(repeat)
    if status:
        ch["status"] = status
    if new_title:
        ch["title"], ch["key"] = new_title, make_key(new_title)
    db = get_db()
    db.update("habits", h["id"], ch)
    # untouched occurrences follow the habit: the next days always, today when its hour or days change
    today = clock.today().isoformat()
    since = today if ch.keys() & {"at", "repeat", "status"} else (clock.today() + timedelta(days=1)).isoformat()
    _drop("habit_id = ? AND state = 'planned' AND habit_day = day AND day >= ?", (h["id"], since))
    if ch.keys() & {"strict", "title"}:
        for p in db.all("SELECT * FROM plans WHERE habit_id = ? AND state IN ('planned','postponed') AND day = ?", (h["id"], today)):
            db.update("plans", p["id"], {k: ch[k] for k in ("strict", "title", "key") if k in ch})
    materialize()
    h = {**h, **ch}
    bits = [h["title"], describe_repeat(h["repeat"])] + ([h["at"]] if h["at"] else []) + \
           (["te țin strict de el"] if h["strict"] else ["doar te întreb"]) + (["în pauză"] if h["status"] == "pauză" else [])
    return {"message": "Obicei: " + ", ".join(bits) + ".", "id": h["id"]}


@tool("habits_forget", "Kairo uită un obicei (nu-l mai învață din nou).",
      {"id": {"type": "integer"}, "title": {"type": "string"}})
def habits_forget(id: int | None = None, title: str | None = None) -> dict:
    h = _find_habit(id, title)
    db = get_db()
    db.update("habits", h["id"], {"status": "oprit"})
    _drop("habit_id = ? AND state = 'planned'", (h["id"],))
    return {"message": f"Am uitat „{h['title']}”. Nu-l mai propun."}


@tool("habits_learn", "Kairo a observat un obicei (din jurnal sau din ce a făcut Sergiu) și îl adaugă, blând.",
      {"title": {"type": "string"}, "repeat": {"type": "string"}, "at": {"type": "string", "description": "HH:MM, opțional"},
       "why": {"type": "string", "description": "ce ai observat, scurt"}}, required=["title", "repeat", "why"])
def habits_learn(title: str, repeat: str, why: str, at: str | None = None) -> dict:
    k = make_key(title)
    for h in get_db().all("SELECT * FROM habits"):
        if same_thing(k, h["key"]):
            return {"message": f"Știu deja „{h['title']}”.", "id": h["id"], "created": False}
    hid = _create_habit(title, normalize_repeat(repeat) or "daily", _clock_text(at), origin="învățat", why=why)
    return {"message": f"Am învățat: {title} ({describe_repeat(normalize_repeat(repeat))}).", "id": hid, "created": True}


@tool("plans_wake", "Trezirea: lumina crește încet, muzică, briefing. „mâine la 7” → at='07:00', when='mâine'; "
      "„în fiecare zi la 7” → when='zilnic'.",
      {"at": {"type": "string", "description": "HH:MM"},
       "when": {"type": "string", "description": "mâine | azi | zilnic | weekdays | YYYY-MM-DD"},
       "light_minutes": {"type": "integer"}, "playlist": {"type": "string"}}, required=["at"], fast=True)
def wake(at: str, when: str = "mâine", light_minutes: int | None = None, playlist: str | None = None,
         ctx: ToolContext | None = None) -> dict:
    db = get_db()
    tpl = json.loads(json.dumps(db.kv_get("routines.template.trezire") or house.TEMPLATES["trezire"]))
    steps = tpl["steps"]
    for i, s in enumerate(steps):
        if light_minutes and s["type"] == "lights":
            s["ramp_min"] = light_minutes
        if light_minutes and s["type"] == "wait" and i == 1:
            s["minutes"] = light_minutes
        if playlist and s["type"] == "music":
            s["query"] = playlist
    lead = next((s.get("ramp_min", 0) for s in steps if s["type"] == "lights"), 0)
    text = _clock_text(at)
    if not text:
        raise ToolError("Spune-mi ora trezirii, de ex. 7:30.")
    hm = time.fromisoformat(text)
    w = ascii_(when or "maine").strip()
    rep = None
    try:
        rep = normalize_repeat(w) if w not in ("maine", "azi", "astazi") and not re.match(r"\d{4}-", w) else None
    except ToolError:
        rep = None
    if rep:
        for h in db.all("SELECT id FROM habits WHERE title = 'Trezire' AND status = 'activ'"):
            habits_forget(id=h["id"])
        _create_habit("Trezire", rep, hm.strftime("%H:%M"), mine=0, strict=0, actions=steps, lead_min=lead)
        return {"message": f"Trezirea e setată {describe_repeat(rep)} la {hm:%H:%M}: lumina pornește cu {lead} min înainte, "
                           "apoi muzica și briefing-ul."}
    d = parse_day(w)
    if datetime.combine(d, hm) <= _now():
        d += timedelta(days=1)  # "trezește-mă azi la 7" said at night after 7 is tomorrow
    for p in db.all("SELECT * FROM plans WHERE title = 'Trezire' AND day = ? AND state = 'planned'", (d.isoformat(),)):
        if p["habit_id"]:  # keep the row so the daily alarm isn't made again for that day
            _move(p, "skipped", actions_at=None)
        else:
            _drop("id = ?", (p["id"],))
    pid = _create_plan("Trezire", d, datetime.combine(d, hm), mine=0, strict=0, actions=steps, lead_min=lead,
                       source=ctx.channel if ctx else "web")
    start = (datetime.combine(d, hm) - timedelta(minutes=lead)).strftime("%H:%M")
    return {"message": f"Trezirea e setată {when_text(d, datetime.combine(d, hm))}: lumina pornește de la {start}, "
                       "apoi muzica și briefing-ul.", "id": pid}


@tool("plans_attach_actions", "Adaugă la un plan sau obicei ce face Kairo singur la ora lui (lumini, muzică, scenă…).",
      {"id": {"type": "integer", "description": "id-ul planului"}, "habit_id": {"type": "integer"},
       "steps": {"type": "array", "items": {"type": "object"}}, "template": {"type": "string", "description": "trezire | seara | noapte"},
       "lead_min": {"type": "integer"}})
def attach_actions(id: int | None = None, habit_id: int | None = None, steps: list | None = None,
                   template: str | None = None, lead_min: int = 0) -> dict:
    if template:
        if template not in house.TEMPLATES:
            raise ToolError(f"Șablon necunoscut. Am: {', '.join(house.TEMPLATES)}.")
        steps = steps or house.TEMPLATES[template]["steps"]
    house.validate(steps or [])
    db = get_db()
    data = json.dumps(steps, ensure_ascii=False)
    if habit_id:
        db.update("habits", habit_id, {"actions_json": data, "lead_min": lead_min})
        _drop("habit_id = ? AND state = 'planned' AND habit_day = day AND day >= ?", (habit_id, clock.today().isoformat()))
        materialize()
        return {"message": f"Gata: {house.summary(steps)}."}
    p = _get(id) if id else None
    if not p:
        raise ToolError("Spune-mi la ce plan.")
    start = _dt(p["at"]) or datetime.combine(date.fromisoformat(p["day"]), time(9))
    db.update("plans", p["id"], {"actions_json": data, "lead_min": lead_min,
                                 "actions_at": _iso(start - timedelta(minutes=lead_min))})
    return {"message": f"La „{p['title']}” fac: {house.summary(steps)}."}


@tool("plans_run_actions", "Rulează acum ce face Kairo la un plan (simulate=true sare peste așteptări).",
      {"id": {"type": "integer"}, "simulate": {"type": "boolean"}}, required=["id"])
async def run_actions(id: int, simulate: bool = False) -> dict:
    p = _get(id)
    if not p["actions_json"]:
        raise ToolError("Planul ăsta n-are acțiuni.")
    log = await house.run(json.loads(p["actions_json"]), speed=0 if simulate else 1)
    _event(id, "actions", "\n".join(log))
    return {"message": "Gata.", "log": log}


# ── away, physical proof ──────────────────────────────────────────────

@tool("plans_away", "Mod plecat / vacanță: planurile din perioadă nu contează ca eșec.",
      {"start": {"type": "string", "description": "YYYY-MM-DD"}, "end": {"type": "string"}, "reason": {"type": "string"}},
      required=["start", "end"])
def away(start: str, end: str, reason: str = "") -> dict:
    s, e = parse_day(start), parse_day(end)
    if e < s:
        raise ToolError("Sfârșitul e înainte de început.")
    if (e - s).days > 45:
        raise ToolError("Maxim 45 de zile odată.")
    get_db().insert("away_periods", {"start_day": s.isoformat(), "end_day": e.isoformat(), "reason": reason})
    return {"message": f"Mod plecat {s:%d.%m} – {e:%d.%m}. Nu te bat la cap; reluăm după."}


@tool("plans_away_end", "Oprește modul plecat de azi.")
def away_end() -> dict:
    t = clock.today()
    get_db().run("UPDATE away_periods SET end_day = ? WHERE ? BETWEEN start_day AND end_day",
                 ((t - timedelta(days=1)).isoformat(), t.isoformat()))
    materialize()
    return {"message": "Bine ai revenit. Reluăm de azi."}


def confirm_token(token: str) -> dict:
    """Physical proof: an NFC tag / iOS Shortcut hits /confirm/{token}."""
    db = get_db()
    p = db.one("SELECT * FROM plans WHERE confirm_token = ? AND state IN ('planned','active','postponed')", (token,))
    if not p:
        tags = db.kv_get("nfc_tags", {})
        if token in tags:
            p = db.one("SELECT * FROM plans WHERE state = 'active' AND mine = 1 ORDER BY at IS NULL, at LIMIT 1") \
                or db.one("SELECT * FROM plans WHERE state IN ('active','postponed') AND mine = 1 ORDER BY at LIMIT 1")
    if not p:
        raise ToolError("Niciun plan deschis pentru tokenul ăsta.")
    _move(p, "done")
    _event(p["id"], "evidence", "nfc")
    return {"message": f"✓ {p['title']} (confirmat fizic).", "id": p["id"]}


@tool("plans_register_tag", "Înregistrează un tag NFC / scurtătură iOS care confirmă planul activ.",
      {"name": {"type": "string"}}, required=["name"])
def register_tag(name: str) -> dict:
    db = get_db()
    tags = db.kv_get("nfc_tags", {})
    token = secrets.token_urlsafe(12)
    tags[token] = name
    db.kv_set("nfc_tags", tags)
    return {"message": f"Tag „{name}” creat. Programează-l cu URL-ul /confirm/{token}.", "token": token,
            "path": f"/confirm/{token}"}


# ── stats, tone, patterns ─────────────────────────────────────────────

def stats(days: int = 7) -> dict:
    db = get_db()
    since = _iso(_now() - timedelta(days=days))
    rows = db.all("SELECT e.event, COUNT(*) n FROM plan_events e JOIN plans p ON p.id = e.plan_id "
                  "WHERE e.ts >= ? AND p.mine = 1 GROUP BY e.event", (since,))
    c = {r["event"]: r["n"] for r in rows}
    closed = c.get("done", 0) + c.get("missed", 0)
    stopped = db.scalar("SELECT COALESCE(SUM(amount),0) FROM usage WHERE kind = 'assistant_stopped' AND day >= ?",
                        (since[:10],)) or 0
    return {"done": c.get("done", 0), "missed": c.get("missed", 0), "skipped": c.get("skipped", 0),
            "postponed": c.get("postponed", 0), "cancelled": c.get("cancelled", 0), "excused": c.get("excused", 0),
            "emergency": c.get("emergency", 0), "closed": closed,
            "rate": round(100 * c.get("done", 0) / closed) if closed else 0, "assistant_stopped": stopped}


def tone() -> str:
    forced = prefs.get("tone")
    if forced != "auto":
        return forced
    first = get_db().scalar("SELECT MIN(ts) FROM plan_events")
    if not first or (_now() - _dt(first)).days < 14:
        return "gentle"
    s = stats(7)
    if s["closed"] < 3 or s["rate"] < 50:
        return "gentle"
    return "firm" if s["rate"] >= 80 else "normal"


def patterns(days: int = 28) -> list[str]:
    db = get_db()
    since = _iso(_now() - timedelta(days=days))
    rows = db.all("""SELECT e.event, p.at FROM plan_events e JOIN plans p ON p.id = e.plan_id
                     WHERE e.ts >= ? AND e.event IN ('postponed','missed') AND p.at IS NOT NULL""", (since,))
    cnt: Counter = Counter()
    for r in rows:
        dt = _dt(r["at"])
        cnt[(dt.weekday(), dt.hour, r["event"])] += 1
    names = ["lunea", "marțea", "miercurea", "joia", "vinerea", "sâmbăta", "duminica"]
    return [f"{names[wd]} la {h:02d}:00 {'amâni' if ev == 'postponed' else 'ratezi'} des ({n}×)"
            for (wd, h, ev), n in cnt.most_common(5) if n >= 2]


@tool("plans_report", "Raportul săptămânal: făcute, amânate, ratate, urgențe, tipare, obiceiuri noi.")
def report() -> dict:
    s = stats(7)
    pats = patterns()
    lines = [f"📋 Săptămâna: {s['done']} făcute, {s['postponed']} amânări, {s['missed']} ratate"
             + (f", {s['excused']} scuzate (plecat)" if s["excused"] else "") + f". Rată: {s['rate']}%."]
    if s["emergency"]:
        lines.append(f"Ieșire de urgență folosită de {s['emergency']} ori.")
    if s["assistant_stopped"]:
        lines.append(f"M-ai oprit de {s['assistant_stopped']} ori.")
    if pats:
        lines.append("Tipare: " + "; ".join(pats) + ".")
    db = get_db()
    missed = db.all("SELECT title FROM plans WHERE state='missed' AND closed_at >= ? ORDER BY closed_at",
                    (_iso(_now() - timedelta(days=7)),))
    if missed:
        lines.append("Ratate: " + ", ".join(m["title"] for m in missed) + ".")
    new = db.all("SELECT title FROM habits WHERE origin = 'învățat' AND created_at >= ?", (_iso(_now() - timedelta(days=7)),))
    if new:
        lines.append("Obiceiuri noi văzute: " + ", ".join(h["title"] for h in new) + ".")
    return {"message": "\n".join(lines), "stats": s, "patterns": pats}


# ── learning habits from what you did ─────────────────────────────────

def learn(now: datetime | None = None, notify: bool = True) -> list[dict]:
    """Moments that repeat (≥ learn_min_days different days in the last 3 weeks) become gentle habits.
    Deterministic, offline, cheap. The brain adds the ones only text can reveal (habits_learn)."""
    if not prefs.get("learn_habits"):
        return []
    now = now or _now()
    db = get_db()
    since = (now.date() - timedelta(days=21)).isoformat()
    rows = db.all("""SELECT m.* FROM moments m LEFT JOIN plans p ON p.id = m.plan_id
                     WHERE m.day >= ? AND (p.habit_id IS NULL)""", (since,))
    known = db.all("SELECT key FROM habits")
    groups: dict[str, list[dict]] = {}
    for r in rows:
        k = topic(r["key"])
        if k:
            groups.setdefault(k, []).append(r)
    made = []
    for stem, items in groups.items():
        days = sorted({i["day"] for i in items})
        if len(days) < prefs.get("learn_min_days"):
            continue
        if any(stem in h["key"].split() for h in known):
            continue
        wds = Counter(date.fromisoformat(d).weekday() for d in days)
        if len(days) >= 12:
            rep = "daily"
        elif set(wds) <= {0, 1, 2, 3, 4} and len(wds) >= 4:
            rep = "weekdays"
        else:
            weeks = len({date.fromisoformat(d).isocalendar()[1] for d in days})
            need = max(1, -(-weeks // 2))  # a weekday that shows up in at least half of the weeks
            often = sorted(w for w, n in wds.items() if n >= need)
            if sum(wds[w] for w in often) < 0.75 * len(days):
                continue  # no rhythm yet (scattered days) – the brain may still see one in the journal
            rep = "weekly:" + ",".join(WEEKDAYS[w] for w in often)
        mins = [(_dt(i["ts"]).hour * 60 + _dt(i["ts"]).minute) for i in items if i["time_known"]]
        at = None
        if len(mins) >= 2 and max(mins) - min(mins) <= 90:
            m = int(statistics.median(mins)) // 5 * 5
            at = f"{m // 60:02d}:{m % 60:02d}"
        title = Counter(_pretty(i["title"]) for i in items).most_common(1)[0][0]
        why = f"{len(days)} zile din ultimele 3 săptămâni ({describe_repeat(rep)})" + (f", de obicei pe la {at}" if at else "")
        hid = _create_habit(title, rep, at, origin="învățat", why=why)
        known.append({"key": make_key(title)})
        made.append({"id": hid, "title": title, "repeat": rep, "at": at, "why": why})
        if notify:
            from app.core.notify import send
            send(f"Am observat ceva: {title.lower()}, {why}. L-am trecut la obiceiuri; te întreb doar dacă l-ai făcut. "
                 "Vrei să te țin strict de el?",
                 buttons=[[{"text": "Da, ține-mă", "data": f"hstrict:{hid}"}, {"text": "Doar întreabă", "data": f"hok:{hid}"}],
                          [{"text": "Nu e obicei", "data": f"hno:{hid}"}]], kind="habit")
    return made


def _pretty(title: str) -> str:
    t = re.sub(r"^(am\s+)?(fost|mers|merg|facut|făcut|ținut|tinut)\s+(la\s+|pe\s+)?", "", title.strip(), flags=re.I)
    return (t[:1].upper() + t[1:]).strip(" .") or title


# ── the scheduler step ────────────────────────────────────────────────

def due_actions(now: datetime | None = None) -> list[dict]:
    """Advance every plan whose time came. Returns what to perform (notify / speak / led / run house actions);
    the scheduler executes them. Pure state logic lives here."""
    now = now or _now()
    db = get_db()
    materialize(now=now)
    out: list[dict] = []
    # Kairo's own part (lights, music…) runs once, independent of yours
    for p in db.all("SELECT * FROM plans WHERE actions_at IS NOT NULL AND actions_at <= ? AND state IN ('planned','active','postponed')",
                    (_iso(now),)):
        db.update("plans", p["id"], {"actions_at": None})
        if now - _dt(p["actions_at"]) <= timedelta(minutes=30) and not is_away(now.date()):
            out.append({"type": "run_actions", "plan": _out(p), "steps": json.loads(p["actions_json"] or "[]")})
            _event(p["id"], "actions", "")
        if not p["mine"]:
            _move(p, "done")
    ladder = ladder_minutes()
    for p in db.all("SELECT * FROM plans WHERE mine = 1 AND state IN ('planned','postponed','active') "
                    "AND next_action_at IS NOT NULL AND next_action_at <= ? ORDER BY next_action_at", (_iso(now),)):
        d = date.fromisoformat(p["day"])
        if p["state"] in ("planned", "postponed"):
            if is_away(d):
                _move(p, "excused")
                continue
            p = _move(p, "active", escalation_step=0, next_action_at=_iso(now))
        step = p["escalation_step"]
        end = _dt(p["until"]) or (None if p["at"] else day_end(d))
        info = {"plan": _out(p), "step": step, "tokens_left": tokens_left()}
        if not p["strict"]:
            # gentle: one check-in, then quietly skipped at the end of the day
            if step == 0:
                out.append({"type": "checkin", **info})
                _event(p["id"], "nudged", "checkin")
                db.update("plans", p["id"], {"escalation_step": 1, "next_action_at": _iso(max(now, day_end(d)))})
            else:
                _move(p, "skipped")
            continue
        if not p["at"]:
            # flexible strict plan: a reminder at each checkpoint, then missed at the end of the day
            cps = [datetime.combine(d, c) for c in checkpoints()]
            later = [c for c in cps if c > now]
            if now >= day_end(d):
                _move(p, "missed")
                out.append({"type": "missed", **info})
                continue
            kind = "insist" if not later else "telegram"
            if not prefs.get("ladder_voice") and kind == "insist":
                kind = "telegram"
            out.append({"type": kind, **info})
            _event(p["id"], "nudged", kind)
            db.update("plans", p["id"], {"escalation_step": step + 1, "next_action_at": _iso(later[0] if later else day_end(d))})
            continue
        start = _dt(p["at"])
        if end and end - start >= LONG_WINDOW:
            # "diseară", "după-amiază": there is time. A word at the start, one in the middle, a last call before the end
            if now >= end:
                _move(p, "missed")
                out.append({"type": "missed", **info})
                continue
            later = [t for t in (start + (end - start) / 2, end - timedelta(minutes=30)) if t > now + timedelta(minutes=5)]
            kind = "telegram" if later else ("insist" if p["importance"] > 1 else "telegram_soft")
            out.append({"type": kind, **info})
            _event(p["id"], "nudged", kind)
            db.update("plans", p["id"], {"escalation_step": step + 1, "next_action_at": _iso(later[0] if later else end)})
            continue
        if step >= len(ladder) - 1:
            if end and now < end:
                db.update("plans", p["id"], {"next_action_at": _iso(min(end, now + timedelta(minutes=15)))})
                out.append({"type": "insist", **info})
                _event(p["id"], "nudged", "insist")
                continue
            _move(p, "missed")
            out.append({"type": "missed", **info})
            continue
        kind = LADDER[min(step, len(LADDER) - 1)]
        if p["importance"] == 1 and kind in ("voice", "led", "insist"):
            kind = "telegram_soft"
        elif (kind == "voice" and not prefs.get("ladder_voice")) or (kind == "led" and not prefs.get("ladder_led")):
            kind = "telegram_soft"
        out.append({"type": kind, **info})
        _event(p["id"], "nudged", kind)
        nxt = start + timedelta(minutes=ladder[step + 1])
        if nxt <= now:
            nxt = now + timedelta(minutes=max(1, ladder[step + 1] - ladder[step]))
        db.update("plans", p["id"], {"escalation_step": step + 1, "next_action_at": _iso(nxt)})
    return out


# ── the day, for the screens ──────────────────────────────────────────

def day_view(d: date | None = None) -> dict:
    """Everything of one day in one list, ordered by time: your plans, Kairo's own actions, flexible ones last."""
    materialize()
    d = d or clock.today()
    db = get_db()
    rows = db.all("SELECT * FROM plans WHERE day = ? OR (? = ? AND day < ? AND mine = 1 AND state IN ('planned','active','postponed'))",
                  (d.isoformat(), d.isoformat(), clock.today().isoformat(), d.isoformat()))
    items = [_out(r) for r in rows]
    items.sort(key=lambda x: (x["time"] is None, x["time"] or "", x["id"]))
    did = [{"title": m["title"], "time": m["ts"][11:16] if m["time_known"] else None, "source": m["source"]}
           for m in db.all("SELECT * FROM moments WHERE day = ? AND source != 'plan' ORDER BY ts", (d.isoformat(),))]
    from app.modules import agenda
    return {"day": d.isoformat(), "items": items, "did": did, "events": agenda.events(d),
            "sunrise": house.sun_time(d).strftime("%H:%M"), "sunset": house.sun_time(d, "sunset").strftime("%H:%M")}
