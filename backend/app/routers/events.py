"""Server-Sent Events (SSE) endpoint for live UI updates."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import AsyncIterator

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from app.services.event_bus import event_bus

router = APIRouter(prefix="/events", tags=["Realtime Events"])


@router.get("")
async def stream_events(
    request: Request,
    heartbeat_sec: float = Query(15.0, ge=1.0, le=60.0, description="Interval heartbeat detik"),
):
    queue = event_bus.subscribe()

    async def _generator() -> AsyncIterator[str]:
        try:
            hello = json.dumps(
                {
                    "type": "connected",
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                }
            )
            yield f"event: connected\ndata: {hello}\n\n"

            while not event_bus.is_shutting_down:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=heartbeat_sec)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue

                if evt is None:
                    break
                yield evt.to_sse()
        except asyncio.CancelledError:
            pass
        finally:
            event_bus.unsubscribe(queue)

    return StreamingResponse(
        _generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
