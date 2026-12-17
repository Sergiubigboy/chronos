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
       │          ├─postpone (token, concrete new time or day)──▶ postponed ──▶ active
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
import unicodedata
from collections import Counter
from datetime import date, datetime, time, timedelta

from app.core import clock, prefs
from app.core.db import get_db
from app.core.tools import ToolContext, ToolError, tool
from app.modules import actions as house

OPEN = ("planned", "active", "postponed")
CLOSED = ("done", "missed", "skipped", "cancelled", "excused")
ALLOWED = {
    "planned": {"active", "cancelled", "excused", "done", "postponed", "skipped", "missed"},
    "postponed": {"active", "cancelled", "excused", "done", "skipped", "missed"},
    "active": {"done", "postponed", "missed", "skipped", "cancelled", "excused"},
}
CANCEL_FREE_HOURS = 12
LADDER = ("telegram", "voice", "led", "insist", "missed")
WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
DAY_NAMES = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]
SHORT_DAYS = ["lu", "ma", "mi", "jo", "vi", "sâ", "du"]


class TransitionError(ToolError):
    pass


# ── words → keys (to match "am fost la sală" with the plan "Sală – picioare") ──────────────

STOP = set("""a ai al ale am ar as asa au azi ca care catre ce cel cea cu cum da dar de dau deci din dintre dupa e
ei el ea era este eu fac facem faci facut fi fiecare fost iar ieri il im imi in inca intr intre ioc iti la le lui m
ma mai maine mi mea meu mers merg mers-am mult n ne nici niste nu o ora ore pe pentru peste poimaine pana pot prin
putin s sa sau se si sunt ta tau te tot trebuie u un una unde va vom vor vreau vrea zi zilei ziua iar acum apoi
cand cat cate ceva dus duc ma-am m-am am-o l-am ii doar bine azi-dimineata seara dimineata pranz noaptea astazi""".split())
ALIASES = {"sali": "sala", "gym": "sala", "antr": "sala", "fitn": "sala", "alerg": "aler", "cycl": "cycl",
           "spin": "cycl", "manc": "mana", "mance": "mana", "trez": "trez"}


def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def stems(text: str) -> list[str]:
    out: list[str] = []
    for w in re.findall(r"[a-z0-9]+", _ascii(text)):
        if w in STOP or len(w) < 3 or w.isdigit():
            continue
        s = ALIASES.get(w[:5]) or ALIASES.get(w[:4]) or w[:4]
        if s not in out:
            out.append(s)
    return out


def make_key(text: str) -> str:
    return " ".join(stems(text))


def same_thing(a: str, b: str) -> bool:
    sa, sb = set(a.split()), set(b.split())
    return bool(sa and sb and sa & sb)


# ── time words ────────────────────────────────────────────────────────

PARTS_OF_DAY = {  # vague time → a window, so "mâine seară" needs no exact hour
    "dimineata": ("08:00", "12:00"), "dimineață": ("08:00", "12:00"), "la pranz": ("12:00", "15:00"),
    "la prânz": ("12:00", "15:00"), "pranz": ("12:00", "15:00"), "dupa-amiaza": ("14:00", "18:00"),
    "după-amiază": ("14:00", "18:00"), "dupa amiaza": ("14:00", "18:00"), "seara": ("18:00", "22:00"),
    "seară": ("18:00", "22:00"), "diseara": ("18:00", "22:00"), "diseară": ("18:00", "22:00"),
}


def _now() -> datetime:
    return clock.now()


def _iso(dt: datetime | None) -> str | None:
    return clock.iso(dt) if dt else None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def parse_day(s: str | None, base: date | None = None) -> date:
    base = base or clock.today()
    if not s:
        return base
    t = _ascii(s).strip()
    if t in ("azi", "astazi", "today", "acum", "diseara"):
        return base
    if t in ("ieri", "yesterday"):
        return base - timedelta(days=1)
    if t == "alaltaieri":
        return base - timedelta(days=2)
    if t in ("maine", "tomorrow"):
        return base + timedelta(days=1)
    if t == "poimaine":
        return base + timedelta(days=2)
    names = [_ascii(n) for n in DAY_NAMES]
    for i, n in enumerate(names):
        if t in (n, f"{n}a", f"pe {n}", f"{n} viitoare"):
            k = (i - base.weekday()) % 7 or 7
            return base + timedelta(days=k)
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        pass
    m = re.match(r"^(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?$", t)
    if m:
        y = int(m.group(3)) if m.group(3) else base.year
        y = y + 2000 if y < 100 else y
        try:
            d = date(y, int(m.group(2)), int(m.group(1)))
        except ValueError as e:
            raise ToolError(f"Nu înțeleg ziua „{s}”.") from e
        return d if d >= base or m.group(3) else date(y + 1, d.month, d.day)
    raise ToolError(f"Nu înțeleg ziua „{s}”.")


