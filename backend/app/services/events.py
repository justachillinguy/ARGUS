"""Lightweight thread-safe real-time event broker for Server-Sent Events (SSE)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import threading
from typing import Any

from sqlalchemy.orm import Session

from app.models import InvestigationEvent


class InvestigationEventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[int, list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}
        self._history: dict[int, list[dict[str, Any]]] = {}

    def publish(self, investigation_id: int, event_type: str, payload: dict[str, Any], db: Session | None = None) -> None:
        event = {
            "type": event_type,
            "investigation_id": investigation_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        if db is not None:
            record = InvestigationEvent(investigation_id=investigation_id, event_type=event_type, payload_json=json.dumps(payload, ensure_ascii=False, default=str), created_at=datetime.now(timezone.utc))
            db.add(record)
            db.commit()
            event["id"] = record.id
            if record.id % 250 == 0:
                cutoff = (
                    db.query(InvestigationEvent.id)
                    .filter(InvestigationEvent.investigation_id == investigation_id)
                    .order_by(InvestigationEvent.id.desc())
                    .offset(9_999)
                    .limit(1)
                    .scalar()
                )
                if cutoff is not None:
                    db.query(InvestigationEvent).filter(
                        InvestigationEvent.investigation_id == investigation_id,
                        InvestigationEvent.id < cutoff,
                    ).delete(synchronize_session=False)
                    db.commit()
        with self._lock:
            hist = self._history.setdefault(investigation_id, [])
            hist.append(event)
            if len(hist) > 100:
                del hist[:-100]
            subs = list(self._subscribers.get(investigation_id, []))
        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(self._enqueue_live_event, queue, event)
            except RuntimeError:
                # The subscriber's event loop may close between snapshotting and dispatch.
                continue

    @staticmethod
    def _enqueue_live_event(queue: asyncio.Queue, event: dict[str, Any]) -> None:
        """Deliver a bounded live hint without allowing QueueFull to escape on the loop.

        Persisted event replay is authoritative for production SSE. If a slow subscriber
        fills its in-memory queue, discard the oldest hint and retain the newest; the
        stream will replay any missed persisted rows by cursor before waiting again.
        """
        try:
            queue.put_nowait(event)
            return
        except asyncio.QueueFull:
            pass
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            # Another producer may have filled the queue; keep publication non-blocking.
            return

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
            remaining = [(lp, q) for lp, q in subs if q is not queue]
            if remaining:
                self._subscribers[investigation_id] = remaining
            else:
                self._subscribers.pop(investigation_id, None)


event_bus = InvestigationEventBus()


def recent_persisted_events(db: Session, investigation_id: int, *, after_id: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    """Load a bounded, ascending page of durable events after a client cursor."""
    rows = (
        db.query(InvestigationEvent)
        .filter(InvestigationEvent.investigation_id == investigation_id, InvestigationEvent.id > max(0, int(after_id)))
        .order_by(InvestigationEvent.id.asc())
        .limit(max(1, min(int(limit), 500)))
        .all()
    )
    events = []
    for row in rows:
        try:
            payload = json.loads(row.payload_json or "{}")
        except json.JSONDecodeError:
            payload = {"warning": "Stored event payload was invalid JSON"}
        created_at = row.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        events.append({"id": row.id, "type": row.event_type, "investigation_id": row.investigation_id, "timestamp": created_at.isoformat(), "payload": payload})
    return events


def format_sse(event: dict[str, Any]) -> str:
    event_id = f"id: {event['id']}\n" if event.get("id") is not None else ""
    return f"{event_id}event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
