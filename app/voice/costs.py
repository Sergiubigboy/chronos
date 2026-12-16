"""Rough prices used to keep the daily voice/TTS budget. They are estimates: check the
providers' price pages and adjust here. Amounts are tracked in micro-dollars in the `usage` table."""
from __future__ import annotations

# realtime voice (Gemini Live native audio), USD per 1M tokens
REALTIME_IN_PER_M = 3.0
REALTIME_OUT_PER_M = 12.0
# when the API sends no usage numbers: USD per minute of open session
REALTIME_PER_MIN = 0.03
# TTS, USD per 1M characters
TTS_PER_M_CHARS = {"azure": 16.0, "openai": 15.0, "sim": 0.0}


def realtime_micro(in_tokens: int, out_tokens: int) -> int:
    return round(in_tokens * REALTIME_IN_PER_M + out_tokens * REALTIME_OUT_PER_M)


def minutes_micro(seconds: float) -> int:
    return round(seconds / 60 * REALTIME_PER_MIN * 1e6)


def tts_micro(provider: str, chars: int) -> int:
    return round(chars * TTS_PER_M_CHARS.get(provider, 16.0))