def _hhmm(t: str) -> time | None:
    m = re.match(r"^(?:la\s+|ora\s+)*(\d{1,2})(?:[:.h](\d{2}))?$", t.strip())
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2) or 0)
    if hh > 23 or mm > 59:
        raise ToolError("Oră invalidă.")
    return time(hh, mm)


def parse_when(when: str | None, day: str | None = None) -> tuple[date, datetime | None, datetime | None]:
    """→ (day, at, until). `at` is None when only the day is known ("mâine")."""
    base = _now()
    d = parse_day(day) if day else None
    if not when:
        return (d or base.date()), None, None
    t = _ascii(when).strip()
    try:  # ISO
        dt = datetime.fromisoformat(when.strip()).replace(tzinfo=None, microsecond=0)
        if len(when.strip()) <= 10:
            return dt.date(), None, None
        return dt.date(), dt, None
    except ValueError:
        pass
    m = re.match(r"^(?:\+|peste\s+)(\d+)\s*(m|min|minute|h|ore|ora)?", t)
    if m:
        n = int(m.group(1))
        unit = m.group(2) or "m"
        dt = (base + (timedelta(hours=n) if unit.startswith(("h", "o")) else timedelta(minutes=n))).replace(second=0, microsecond=0)
        return dt.date(), dt, None
    # "mâine 7:30", "luni seara", "vineri", "18:00", "seara"
    words = t.split()
    day_part = None
    for k in (2, 1):
        if len(words) >= k:
            try:
                day_part = parse_day(" ".join(words[:k]))
                words = words[k:]
                break
            except ToolError:
                continue
    rest = " ".join(words).replace("pe la ", "").replace("in jur de ", "").strip()
    d = d or day_part or base.date()
    if not rest:
        return d, None, None
    for word, (a, b) in PARTS_OF_DAY.items():
        if rest == _ascii(word):
            return d, datetime.combine(d, time.fromisoformat(a)), datetime.combine(d, time.fromisoformat(b))
    hm = _hhmm(rest)
    if hm is None:
        raise ToolError(f"Nu înțeleg ora „{when}”. Merge „18:30”, „mâine”, „vineri seara”, „peste 30 min”.")
    dt = datetime.combine(d, hm)
    if day_part is None and not day and dt < base - timedelta(minutes=1):
        # "la 6" said at 15:00 means 18:00 when that makes sense, otherwise tomorrow
        if hm.hour < 12 and datetime.combine(d, time(hm.hour + 12, hm.minute)) > base:
            dt = datetime.combine(d, time(hm.hour + 12, hm.minute))
        else:
            dt += timedelta(days=1)
    return dt.date(), dt, None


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
    r = _ascii(rule).strip()
    simple = {"zilnic": "daily", "daily": "daily", "in fiecare zi": "daily", "weekdays": "weekdays",
              "in timpul saptamanii": "weekdays", "lucratoare": "weekdays", "weekend": "weekend", "monthly": "monthly"}
    if r in simple:
        return simple[r]
    if r.startswith("weekly:"):
        return "weekly:" + r[7:].upper().replace(" ", "")
    if re.match(r"every:\d+d$", r):
        return r
    found = [WEEKDAYS[i] for i, n in enumerate(DAY_NAMES) if _ascii(n)[:3] in r]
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
        return ", ".join(SHORT_DAYS[WEEKDAYS.index(x)] for x in r[7:].split(",") if x in WEEKDAYS)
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
    return [time.fromisoformat(x.strip()) for x in str(prefs.get("flex_checkpoints")).split(",") if x.strip()]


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
           "habit_id": habit_id, "origin": origin, "source": source, "state": "planned",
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
    o["time"] = p["at"][11:16] if p["at"] else None
    o["until_time"] = p["until"][11:16] if p["until"] else None
    return o


