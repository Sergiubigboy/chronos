"""Is "am fost la sală" the plan "Sală – picioare"? Words become short stems; verbs like "cumpăr" say little alone."""
from __future__ import annotations

import re

from app.core.when import ascii_

STOP = set("""a ai al ale am ar as asa au azi ca care catre ce cel cea cu cum da dar de dau deci din dintre dupa e
ei el ea era este eu fac facem faci facut fi fiecare fost iar ieri il im imi in inca intr intre ioc iti la le lui m
ma mai maine mi mea meu mers merg mers-am mult n ne nici niste nu o ora ore pe pentru peste poimaine pana pot prin
putin s sa sau se si sunt ta tau te tot trebuie u un una unde va vom vor vreau vrea zi zilei ziua iar acum apoi
cand cat cate ceva dus duc ma-am m-am am-o l-am ii doar bine azi-dimineata seara dimineata pranz noaptea astazi""".split())
ALIASES = {"sali": "sala", "gym": "sala", "antr": "sala", "fitn": "sala", "alerg": "aler", "spin": "cycl", "mance": "mana",
           "manc": "mana", "sun": "suna", "iau": "cump", "luat": "cump", "pus": "pun", "gate": "gati", "duce": "duc",
           "tin": "tinu"}
# what you do, not what it is about
VERBS = {"cump", "term", "lucr", "prin", "suna", "plat", "scri", "trim", "spal", "pun", "gati", "tinu", "rezo",
         "repa", "apuc", "ince", "cont", "posta", "post", "veri", "vorb", "duc", "cura", "adun", "faci", "real"}
FINISH = {"term", "rezo", "gata"}


def stems(text: str) -> list[str]:
    out: list[str] = []
    for w in re.findall(r"[a-z0-9]+", ascii_(text)):
        if w in STOP or len(w) < 3 or w.isdigit():
            continue
        s = ALIASES.get(w[:5]) or ALIASES.get(w[:4]) or w[:4]
        if s not in out:
            out.append(s)
    return out


def make_key(text: str) -> str:
    return " ".join(stems(text))


def topic(key: str) -> str | None:
    """The word a thing is about: "cump lapt" → "lapt"."""
    words = key.split()
    return next((w for w in words if w not in VERBS), words[0] if words else None)


def score(said: str, key: str) -> float:
    """0 = different things, 1 = the same. Both sides are keys from make_key."""
    a, b = set(said.split()), set(key.split())
    if not a or not b:
        return 0.0
    na, nb = a - VERBS, b - VERBS
    if not na or not nb:
        return 0.6 if a == b or (a <= b and not nb) or (b <= a and not na) else 0.0
    shared = na & nb
    if not shared:
        return 0.0
    va, vb = a & VERBS, b & VERBS
    if va and vb and not va & vb and not va & FINISH:
        return 0.0  # printing something does not finish designing it
    return len(shared) / min(len(na), len(nb)) * 0.7 + len(shared) / len(na | nb) * 0.3


def same_thing(a: str, b: str) -> bool:
    return score(a, b) >= 0.5


def best(said: str, rows: list[dict], key: str = "key") -> dict | None:
    """The row that fits best, or None. Ties keep the order of the rows."""
    top, found = 0.5, None
    for r in rows:
        s = score(said, r[key])
        if s > top or (found is None and s >= top):
            top, found = s, r
    return found
