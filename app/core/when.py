"""Romanian time words → dates and hours. "mâine la 8 dimineața", "peste o oră", "vineri seara", "la 7 jumate"."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, time, timedelta

from app.core import clock
from app.core.tools import ToolError

DAY_NAMES = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]
_DAYS = ["luni", "marti", "miercuri", "joi", "vineri", "sambata", "duminica"]
_MONTHS = ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "noi", "dec"]
_NUMBERS = {w: i for i, ws in enumerate((
    "zero", "un una unu o", "doi doua", "trei", "patru", "cinci", "sase", "sapte", "opt", "noua", "zece", "unsprezece",
    "doisprezece douasprezece", "treisprezece", "paisprezece", "cincisprezece", "saisprezece", "saptesprezece",
    "optsprezece", "nouasprezece", "douazeci")) for w in ws.split()}

# a vague part of the day becomes a window, so "mâine seară" needs no exact hour
WINDOWS = {"dimineata": ("08:00", "12:00"), "pranz": ("12:00", "15:00"), "amiaza": ("14:00", "18:00"),
           "seara": ("18:00", "22:00"), "noapte": ("22:00", "23:30")}
_PARTS = [("dupa-amiaza", "amiaza"), ("dupa amiaza", "amiaza"), ("dupa-masa", "amiaza"), ("dupa masa", "amiaza"),
          ("dimineata", "dimineata"), ("dimineati", "dimineata"), ("pranz", "pranz"), ("amiaza", "pranz"),
          ("seara", "seara"), ("seare", "seara"), ("noaptea", "noapte"), ("noapte", "noapte")]
_FILLER = {"la", "pe", "in", "de", "din", "ora", "orele", "cam", "jur", "undeva", "pana", "spre", "azi", "cel", "tarziu",
           "abia", "fix", "si", "pentru"}
_DURATION = re.compile(
    r"(?:\+\s*|\b(?:peste|in|dupa)\s+)(?:(?P<half>(?:o\s+)?jumatate|(?:un\s+)?sfert)\s+(?:de\s+)?ora"
    r"|(?P<n>\d+|[a-z]+)\s*(?:de\s+)?(?P<unit>minute|minut|min|m|ore|ora|h|zile|zi|saptamani|saptamana)\b"
    r"(?P<extra>\s+si\s+(?:jumatate|jumate|un\s+sfert))?)")


def ascii_(s: str | None) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def _number(w: str) -> int | None:
    return int(w) if w.isdigit() else _NUMBERS.get(w)


def _named_day(name: str, base: date) -> date:
    return base + timedelta(days=(_DAYS.index(name) - base.weekday()) % 7 or 7)


def _take_day(t: str, base: date) -> tuple[date | None, str, str | None]:
    """Cut the day out of the text → (day, what is left, part of day implied by the word)."""
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        try:
            return date(*map(int, m.groups())), t[:m.start()] + " " + t[m.end():], None
        except ValueError:
            return None, t, None
    for rx, delta, part in ((r"\bpoimaine\b", 2, None), (r"\bmaine\b|\btomorrow\b", 1, None), (r"\bdiseara\b", 0, "seara"),
                            (r"\bla noapte\b", 0, "noapte"), (r"\balaltaieri\b", -2, None), (r"\baseara\b", -1, "seara"),
                            (r"\b(?:ieri|yesterday)\b", -1, None), (r"\b(?:azi|astazi|today|acum)\b", 0, None)):
        m = re.search(rx, t)
        if m:
            return base + timedelta(days=delta), t[:m.start()] + " " + t[m.end():].lstrip("-"), part
    m = re.search(r"\b(?:pe\s+)?(" + "|".join(_DAYS) + r")(?:a)?(?:\s+(?:viitoare|viitor|asta))?\b", t)
    if m:
        return _named_day(m.group(1), base), t[:m.start()] + " " + t[m.end():], None
    m = re.search(r"\b(?:pe\s+)?(\d{1,2})\s+(" + "|".join(_MONTHS) + r")[a-z]*(?:\s+(\d{4}))?\b", t)
    if m:
        d = _calendar(int(m.group(1)), _MONTHS.index(m.group(2)) + 1, m.group(3), base)
        return d, t[:m.start()] + " " + t[m.end():], None
    # "până în 23", "pe 23" is a date; "la 23" is an hour
    m = re.search(r"\b(?:pe|in)\s+(?:data\s+de\s+)?(\d{1,2})(?!\s*[:./h\d])(?!\s+(?:de\b|min|ora|ore|zi|sapt|" + "|".join(_MONTHS) + r"))\b", t)
    if m and 1 <= int(m.group(1)) <= 31:
        n = int(m.group(1))
        for k in range(3):      # the next month that has such a day
            y, mo = base.year + (base.month - 1 + k) // 12, (base.month - 1 + k) % 12 + 1
            d = _calendar(n, mo, str(y), base)
            if d and d >= base:
                return d, t[:m.start()] + " " + t[m.end():], None
    m = re.search(r"(?:^|\bpe\s+)(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?(?=\s|$)", t)
    if m:
        d = _calendar(int(m.group(1)), int(m.group(2)), m.group(3), base)
        if d:
            return d, t[:m.start()] + " " + t[m.end():], None
    return None, t, None


def _calendar(day: int, month: int, year: str | None, base: date) -> date | None:
    y = int(year) if year else base.year
    try:
        d = date(y + 2000 if y < 100 else y, month, day)
        return d if year or d >= base else date(d.year + 1, month, day)
    except ValueError:
        return None


def parse_day(s: str | None, base: date | None = None) -> date:
    base = base or clock.today()
    if not s:
        return base
    d, rest, _ = _take_day(ascii_(s).strip(), base)
    if d is None or [w for w in rest.split() if w not in _FILLER]:
        raise ToolError(f"Nu înțeleg ziua „{s}”.")
    return d


def hhmm(s: str) -> time | None:
    """'7', '7:30', 'la 7.30' → a time; None when it isn't one."""
    m = re.match(r"^(?:la\s+|ora\s+)*(\d{1,2})(?:[:.h](\d{2}))?$", ascii_(s).strip())
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2) or 0)
    if hh > 23 or mm > 59:
        raise ToolError("Oră invalidă.")
    return time(hh, mm)