def _habit_out(h: dict) -> dict:
    steps = json.loads(h["actions_json"]) if h.get("actions_json") else None
    return {**{k: h[k] for k in ("id", "title", "repeat", "at", "until", "mine", "strict", "importance", "origin",
                                  "status", "why", "lead_min", "created_at")},
            "repeat_text": describe_repeat(h["repeat"]), "actions": house.summary(steps) if steps else ""}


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
            if db.one("SELECT id FROM plans WHERE habit_id = ? AND day = ?", (h["id"], d.isoformat())):
                continue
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
       "until": {"type": "string", "description": "sfârșitul ferestrei sau termenul (HH:MM)"},
       "repeat": {"type": "string", "description": "zilnic | weekdays | weekend | 'luni, miercuri' | every:3d"},
       "strict": {"type": "boolean", "description": "implicit da: Kairo insistă. Nu = doar o amintire blândă"},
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
    return {"message": f"Notat: {title} – {when_text(d, at, win)}.", "id": pid}


def when_text(d: date, at: datetime | None, until: datetime | None = None) -> str:
    t = clock.today()
    day = "azi" if d == t else "mâine" if d == t + timedelta(days=1) else \
        DAY_NAMES[d.weekday()] if 0 < (d - t).days < 7 else f"{d:%d.%m}"
    if not at:
        return f"{day}, oricând"
    if until:
        return f"{day} {at:%H:%M}–{until:%H:%M}"
    return f"{day} la {at:%H:%M}"


def _find(id: int | None, title: str | None, states=OPEN, day: date | None = None) -> dict:
    db = get_db()
    if id:
        return _get(id)
    rows = db.all(f"SELECT * FROM plans WHERE mine = 1 AND state IN ({','.join('?' * len(states))}) ORDER BY "
                  "CASE state WHEN 'active' THEN 0 WHEN 'postponed' THEN 1 ELSE 2 END, day, at IS NULL, at", states)
    if day:
        rows = [r for r in rows if r["day"] <= day.isoformat()] or rows
    if title:
        k = make_key(title)
        t = title.lower()
        rows = [r for r in rows if t in r["title"].lower() or r["title"].lower() in t] or \
               [r for r in rows if same_thing(k, r["key"])]
    if not rows:
        raise ToolError("Nu găsesc planul." if title else "Nu ai nimic deschis acum.")
    return rows[0]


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


@tool("plans_postpone", "Amână un plan la o oră sau zi nouă concretă. Folosește un jeton (limitat pe zi).",
      {"id": {"type": "integer"}, "title": {"type": "string"},
       "until": {"type": "string", "description": "'HH:MM', '+30m', 'mâine', 'mâine 9:00'"},
       "reason": {"type": "string"}}, required=["until"], fast=True)
def postpone(until: str, id: int | None = None, title: str | None = None, reason: str = "",
             ctx: ToolContext | None = None) -> dict:
    p = _find(id, title)
    d, at, _ = parse_when(until)
    if at and at <= _now():
        raise TransitionError("Ora nouă trebuie să fie în viitor.")
    if not at and d <= date.fromisoformat(p["day"]) and p["at"] is None:
        raise TransitionError("E deja pe ziua asta, oricând. Spune-mi o oră sau o altă zi.")
    left = tokens_left()
    if left <= 0:
        raise TransitionError(f"Nu mai ai jetoane de amânare azi ({prefs.get('postpone_tokens_per_day')}/zi). "
                              f"„{p['title']}” rămâne. Îl poți face acum sau, dacă e o urgență reală, "
                              f"folosi ieșirea de urgență (mai ai {emergency_left()} luna asta).")
    changes = {"day": d.isoformat(), "at": _iso(at), "escalation_step": 0, "postponed_count": p["postponed_count"] + 1,
               "state": "postponed"}
    if p["until"] and at:
        span = _dt(p["until"]) - _dt(p["at"]) if p["at"] else timedelta(hours=1)
        changes["until"] = _iso(at + span)
    elif not at:
        changes["until"] = None
    changes["next_action_at"] = _iso(_first_action_at({**p, **changes}))
    get_db().update("plans", p["id"], changes)
    _event(p["id"], "postponed", f"to={changes['at'] or changes['day']};reason={reason}")
    from app.core.events import bus
    bus.publish("plan", {"id": p["id"], "state": "postponed"})
    left -= 1
    return {"message": f"Bine, „{p['title']}” {when_text(d, at)}. Îți mai rămâne {left} "
                       f"{'jeton' if left == 1 else 'jetoane'} azi.", "tokens_left": left}


