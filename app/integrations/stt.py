"""Speech-to-text for Telegram voice notes (and the voice fallback pipeline)."""
from __future__ import annotations

import base64

import httpx

from app.core.config import get_settings


async def transcribe(audio: bytes, mime: str = "audio/ogg") -> str | None:
    s = get_settings()
    if s.openai_api_key:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post("https://api.openai.com/v1/audio/transcriptions",
                             headers={"Authorization": f"Bearer {s.openai_api_key}"},
                             data={"model": "gpt-4o-mini-transcribe", "language": "ro"},
                             files={"file": ("voice.ogg", audio, mime)})
            r.raise_for_status()
            return r.json().get("text")
    if s.gemini_api_key:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent",
                             params={"key": s.gemini_api_key},
                             json={"contents": [{"parts": [
                                 {"text": "Transcrie exact, în română, mesajul vocal. Doar textul."},
                                 {"inline_data": {"mime_type": mime, "data": base64.b64encode(audio).decode()}}]}]})
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    return None