def _take_clock(t: str) -> tuple[int, int, bool, str] | None:
    """→ (hour, minute, was it written loosely ("6", not "06:00"), what is left)."""
    m = re.search(r"\b(?P<h>\d{1,2})(?:\s*[:.h]\s*(?P<m>\d{2})|\s*h)?(?P<tail>\s+(?:si\s+)?(?:jumatate|jumate|un\s+sfert|sfert)"
                  r"|\s+fara\s+(?:un\s+sfert|\d{1,2})|\s+si\s+\d{1,2})?\b", t)
    if not m:
        m = re.search(r"\bla\s+(?P<h>" + "|".join(k for k in _NUMBERS if k not in ("o", "un", "zero")) + r")(?P<m>)"
                      r"(?P<tail>\s+(?:si\s+)?(?:jumatate|jumate|un\s+sfert|sfert))?\b", t)
        if not m:
            return None
    h, mm = _number(m.group("h")), int(m.group("m") or 0)
    tail = m.group("tail") or ""
    shift = 0
    if "fara" in tail:
        n = re.search(r"\d+", tail)
        shift = -(int(n.group()) if n else 15)
    elif "sfert" in tail:
        mm = 15
    elif "jum" in tail:
        mm = 30
    elif tail:
        mm = int(re.search(r"\d+", tail).group())
    if h is None or h > 24 or mm > 59:
        raise ToolError("Oră invalidă.")
    total = (h * 60 + mm + shift) % (24 * 60)
    loose = not (m.group("h").startswith("0") and len(m.group("h")) == 2) and h != 0
    return total // 60, total % 60, loose, t[:m.start()] + " " + t[m.end():]