@tool("plans_cancel", "Renunță la un plan. Liber doar dacă e la peste 12 ore sau e un obicei blând; altfel cere ieșirea de urgență.",
      {"id": {"type": "integer"}, "title": {"type": "string"}, "reason": {"type": "string"},
       "emergency": {"type": "boolean", "description": "folosește ieșirea de urgență (limitată, apare în raport)"}},
      required=["reason"])
def cancel(reason: str, id: int | None = None, title: str | None = None, emergency: bool = False) -> dict:
    p = _find(id, title)
    start = _dt(p["at"]) or datetime.combine(date.fromisoformat(p["day"]), time(9))
    if not p["strict"]:
        _move(p, "skipped")
        _event(p["id"], "cancel_reason", reason)
        return {"message": f"Ok, sărim peste „{p['title']}” azi."}
    if p["state"] == "planned" and start - _now() > timedelta(hours=CANCEL_FREE_HOURS):
        _move(p, "cancelled")
        _event(p["id"], "cancel_reason", reason)
        return {"message": f"Am scos „{p['title']}” din plan."}
    if not emergency:
        raise TransitionError(f"„{p['title']}” e prea aproape ca să renunți pur și simplu. Îl poți amâna cu un jeton "
                              f"(mai ai {tokens_left()}) sau folosi ieșirea de urgență (mai ai {emergency_left()} luna asta).")
    if emergency_left() <= 0:
        raise TransitionError("Ai folosit toate ieșirile de urgență luna asta.")
    _event(p["id"], "emergency", reason)
    _move(p, "cancelled")
    return {"message": f"Urgență folosită pentru „{p['title']}” ({reason}). Apare în raportul săptămânal. "
                       f"Mai ai {emergency_left()} luna asta."}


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


@tool("plans_move", "Mută un plan care încă n-a început (la peste o oră), fără jeton.",
      {"id": {"type": "integer"}, "when": {"type": "string"}}, required=["id", "when"])
def move(id: int, when: str) -> dict:
    p = _get(id)
    if p["state"] != "planned":
        raise TransitionError("Se poate muta liber doar înainte să înceapă. Acum folosește amânarea.")
    start = _dt(p["at"]) or datetime.combine(date.fromisoformat(p["day"]), checkpoints()[0] if checkpoints() else time(12))
    if start - _now() < timedelta(hours=1):
        raise TransitionError("Începe în mai puțin de o oră; folosește amânarea.")
    d, at, win = parse_when(when)
    ch = {"day": d.isoformat(), "at": _iso(at), "until": _iso(win)}
    ch["next_action_at"] = _iso(_first_action_at({**p, **ch})) if p["mine"] else None
    if p["actions_json"]:
        ch["actions_at"] = _iso((at or datetime.combine(d, time(9))) - timedelta(minutes=p["lead_min"]))
    get_db().update("plans", id, ch)
    _event(id, "moved", f"to={ch['at'] or ch['day']}")
    return {"message": f"Mutat: {when_text(d, at, win)}."}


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
        d, at, _ = parse_when(when)
        if d > clock.today():
            raise ToolError("Asta e în viitor; o notez ca plan?")
        ts, known = (at, True) if at else (datetime.combine(d, time(12)), False)
    else:
        ts, known = _now(), True
    key = make_key(what)
    closed = None
    for p in get_db().all("SELECT * FROM plans WHERE mine = 1 AND state IN ('planned','active','postponed') AND day = ?",
                          (ts.date().isoformat(),)):
        if same_thing(key, p["key"]):
            _move(p, "done")
            _event(p["id"], "evidence", "spus")
            closed = p["title"]
            break
    if not closed:
        _moment(what, source=source, when=ts, time_known=known)
    return {"message": f"Notat: {what}." + (f" ✓ {closed}" if closed else ""), "closed": closed}


# ── tools: habits ─────────────────────────────────────────────────────

