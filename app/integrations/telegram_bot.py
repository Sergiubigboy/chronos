"""Telegram bot – a separate process, one allowed user. Talks to the core over HTTP + WebSocket,
so it shares the single brain, memory and commitments.  Run: python -m app.integrations.telegram_bot
"""
from __future__ import annotations

import asyncio
import json
import logging

import httpx
import websockets
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.core.config import get_settings
from app.integrations.stt import transcribe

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
        await m.answer(res.get("text") or "…", reply_markup=keyboard(res.get("buttons")))

    @dp.message(Command("start"), owner)
    async def start(m: Message):
        await m.answer(f"Sunt {s.assistant_name}. Scrie-mi orice: cheltuieli, jurnal, ce faci mâine. /azi /bani /pauza")

    @dp.message(Command("azi"), owner)
    async def azi(m: Message):
        r = await core.tool("commitments_list", {"scope": "today"})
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
        await reply(m, await core.chat(text))

    @dp.message(owner, F.photo)
    async def photo(m: Message):
        f = await bot.download(m.photo[-1])
        await bot.send_chat_action(m.chat.id, "typing")
        await reply(m, await core.photo(f.read(), m.caption or ""))

    @dp.message(owner, F.text)
    async def text(m: Message):
        await bot.send_chat_action(m.chat.id, "typing")
        try:
            await reply(m, await core.chat(m.text))
        except httpx.HTTPError as e:
            await m.answer(f"Nucleul nu răspunde ({type(e).__name__}).")

    @dp.callback_query(owner)
    async def cb(q: CallbackQuery):
        res = await core.button(q.data or "")
        await q.answer()
        if q.message:
            await q.message.edit_reply_markup(reply_markup=None)
            await q.message.answer(res["text"])

    @dp.message()
    async def stranger(m: Message):
        log.warning("ignored message from %s", m.from_user.id if m.from_user else "?")

    return dp


async def forward_events(bot: Bot) -> None:
    """Proactive messages from the core (commitments, rituals) → Telegram."""
    s = get_settings()
    url = s.core_url.replace("http", "ws", 1) + "/api/ws"
    while True:
        try:
            async with websockets.connect(url, additional_headers={"x-core-token": s.core_token}) as ws:
                async for raw in ws:
                    evt = json.loads(raw)
                    if evt["type"] == "notify":
                        d = evt["data"]
                        await bot.send_message(s.telegram_owner_id, d["text"], reply_markup=keyboard(d.get("buttons")))
                    elif evt["type"] == "referee" and s.referee_chat_id:
                        await bot.send_message(s.referee_chat_id, f"Raportul lui {s.owner_name}:\n{evt['data']['text']}")
        except Exception as e:  # noqa: BLE001
            log.warning("event stream lost (%s), retrying", e)
            await asyncio.sleep(5)


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    if not s.telegram_bot_token or not s.telegram_owner_id:
        raise SystemExit("Setează TELEGRAM_BOT_TOKEN și TELEGRAM_OWNER_ID în .env")
    bot = Bot(s.telegram_bot_token)
    core = Core()
    dp = build(bot, core)
    asyncio.create_task(forward_events(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
