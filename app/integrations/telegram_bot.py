"""Telegram bot – a separate process, one allowed user. Talks to the core over HTTP + WebSocket,
so it shares the single brain, memory and plans.  Run: python -m app.integrations.telegram_bot
"""
from __future__ import annotations

import asyncio
import logging

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, ErrorEvent, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.chat_action import ChatActionSender

from app.core.config import get_settings
from app.core.tasks import spawn
from app.integrations.stt import transcribe
from app.integrations.telegram_text import split, to_html
from app.voice.core_client import listen_events

log = logging.getLogger("kairo.telegram")


def keyboard(buttons: list[list[dict]] | None) -> InlineKeyboardMarkup | None:
    if not buttons:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=b["text"], callback_data=b["data"][:64]) for b in row]
                                                 for row in buttons])


class Core:
    def __init__(self) -> None:
        s = get_settings()
        self.c = httpx.AsyncClient(base_url=s.core_url, headers={"x-core-token": s.core_token}, timeout=180)

    async def chat(self, text: str) -> dict:
        r = await self.c.post("/api/chat", json={"text": text, "channel": "telegram"})
        r.raise_for_status()
        return r.json()

    async def photo(self, data: bytes, caption: str) -> dict:
        r = await self.c.post("/api/chat/photo", files={"file": ("photo.jpg", data, "image/jpeg")},
                              data={"text": caption, "channel": "telegram"})
        r.raise_for_status()
        return r.json()

    async def button(self, data: str) -> dict:
        r = await self.c.post("/api/chat/button", json={"data": data, "channel": "telegram"})
        r.raise_for_status()
        return r.json()

    async def tool(self, name: str, args: dict | None = None) -> dict:
        r = await self.c.post(f"/api/tools/{name}", json=args or {})
        r.raise_for_status()
        return r.json()


def build(bot: Bot, core: Core) -> Dispatcher:
    s = get_settings()
    dp = Dispatcher()
    owner = F.from_user.id == s.telegram_owner_id

    async def reply(m: Message, res: dict) -> None:
        await deliver(bot, m.chat.id, res.get("text") or "…", res.get("buttons"))

    def typing(m: Message) -> ChatActionSender:
        return ChatActionSender.typing(bot=bot, chat_id=m.chat.id)  # keeps showing until the answer is ready

    @dp.message(Command("start"), owner)
    async def start(m: Message):
        await m.answer(f"Sunt {s.assistant_name}. Scrie-mi orice: cheltuieli, jurnal, ce faci mâine. /azi /bani /pauza")

    @dp.message(Command("azi"), owner)
    async def azi(m: Message):
        r = await core.tool("plans_list", {"scope": "today"})
        await m.answer(r["message"])

    @dp.message(Command("bani"), owner)
    async def bani(m: Message):
        r = await core.tool("finance_summary", {"period": "month"})
        await m.answer(r["message"])

    @dp.message(Command("pauza"), owner)
    async def pauza(m: Message):
        r = await core.tool("system_pause", {"hours": 2})
        await m.answer(r["message"])

    @dp.message(owner, F.voice | F.audio)
    async def voice(m: Message):
        f = await bot.download(m.voice or m.audio)
        text = await transcribe(f.read(), "audio/ogg")
        if not text:
            await m.answer("Nu pot transcrie vocalele (lipsește cheia OPENAI_API_KEY sau GEMINI_API_KEY). Scrie-mi te rog.")
            return
        await m.answer(f"🎙 {text}")
        async with typing(m):
            res = await core.chat(text)
        await reply(m, res)

    @dp.message(owner, F.photo)
    async def photo(m: Message):
        f = await bot.download(m.photo[-1])
        async with typing(m):
            res = await core.photo(f.read(), m.caption or "")
        await reply(m, res)

    @dp.message(owner, F.text)
    async def text(m: Message):
        async with typing(m):
            res = await core.chat(m.text)
        await reply(m, res)

    @dp.callback_query(owner)
    async def cb(q: CallbackQuery):
        await q.answer()  # first, so the button stops spinning while Kairo works
        res = await core.button(q.data or "")
        if q.message:
            try:
                await q.message.edit_reply_markup(reply_markup=None)
            except TelegramBadRequest:
                pass  # pressed twice, or the message is too old to edit
            await deliver(bot, q.message.chat.id, res["text"])

    @dp.errors()
    async def failed(event: ErrorEvent) -> bool:
        log.error("telegram handler failed", exc_info=event.exception)
        m = event.update.message or (event.update.callback_query and event.update.callback_query.message)
        if m and m.chat.id == s.telegram_owner_id:
            down = isinstance(event.exception, httpx.TransportError)
            await bot.send_message(m.chat.id, "Kairo nu răspunde acum. Încearcă peste un minut." if down
                                   else f"N-a mers: {type(event.exception).__name__}. Mai încearcă o dată.")
        return True

    @dp.message()
    async def stranger(m: Message):
        log.warning("ignored message from %s", m.from_user.id if m.from_user else "?")

    return dp


async def deliver(bot: Bot, chat_id: int, text: str, buttons: list[list[dict]] | None = None, silent: bool = False) -> None:
    """One reply, in as many messages as it takes; the buttons sit under the last one."""
    parts = split(text) or ["…"]
    for i, part in enumerate(parts):
        kw = {"reply_markup": keyboard(buttons) if i == len(parts) - 1 else None, "disable_notification": silent}
        try:
            await bot.send_message(chat_id, to_html(part), parse_mode="HTML", **kw)
        except TelegramBadRequest:  # formatting Telegram doesn't accept: the words matter more
            await bot.send_message(chat_id, part, **kw)


def forwarder(bot: Bot):
    """Proactive messages from the core (plans, rituals) → Telegram. Returns the id once it is delivered."""
    s = get_settings()

    async def on_event(evt: dict) -> int | None:
        d = evt.get("data") or {}
        if evt["type"] == "notify":
            await deliver(bot, s.telegram_owner_id, d["text"], d.get("buttons"), d.get("silent", False))
            return d.get("id")
        if evt["type"] == "referee" and s.referee_chat_id:
            await bot.send_message(s.referee_chat_id, f"Raportul lui {s.owner_name}:\n{d['text']}")
        return None
    return on_event


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    if not s.telegram_bot_token or not s.telegram_owner_id:
        raise SystemExit("Setează TELEGRAM_BOT_TOKEN și TELEGRAM_OWNER_ID în .env")
    bot = Bot(s.telegram_bot_token)
    core = Core()
    dp = build(bot, core)
    spawn(listen_events(forwarder(bot), "telegram"))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
