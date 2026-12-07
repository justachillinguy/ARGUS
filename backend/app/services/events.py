"""Lightweight thread-safe real-time event broker for Server-Sent Events (SSE)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import threading
from typing import Any


class InvestigationEventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[int, list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}
        self._history: dict[int, list[dict[str, Any]]] = {}

    def publish(self, investigation_id: int, event_type: str, payload: dict[str, Any]) -> None:
        event = {
            "type": event_type,
            "investigation_id": investigation_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        with self._lock:
            hist = self._history.setdefault(investigation_id, [])
            hist.append(event)
            if len(hist) > 100:
                del hist[:-100]
            subs = list(self._subscribers.get(investigation_id, []))
        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, event)
            except RuntimeError:
                pass

    def recent_events(self, investigation_id: int) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history.get(investigation_id, []))

    def subscribe(self, investigation_id: int, loop: asyncio.AbstractEventLoop) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self._subscribers.setdefault(investigation_id, []).append((loop, queue))
        return queue

    def unsubscribe(self, investigation_id: int, queue: asyncio.Queue) -> None:
        with self._lock:
            subs = self._subscribers.get(investigation_id, [])
            self._subscribers[investigation_id] = [(lp, q) for lp, q in subs if q is not queue]


event_bus = InvestigationEventBus()


def format_sse(event: dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
