"""Live event stream (Server-Sent Events): decisions, reviews and job progress."""
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.services.events import bus, sse_stream

router = APIRouter(prefix="/events", tags=["events"])


@router.get("/stream")
def stream(request: Request):
    try:
        last_id = int(request.headers.get("last-event-id", "0"))
    except ValueError:
        last_id = 0
    return StreamingResponse(
        sse_stream(bus, last_event_id=last_id), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.get("/recent")
def recent(limit: int = 30):
    return bus.recent(limit=max(1, min(limit, 100)))
