"""In-process event bus. WebSocket clients (web, telegram, voice, desk) subscribe to it."""
from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self.clients: Counter[str] = Counter()   # who is connected right now, by name

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def online(self, client: str) -> bool:
        return self.clients[client] > 0

    def publish(self, type_: str, data: Any = None) -> None:
        evt = {"type": type_, "data": data}
        for q in list(self._subs):
            if q.full():        # a slow reader loses the oldest event, never the newest
                q.get_nowait()
            q.put_nowait(evt)


bus = EventBus()
