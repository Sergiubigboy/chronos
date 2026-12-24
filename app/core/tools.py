"""The single tool registry.

Every action the UI can do is a tool, and every tool is reachable from the agent (MCP),
the web (POST /api/tools/{name}) and – if `fast=True` – from the realtime voice facade.

A handler takes keyword arguments matching its JSON schema plus an optional `ctx`
and returns a dict that always has a short Romanian `message`.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import json
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolContext:
    channel: str = "web"  # web | telegram | voice | agent | scheduler
    dev: bool = False


@dataclass
class Tool:
    name: str
    description: str
    params: dict[str, Any]
    handler: Callable[..., Any]
    required: list[str] = field(default_factory=list)
    fast: bool = False  # safe + quick → offered to the realtime voice model
    module: str = ""

    @property
    def schema(self) -> dict:
        return {"type": "object", "properties": self.params, "required": self.required}


class ToolError(Exception):
    """Raised by handlers for user-facing errors (message is Romanian)."""


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, params: dict | None = None, required: list[str] | None = None,
         fast: bool = False):
    def deco(fn):
        module = fn.__module__.rsplit(".", 1)[-1]
        REGISTRY[name] = Tool(name, description, params or {}, fn, required or [], fast, module)
        return fn
    return deco


def _coerce(t: Tool, args: dict) -> dict:
    out = {}
    for k, v in (args or {}).items():
        if k not in t.params:
            continue
        typ = t.params[k].get("type")
        if v is None:
            out[k] = None
        elif typ == "number" and isinstance(v, str):
            out[k] = float(v.replace(",", "."))
        elif typ == "integer" and isinstance(v, str):
            out[k] = int(v)
        elif typ == "boolean" and isinstance(v, str):
            out[k] = v.lower() in ("1", "true", "da", "yes")
        else:
            out[k] = v
    missing = [r for r in t.required if out.get(r) in (None, "")]
    if missing:
        raise ToolError(f"Lipsește: {', '.join(missing)}")
    return out


async def call(name: str, args: dict | None = None, ctx: ToolContext | None = None) -> dict:
    t = REGISTRY.get(name)
    if not t and not _loaded:
        load_all()
        t = REGISTRY.get(name)
    if not t:
        return {"ok": False, "message": f"Nu știu unealta „{name}”."}
    ctx = ctx or ToolContext()
    try:
        kwargs = _coerce(t, args or {})
        if "ctx" in inspect.signature(t.handler).parameters:
            kwargs["ctx"] = ctx
        res = t.handler(**kwargs)
        if asyncio.iscoroutine(res):
            res = await res
        if not isinstance(res, dict):
            res = {"result": res}
        res.setdefault("ok", True)
        res.setdefault("message", "Gata.")
        from app.core.events import bus
        bus.publish("tool", {"name": name, "module": t.module})
        if t.module == "home":
            from app.modules import autopilot
            autopilot.saw(name, kwargs, ctx.channel)
        return res
    except ToolError as e:
        return {"ok": False, "message": str(e)}
    except (ValueError, TypeError, KeyError) as e:
        return {"ok": False, "message": f"Date greșite: {e}"}
    except Exception as e:  # a device offline must never take down a conversation
        logging.getLogger("kairo.tools").exception("tool %s failed", name)
        return {"ok": False, "message": f"N-a mers ({name}): {str(e)[:200]}"}


def call_sync(name: str, args: dict | None = None, ctx: ToolContext | None = None) -> dict:
    return asyncio.run(call(name, args, ctx))


def catalog(fast_only: bool = False) -> list[dict]:
    load_all()
    return [
        {"name": t.name, "description": t.description, "schema": t.schema, "module": t.module, "fast": t.fast}
        for t in REGISTRY.values() if (t.fast or not fast_only)
    ]


def to_json(res: dict) -> str:
    return json.dumps(res, ensure_ascii=False, default=str)


_loaded = False


def load_all() -> None:
    """Import every module so its tools register."""
    global _loaded
    if _loaded:
        return
    import importlib
    for m in ("finance", "journal", "plans", "meals", "health", "home",
              "transit", "memory", "system", "dev", "update", "projects", "desk", "printer",
              "lists", "dates", "bills", "studio", "rules", "autopilot", "phone", "agenda", "noticed", "recall"):
        importlib.import_module(f"app.modules.{m}")
    _loaded = True
