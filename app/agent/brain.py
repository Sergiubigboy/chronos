"""The single brain. Every mouth (Telegram, web, voice) calls `brain.handle(...)`.

1. Deterministic fast path (quickparse) for common quick-adds – instant and offline.
2. Claude through the Agent SDK: one persistent ClaudeSDKClient (no process start per message),
   with every registered tool exposed as an in-process MCP server. Uses the Claude
   subscription via CLAUDE_CODE_OAUTH_TOKEN (or ANTHROPIC_API_KEY if set).
3. If Claude is unavailable: a short honest fallback.

The session is rotated daily; the previous day is summarised into the vault and the
summary is injected as context, which keeps the context small (Pro plan assumption).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.agent import quickparse
from app.core import clock
from app.core import tools as toolreg
from app.core.config import get_settings
from app.core.db import get_db
from app.core.notify import log_message, prompt

log = logging.getLogger("kairo.brain")


@dataclass
class Reply:
    text: str
    via: str = "claude"  # quick | claude | offline
    buttons: list[list[dict]] | None = None
    tool_results: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"text": self.text, "via": self.via, "buttons": self.buttons}


class Backend(Protocol):
    async def ask(self, text: str, images: list[tuple[bytes, str]] | None = None) -> str: ...
    async def close(self) -> None: ...


def usage_add(kind: str, amount: int = 1) -> None:
    get_db().run("INSERT INTO usage(day, kind, amount) VALUES (?, ?, ?) ON CONFLICT(day, kind) DO UPDATE SET "
                 "amount = amount + excluded.amount", (clock.today().isoformat(), kind, amount))


def usage_get(kind: str, day: str | None = None) -> int:
    return get_db().scalar("SELECT amount FROM usage WHERE day = ? AND kind = ?", (day or clock.today().isoformat(), kind)) or 0


# ── Claude backend ───────────────────────────────────────────────────

# Claude Code's own tools the brain may use besides Kairo's: the web. Code changes go through dev_request
# (worktree + tests + automatic rollback), never by editing the running checkout directly.
BUILTIN_TOOLS = ("WebSearch", "WebFetch")

class ClaudeBackend:
    def __init__(self) -> None:
        self.client = None
        self.session_day: str | None = None
        self.lock = asyncio.Lock()

    def _server(self):
        from claude_agent_sdk import create_sdk_mcp_server
        from claude_agent_sdk import tool as sdk_tool

        toolreg.load_all()
        sdk_tools = []
        for t in toolreg.REGISTRY.values():
            def make(name):
                async def handler(args: dict[str, Any]) -> dict[str, Any]:
                    res = await toolreg.call(name, args, toolreg.ToolContext(channel="agent"))
                    return {"content": [{"type": "text", "text": toolreg.to_json(res)}], "is_error": not res.get("ok", True)}
                return handler
            sdk_tools.append(sdk_tool(t.name, t.description, t.schema)(make(t.name)))
        return create_sdk_mcp_server("kairo", "1.0.0", sdk_tools)

    async def _connect(self) -> None:
        from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

        s = get_settings()
        env = {}
        if s.claude_code_oauth_token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = s.claude_code_oauth_token
        if s.anthropic_api_key:
            env["ANTHROPIC_API_KEY"] = s.anthropic_api_key
        workdir = s.data_dir / "brain"
        workdir.mkdir(parents=True, exist_ok=True)
        today = clock.today().isoformat()
        resume = get_db().kv_get("brain.session")
        opts = ClaudeAgentOptions(
            system_prompt=prompt("system", city=s.city, kcal=s.kcal_target, tone="{tone}", now="{now}", context="")
            .replace("Tonul acum: {tone}.", "Tonul și ora curentă vin în fiecare mesaj, în [context].")
            .replace("Acum: {now}. ", ""),
            mcp_servers={"kairo": self._server()},
            allowed_tools=[f"mcp__kairo__{n}" for n in toolreg.REGISTRY] + list(BUILTIN_TOOLS),
            tools=list(BUILTIN_TOOLS),
            permission_mode="bypassPermissions",
            model=s.brain_model or None,
            cwd=str(workdir),
            env=env,
            resume=resume["id"] if resume and resume.get("day") == today else None,
            setting_sources=[],
        )
        self.client = ClaudeSDKClient(opts)
        await self.client.connect()
        self.session_day = today

    async def ask(self, text: str, images: list[tuple[bytes, str]] | None = None) -> str:
        from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

        async with self.lock:
            if self.client is None or self.session_day != clock.today().isoformat():
                await self.close()
                await self._connect()
            if images:
                content = [{"type": "image", "source": {"type": "base64", "media_type": mime,
                                                         "data": base64.b64encode(data).decode()}} for data, mime in images]
                content.append({"type": "text", "text": text})

                async def stream():
                    yield {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None}
                await self.client.query(stream())
            else:
                await self.client.query(text)
            parts: list[str] = []
            async for msg in self.client.receive_response():
                if isinstance(msg, AssistantMessage):
                    for b in msg.content:
                        if isinstance(b, TextBlock) and b.text.strip():
                            parts.append(b.text.strip())
                elif isinstance(msg, ResultMessage):
                    sid = getattr(msg, "session_id", None)
                    if sid:
                        get_db().kv_set("brain.session", {"id": sid, "day": self.session_day})
            usage_add("llm_call")
            return parts[-1] if parts else ""

    async def close(self) -> None:
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            self.client = None


# ── the brain ────────────────────────────────────────────────────────

def context_line() -> str:
    from app.modules import meals
    from app.modules import plans as pl
    now = clock.now()
    pl.materialize()
    open_ = get_db().all("SELECT id, title, at, state FROM plans WHERE mine = 1 AND (state IN ('active','postponed') OR "
                         "(state = 'planned' AND day = ?)) ORDER BY at IS NULL, at LIMIT 8", (now.date().isoformat(),))
    oc = "; ".join(f"#{c['id']} {(c['at'] or '')[11:16] or 'oricând'} {c['title']} ({pl.label_state(c['state'])})"
                   for c in open_) or "nimic"
    k = meals.today_kcal()
    days = ["luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"]
    return (f"[context: {days[now.weekday()]} {now:%Y-%m-%d %H:%M}; ton: {pl.tone()}; jetoane amânare: {pl.tokens_left()}; "
            f"planuri azi: {oc}; mâncare azi ~{k['kcal_mid']}/{k['target']} kcal]")


class Brain:
    def __init__(self, backend: Backend | None = None) -> None:
        self._backend = backend

    @property
    def backend(self) -> Backend | None:
        s = get_settings()
        if self._backend is None and s.brain_enabled and (s.claude_code_oauth_token or s.anthropic_api_key
                                                           or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")):
            self._backend = ClaudeBackend()
        return self._backend

    async def handle(self, text: str, channel: str = "web", images: list[tuple[bytes, str]] | None = None,
                     log_user: bool = True) -> Reply:
        text = (text or "").strip()
        if log_user:
            log_message("user", channel, text or "[poză]", {"images": len(images)} if images else None)
        reply = await self._handle(text, channel, images)
        log_message("assistant", channel, reply.text, {"via": reply.via, "buttons": reply.buttons} if reply.buttons else {"via": reply.via})
        return reply

    async def _handle(self, text: str, channel: str, images) -> Reply:
        if text and not images:
            from app.core.buttons import maybe_awaited_time
            awaited = await maybe_awaited_time(text, channel)
            if awaited:
                return Reply(awaited, via="quick")
            parsed = quickparse.parse(text)
            if parsed:
                name, args = parsed
                res = await toolreg.call(name, args, toolreg.ToolContext(channel=channel))
                return Reply(res["message"], via="quick", tool_results=[res])
        backend = self.backend
        if backend is None:
            return await self._offline(text, channel, images)
        try:
            msg = f"{context_line()}\n[canal: {channel}]\n{text or 'Ți-am trimis o poză.'}"
            out = await backend.ask(msg, images)
            return Reply(out or "Gata.", via="claude")
        except Exception as e:  # noqa: BLE001
            log.exception("brain failed")
            r = await self._offline(text, channel, images)
            r.text = f"(Creierul nu răspunde acum: {type(e).__name__}.) " + r.text
            return r

    async def _offline(self, text: str, channel: str, images) -> Reply:
        if images:
            from app.modules import journal
            data, mime = images[0]
            res = journal.add_photo(data, mime.split("/")[-1].replace("jpeg", "jpg"), caption=text)
            return Reply(res["message"] + " (fără creier nu pot estima calorii; scrie-mi „am mâncat … ~600 kcal”).", via="offline")
        if text:  # still note what he did or promised, with the deterministic reader
            from app.agent import observe
            done = []
            for name, args in observe.read(text):
                res = await toolreg.call(name, args, toolreg.ToolContext(channel=channel))
                if res.get("ok", True):
                    done.append(res["message"].rstrip("."))
            if done:
                return Reply("; ".join(done) + ".", via="quick")
        return Reply("Creierul (Claude) nu e conectat acum, dar notez direct fraze simple: „am dat 45 pe filament”, "
                     "„am vândut X cu 120”, „jurnal: …”, „cântăresc 73 kg”, „anulează”.", via="offline")

    async def complete(self, instruction: str, proactive: bool = True) -> str | None:
        """One-shot text for rituals (evening planning, briefing, summaries). Returns None when offline
        or when the daily proactive budget is used – callers then fall back to templates."""
        backend = self.backend
        if backend is None:
            return None
        if proactive and usage_get("llm_proactive") >= __import__("app.core.prefs", fromlist=["get"]).get("proactive_max_per_day"):
            return None
        try:
            out = await backend.ask(f"{context_line()}\n[sistem, nu e mesaj de la {get_settings().owner_name}]\n{instruction}")
            if proactive:
                usage_add("llm_proactive")
            return out.strip() or None
        except Exception:  # noqa: BLE001
            log.exception("brain.complete failed")
            return None

    async def close(self) -> None:
        if self._backend:
            await self._backend.close()


brain = Brain()


def parse_json_reply(text: str) -> dict | None:
    if not text:
        return None
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < 0:
        return None
    try:
        return json.loads(text[a:b + 1])
    except ValueError:
        return None
