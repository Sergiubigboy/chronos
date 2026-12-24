"""Kairo reads what Sergiu writes in the journal and fills things in by itself:
what he did (→ moments, closes plans, teaches habits) and what he promised for the next days (→ plans).

With Claude connected, the brain reads the entry and calls the tools. Without it, a small
deterministic reader catches the common Romanian phrasings, so nothing depends on the network."""
from __future__ import annotations

import asyncio
import logging
import re

from app.core.tasks import spawn
from app.core.tools import ToolContext, ToolError

log = logging.getLogger("kairo.observe")

DAY_WORDS = r"(azi|astăzi|astazi|diseară|diseara|mâine|maine|poimâine|poimaine|luni|marți|marti|miercuri|joi|vineri|sâmbătă|sambata|duminică|duminica)"
WHEN_TAIL = r"(?:\s+(?:la|pe la)\s+(\d{1,2}(?::\d{2})?)|\s+(dimineață|dimineata|seara|seară|la prânz|la pranz|după-amiază))?"
PROMISE = re.compile(
    r"\b" + DAY_WORDS + r"(?:\s+(dimineață|dimineata|seara|seară|la prânz|după-amiază))?\s*,?\s*(?:vreau|trebuie|o)\s+să\s+(.+)", re.I)
PROMISE_2 = re.compile(r"\b(?:vreau|trebuie|o)\s+să\s+(.+?)\s+" + DAY_WORDS + WHEN_TAIL + r"\s*$", re.I)
DID = re.compile(r"^(?:(?:azi|ieri|aseară|aseara|dimineață|dimineata)\s*,?\s*)?(?:am|m-am)\s+"
                 r"(fost la|mers la|dus la|ținut|tinut|terminat|printat|alergat|lucrat la|antrenat|făcut|facut|învățat|invatat|citit)\s+(.+)", re.I)


AT = re.compile(r"\s+(?:la|pe la)\s+(?:ora\s+)?(\d{1,2}(?::\d{2})?)\b", re.I)


# things that happen by themselves or are not up to him
NOT_MINE = re.compile(r"^(?:nu\b|plou|ning|bat[ăa]? v[âa]nt|fie\b|fiu\b|vin[ăa]\b|par[ăa]\b)", re.I)
NEGATED = re.compile(r"\b(?:nu|n-o|n-am)\s+(?:mai\s+)?(?:vreau|trebuie|o)\s+s[ăa]\b|\bn-o s[ăa]\b|\?\s*$", re.I)


def _clean(s: str) -> str:
    s = s.split(",")[0].strip()
    s = re.sub(r"^(\S+)\s+(?:și|si)\s+", r"\1 ", s)  # "termin și site-ul" = also finish the site
    s = re.split(r"\s+(?:și|si|dar|pentru că|ca să|apoi)\s+", s, maxsplit=1)[0]
    return s.strip(" .,!;:")[:60]


def _hour(what: str) -> tuple[str, str | None]:
    """'merg la sală la 18' → ('merg la sală', '18')"""
    m = AT.search(what)
    if not m or not re.fullmatch(r"\d{1,2}(?::\d{2})?", m.group(1)) or int(m.group(1).split(":")[0]) > 23:
        return what, None
    return (what[:m.start()] + what[m.end():]).strip(), m.group(1)


def read(text: str) -> list[tuple[str, dict]]:
    """→ [(tool_name, args)] from plain sentences. Conservative: a miss costs less than a wrong plan."""
    out: list[tuple[str, dict]] = []
    for sent in re.split(r"(?<=[.!?\n])\s+|\n", text or ""):
        s = sent.strip().rstrip(".!;")
        if len(s) < 6 or NEGATED.search(s):
            continue
        m = PROMISE.search(s)
        if m:
            day, part, what = m.group(1), m.group(2), _clean(m.group(3))
            what, hour = _hour(what)
            if what and not NOT_MINE.match(what):
                when = day + (f" {hour}" if hour else f" {part}" if part else "")
                out.append(("plans_add", {"title": what[:1].upper() + what[1:], "when": when}))
            continue
        m = PROMISE_2.search(s)
        if m:
            what, day, hour, part = _clean(m.group(1)), m.group(2), m.group(3), m.group(4)
            if not what or NOT_MINE.match(what):
                continue
            when = day + (f" {hour}" if hour else f" {part}" if part else "")
            out.append(("plans_add", {"title": what[:1].upper() + what[1:], "when": when}))
            continue
        m = DID.search(s)
        if m:
            verb, what = m.group(1).lower(), _clean(m.group(2))
            if what:
                title = what if verb in ("fost la", "mers la", "dus la", "lucrat la") else f"{verb} {what}"
                when = "ieri" if s.lower().startswith("ieri") else None
                out.append(("life_log", {"what": title[:1].upper() + title[1:], **({"when": when} if when else {})}))
    return out


async def journal_entry(text: str, day: str) -> str:
    """Called after a journal entry is saved from the web. Returns the line shown to Sergiu."""
    from app.agent.brain import brain
    from app.core import tools as toolreg
    from app.core.notify import log_message
    note = ""
    if brain.backend is not None:
        note = (await brain.complete(f"[jurnal {day}]\n{text}", proactive=False)) or ""
        if note.strip().lower().rstrip(".") in ("nimic", "ok", ""):
            note = ""
    else:
        done = []
        from app.core import clock
        past = day < clock.logical_day().isoformat()
        for name, args in read(text):
            if past:  # an entry for an earlier day: what he did happened then; promises are stale
                if name != "life_log":
                    continue
                args = {**args, "when": day}
            try:
                r = await toolreg.call(name, args, ToolContext(channel="jurnal"))
            except ToolError:
                continue
            if r.get("ok", True):
                msg = r["message"].rstrip(".")
                done.append(msg[len("Notat: "):] if msg.startswith("Notat: ") else msg)
        note = ("Din jurnal am notat: " + "; ".join(done) + ".") if done else ""
    if note and not (brain.backend is None and day < _today()):
        log_message("assistant", "jurnal", note, {"kind": "observe"})
    return note


def _today() -> str:
    from app.core import clock
    return clock.logical_day().isoformat()


def schedule(text: str, day: str) -> None:
    """Fire and forget from a sync tool handler."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return

    async def run() -> None:
        try:
            await journal_entry(text, day)
        except Exception:  # noqa: BLE001
            log.exception("observe failed")
    spawn(run())