@tool("habits_list", "Obiceiurile: cele învățate de Kairo și cele spuse.", fast=True)
def habits_list() -> dict:
    rows = [_habit_out(h) for h in get_db().all("SELECT * FROM habits WHERE status != 'oprit' ORDER BY at IS NULL, at, id")]
    msg = "; ".join(f"{h['title']} ({h['repeat_text']}{' ' + h['at'] if h['at'] else ''}, "
                    f"{'strict' if h['strict'] else 'blând'})" for h in rows) or "Niciun obicei încă."
    return {"habits": rows, "message": msg}


def _find_habit(id: int | None, title: str | None) -> dict:
    db = get_db()
    if id:
        h = db.one("SELECT * FROM habits WHERE id = ?", (id,))
    else:
        k = make_key(title or "")
        h = next((x for x in db.all("SELECT * FROM habits WHERE status != 'oprit' ORDER BY id DESC")
                  if (title or "").lower() in x["title"].lower() or same_thing(k, x["key"])), None)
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
        ch["at"] = None if _ascii(at) in ("", "oricand", "none") else (_hhmm(_ascii(at)) or time(0)).strftime("%H:%M")
    if repeat:
        ch["repeat"] = normalize_repeat(repeat)
    if status:
        ch["status"] = status
    if new_title:
        ch["title"], ch["key"] = new_title, make_key(new_title)
    db = get_db()
    db.update("habits", h["id"], ch)
    # future, untouched occurrences follow the habit
    db.run("DELETE FROM plan_events WHERE plan_id IN (SELECT id FROM plans WHERE habit_id = ? AND state = 'planned' AND day > ?)",
           (h["id"], clock.today().isoformat()))
    db.run("DELETE FROM plans WHERE habit_id = ? AND state = 'planned' AND day > ?", (h["id"], clock.today().isoformat()))
    if "strict" in ch:
        db.run("UPDATE plans SET strict = ? WHERE habit_id = ? AND state = 'planned' AND day = ?",
               (ch["strict"], h["id"], clock.today().isoformat()))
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
    db.run("DELETE FROM plan_events WHERE plan_id IN (SELECT id FROM plans WHERE habit_id = ? AND state = 'planned')", (h["id"],))
    db.run("DELETE FROM plans WHERE habit_id = ? AND state = 'planned'", (h["id"],))
    return {"message": f"Am uitat „{h['title']}”. Nu-l mai propun."}


@tool("habits_learn", "Kairo a observat un obicei (din jurnal sau din ce a făcut Sergiu) și îl adaugă, blând.",
      {"title": {"type": "string"}, "repeat": {"type": "string"}, "at": {"type": "string", "description": "HH:MM, opțional"},
       "why": {"type": "string", "description": "ce ai observat, scurt"}}, required=["title", "repeat", "why"])
def habits_learn(title: str, repeat: str, why: str, at: str | None = None) -> dict:
    k = make_key(title)
    for h in get_db().all("SELECT * FROM habits"):
        if same_thing(k, h["key"]):
            return {"message": f"Știu deja „{h['title']}”.", "id": h["id"], "created": False}
    hm = _hhmm(_ascii(at)) if at else None
    hid = _create_habit(title, normalize_repeat(repeat) or "daily", hm.strftime("%H:%M") if hm else None,
                        origin="învățat", why=why)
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
    hm = _hhmm(at.replace(".", ":"))
    if not hm:
        raise ToolError("Spune-mi ora trezirii, de ex. 7:30.")
    w = _ascii(when or "maine").strip()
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
    for p in db.all("SELECT * FROM plans WHERE title = 'Trezire' AND day = ? AND state = 'planned'", (d.isoformat(),)):
        db.run("DELETE FROM plan_events WHERE plan_id = ?", (p["id"],))
        db.run("DELETE FROM plans WHERE id = ?", (p["id"],))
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
        db.run("DELETE FROM plans WHERE habit_id = ? AND state = 'planned' AND day > ?", (habit_id, clock.today().isoformat()))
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
        k = r["key"].split()
        if not k:
            continue
        groups.setdefault(k[0], []).append(r)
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
    return {"day": d.isoformat(), "items": items, "did": did,
            "sunrise": house.sun_time(d).strftime("%H:%M"), "sunset": house.sun_time(d, "sunset").strftime("%H:%M")}
