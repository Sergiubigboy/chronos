"""Lists: shopping, ideas, anything he wants to find again. An item is said once and ticked off."""
from __future__ import annotations

import re

from app.core import clock
from app.core.db import get_db
from app.core.tools import ToolError, tool
from app.core.when import ascii_

DEFAULT = "cumpărături"
_WORDS = re.compile(r"^(?:lista\s+(?:de|cu)\s+|lista\s+)", re.I)


def list_name(name: str | None) -> str:
    """The list he means: "lista de cumparaturi", "cumpărături" and "Cumpărături" are one."""
    name = _WORDS.sub("", " ".join((name or "").split())).strip(" .").lower()
    if not name or name in ("mea", "lista"):
        return DEFAULT
    for r in get_db().all("SELECT DISTINCT list FROM list_items"):
        if ascii_(r["list"]) == ascii_(name):
            return r["list"]
    return DEFAULT if ascii_(name) in ("cumparaturi", "shopping", "magazin") else name[:40]


def split_items(text: str) -> list[str]:
    """"lapte, ouă și 2 pâini" → three things. "și" splits only a list that already looks like one or two short nouns."""
    parts = [p for p in re.split(r"\s*[,;\n]\s*", text) if p.strip()]
    out: list[str] = []
    for p in parts:
        bits = re.split(r"\s+(?:și|si)\s+", p)
        out += bits if all(len(b.split()) <= 3 for b in bits) else [p]
    return [re.sub(r"^(?:și|si)\s+", "", b).strip(" .") for b in out if b.strip(" .")]


@tool("list_add", "Pune lucruri pe o listă: cumpărături (implicit), idei, cadouri, filme, orice nume. „Pune lapte și ouă pe listă”. "
      "Pentru ceva ce are de făcut la o zi folosește plans_add.",
      {"items": {"type": "string", "description": "unul sau mai multe, separate prin virgulă"}, "list": {"type": "string"}},
      required=["items"], fast=True)
def add(items: str, list: str | None = None) -> dict:
    db, name = get_db(), list_name(list)
    wanted = [items.strip()] if name.startswith("ide") else split_items(items)
    if not wanted:
        raise ToolError("Ce pun pe listă?")
    have = {ascii_(r["text"]) for r in db.all("SELECT text FROM list_items WHERE list = ? AND done_at IS NULL", (name,))}
    new = [w[:300] for w in wanted if ascii_(w) not in have]
    ids = [db.insert("list_items", {"list": name, "text": w, "created_at": clock.iso(clock.now())}) for w in new]
    if not new:
        return {"message": f"Erau deja pe lista de {name}.", "ids": []}
    return {"message": f"Pe lista de {name}: {', '.join(new)}.", "ids": ids, "list": name}


@tool("list_show", "Ce e pe o listă (implicit cumpărături). Fără nume și cu all=true: toate listele.",
      {"list": {"type": "string"}, "all": {"type": "boolean"}}, fast=True)
def show(list: str | None = None, all: bool = False) -> dict:
    lists = overview()
    if all:
        return {"lists": lists, "message": "\n".join(f"{x['name'].capitalize()}: {', '.join(i['text'] for i in x['items'] if not i['done'])}"
                                                      for x in lists if x["left"]) or "Toate listele sunt goale."}
    name = list_name(list)
    mine = next((x for x in lists if x["name"] == name), {"name": name, "items": [], "left": 0})
    left = [i["text"] for i in mine["items"] if not i["done"]]
    return {**mine, "message": f"Pe lista de {name}: {', '.join(left)}." if left else f"Lista de {name} e goală."}


def overview() -> list[dict]:
    """Every list with what is open, plus what was ticked today (so a wrong tap can be taken back)."""
    out: dict[str, dict] = {}
    for r in get_db().all("SELECT * FROM list_items WHERE done_at IS NULL OR done_at >= ? ORDER BY done_at IS NOT NULL, id",
                          (clock.today().isoformat(),)):
        x = out.setdefault(r["list"], {"name": r["list"], "items": [], "left": 0})
        x["items"].append({"id": r["id"], "text": r["text"], "done": bool(r["done_at"])})
        x["left"] += not r["done_at"]
    return sorted(out.values(), key=lambda x: (x["name"] != DEFAULT, x["name"]))


def _match(text: str, name: str | None) -> list[dict]:
    rows = get_db().all("SELECT * FROM list_items WHERE done_at IS NULL" + (" AND list = ?" if name else ""), (name,) if name else ())
    want = ascii_(text)
    return [r for r in rows if ascii_(r["text"]) == want] or [r for r in rows if want in ascii_(r["text"])]


@tool("list_check", "Bifează lucruri de pe listă („am luat laptele”) după id sau text. done=false le pune înapoi; "
      "text='tot' golește lista.", {"id": {"type": "integer"}, "text": {"type": "string"}, "list": {"type": "string"},
                                    "done": {"type": "boolean"}}, fast=True)
def check(id: int | None = None, text: str = "", list: str | None = None, done: bool = True) -> dict:
    db = get_db()
    stamp = clock.iso(clock.now()) if done else None
    if id is not None:
        rows = db.all("SELECT * FROM list_items WHERE id = ?", (id,))
    elif ascii_(text) in ("tot", "toate"):
        rows = db.all("SELECT * FROM list_items WHERE done_at IS NULL AND list = ?", (list_name(list),))
    else:
        rows = []
        for w in split_items(text):
            found = _match(w, list_name(list) if list else None)
            if len(found) > 1:
                raise ToolError("Care? " + "; ".join(f"#{r['id']} {r['text']}" for r in found[:6]))
            rows += found
    if not rows:
        raise ToolError("Nu găsesc asta pe listă.")
    for r in rows:
        db.update("list_items", r["id"], {"done_at": stamp})
    names = ", ".join(r["text"] for r in rows[:6]) + (" și restul" if len(rows) > 6 else "")
    return {"message": f"Bifat: {names}." if done else f"Înapoi pe listă: {names}."}
