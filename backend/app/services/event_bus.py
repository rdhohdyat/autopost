"""Thread-safe in-memory Pub/Sub event bus for Server-Sent Events (SSE)."""
from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class BusEvent:
    event: str
    data: Dict[str, Any]
    timestamp: str

    def to_sse(self) -> str:
        payload = {
            "type": self.event,
            "timestamp": self.timestamp,
            **self.data,
        }
        return f"event: {self.event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


class EventBus:
    """Bridges synchronous worker threads and async FastAPI SSE subscribers."""

    def __init__(self, max_queue_size: int = 100) -> None:
        self._lock = threading.RLock()
        self._subscribers: List[Tuple[asyncio.AbstractEventLoop, asyncio.Queue[Optional[BusEvent]]]] = []
        self._max_queue_size = max_queue_size
        self._shutting_down = False

    @property
    def is_shutting_down(self) -> bool:
        with self._lock:
            return self._shutting_down

    def reset(self) -> None:
        """Reset shutdown flag on application startup."""
        with self._lock:
            self._shutting_down = False

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def subscribe(self) -> asyncio.Queue[Optional[BusEvent]]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Optional[BusEvent]] = asyncio.Queue(maxsize=self._max_queue_size)
        with self._lock:
            if self._shutting_down:
                queue.put_nowait(None)
                return queue
            self._subscribers.append((loop, queue))
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Optional[BusEvent]]) -> None:
        with self._lock:
            self._subscribers = [pair for pair in self._subscribers if pair[1] is not queue]

    def publish(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> int:
        """Publish an event from any thread (sync worker or async handler)."""
        evt = BusEvent(
            event=event_type,
            data=dict(data or {}),
            timestamp=datetime.now().isoformat(timespec="seconds"),
        )
        with self._lock:
            if self._shutting_down:
                return 0
            targets = list(self._subscribers)

        delivered = 0
        for loop, queue in targets:
            if loop.is_closed():
                continue

            def _enqueue(q=queue, item=evt) -> None:
                try:
                    if q.full():
                        try:
                            q.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    q.put_nowait(item)
                except Exception:
                    pass

            try:
                loop.call_soon_threadsafe(_enqueue)
                delivered += 1
            except RuntimeError:
                # Loop closed concurrently
                pass

        return delivered

    def shutdown(self) -> None:
        """Signal all active SSE streams to close cleanly so Uvicorn exits immediately."""
        with self._lock:
            self._shutting_down = True
            targets = list(self._subscribers)
            self._subscribers.clear()

        for loop, queue in targets:
            if loop.is_closed():
                continue

            def _close(q=queue) -> None:
                try:
                    while q.full():
                        q.get_nowait()
                    q.put_nowait(None)
                except Exception:
                    pass

            try:
                loop.call_soon_threadsafe(_close)
            except RuntimeError:
                pass


event_bus = EventBus()