def parse_when(when: str | None, day: str | None = None, past: bool = False) -> tuple[date, datetime | None, datetime | None]:
    """→ (day, at, until). `at` is None when only the day is known ("mâine").

    `day` pins the date. `past=True` is for things already done: "la 6" said in the evening is the 6 that has passed."""
    now = clock.now()
    pinned = parse_day(day) if day else None
    if not (when or "").strip():
        return (pinned or now.date()), None, None
    raw = when.strip()
    if re.match(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}|$)", raw):
        try:
            dt = datetime.fromisoformat(raw)
            if len(raw) <= 10:
                return dt.date(), None, None
            if dt.tzinfo:
                dt = dt.astimezone(clock.tz())
            return dt.date(), dt.replace(tzinfo=None, microsecond=0), None
        except ValueError:
            pass
    t = " ".join(ascii_(raw).replace(",", " ").split())
    if re.fullmatch(r"(?:\+|peste )\s*\d+", t):
        t += " min"
    m = _DURATION.search(t)
    if m and not past and not [w for w in (t[:m.start()] + t[m.end():]).split() if w not in _FILLER]:
        got = _duration(m)
        if isinstance(got, int):
            return now.date() + timedelta(days=got), None, None
        if got is not None:
            dt = (now + got).replace(second=0, microsecond=0)
            return dt.date(), dt, None
    said, t, part = _take_day(t, now.date())
    for word, p in _PARTS:
        if re.search(rf"\b{word}\b", t):
            part, t = p, re.sub(rf"\b{word}\b", " ", t, count=1)
            break
    clock_ = _take_clock(t)
    if clock_:
        t = clock_[3]
    if [w for w in t.split() if w not in _FILLER] or (not clock_ and said is None and part is None):
        raise ToolError(f"Nu înțeleg ora „{when}”. Merge „18:30”, „mâine”, „vineri seara”, „peste 30 min”.")
    d = pinned or said or now.date()
    if not clock_:
        return _window(d, part, now, past) if part else (d, None, None)
    h, mm, loose, _ = clock_
    if part in ("amiaza", "seara") and h < 12:
        h += 12
    elif part == "pranz" and h < 6:
        h += 12
    elif part == "noapte" and 6 <= h < 12:
        h += 12
    elif part in ("noapte", "seara") and (h < 6 or h == 12):  # "la 2 noaptea": already the next date
        return _at(d + timedelta(days=1), h % 12, mm)
    elif part is None and loose and h <= 4 and d != now.date():
        h += 12  # "mâine la 3" is the afternoon
    dt = datetime.combine(d, time(h, mm))
    if part is None and not day and loose:
        later = dt + timedelta(hours=12)
        if past:
            if h < 8 and d == now.date() and later <= now:
                dt = later
        elif d == now.date() and dt < now - timedelta(minutes=1) and h < 12 and later > now:
            dt = later  # "la 6" said at 15:00 means 18:00
    if said is None and not day and not past and dt < now - timedelta(minutes=1):
        dt += timedelta(days=1)
    return dt.date(), dt, None


def _at(d: date, h: int, m: int) -> tuple[date, datetime, None]:
    return d, datetime.combine(d, time(h, m)), None


def _duration(m: re.Match) -> timedelta | int | None:
    """A timedelta for minutes and hours, a number of days for days and weeks."""
    if m.group("half"):
        return timedelta(minutes=30 if "jum" in m.group("half") else 15)
    n, unit = _number(m.group("n")), m.group("unit")
    if n is None:
        return None
    if unit.startswith("z"):
        return n
    if unit.startswith("s"):
        return 7 * n
    extra = m.group("extra") or ""
    minutes = n * (60 if unit[0] in "oh" else 1)
    if unit[0] in "oh":
        minutes += 30 if "jum" in extra else 15 if "sfert" in extra else 0
    return timedelta(minutes=minutes)


def _window(d: date, part: str, now: datetime, past: bool) -> tuple[date, datetime, datetime]:
    a, b = (datetime.combine(d, time.fromisoformat(x)) for x in WINDOWS[part])
    if not past and a < now < b:  # "diseară" said at 19:00 starts now, not an hour ago
        a = (now + timedelta(minutes=5)).replace(second=0, microsecond=0)
    return d, a, max(a, b)
