"""Text-to-speech. Returns raw 16-bit mono PCM at 24 kHz (or None for the simulator)."""
from __future__ import annotations

import html

import httpx

from app.core.config import get_settings

RATE = 24000


async def synthesize(text: str) -> bytes | None:
    s = get_settings()
    p = s.tts_provider
    if p == "azure" and s.tts_api_key:
        ssml = ("<speak version='1.0' xml:lang='ro-RO'><voice name='ro-RO-EmilNeural'>"
                f"{html.escape(text)}</voice></speak>")
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"https://{s.tts_region}.tts.speech.microsoft.com/cognitiveservices/v1", content=ssml.encode(),
                             headers={"Ocp-Apim-Subscription-Key": s.tts_api_key, "Content-Type": "application/ssml+xml",
                                      "X-Microsoft-OutputFormat": "raw-24khz-16bit-mono-pcm", "User-Agent": "kairo"})
            r.raise_for_status()
            return r.content
    if p == "openai" and (s.tts_api_key or s.openai_api_key):
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post("https://api.openai.com/v1/audio/speech",
                             headers={"Authorization": f"Bearer {s.tts_api_key or s.openai_api_key}"},
                             json={"model": "gpt-4o-mini-tts", "voice": "onyx", "input": text, "response_format": "pcm"})
            r.raise_for_status()
            return r.content
    return None


def provider() -> str:
    s = get_settings()
    if s.tts_provider == "azure" and s.tts_api_key:
        return "azure"
    if s.tts_provider == "openai" and (s.tts_api_key or s.openai_api_key):
        return "openai"
    return "sim"
