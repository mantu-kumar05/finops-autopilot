"""In-process pub/sub that feeds the live Server-Sent Events stream.

Publishers (the agent, the job runner, the review endpoint) call `bus.publish`.
Each browser tab holds one subscriber queue. A slow or dead subscriber can never
block a publisher: its queue is bounded and the oldest event is dropped when full.
A small ring buffer lets a reconnecting client catch up via the Last-Event-ID header.
Single-process by design; swap for Redis pub/sub to run several instances.
"""
import json
import queue
import threading
import time
from collections import deque
from datetime import datetime, timezone

MAX_SUBSCRIBERS = 100


class EventBus:
    def __init__(self, history: int = 100, queue_size: int = 200):
        self._lock = threading.Lock()
        self._subs: set[queue.Queue] = set()
        self._history: deque = deque(maxlen=history)
        self._seq = 0
        self._queue_size = queue_size

    def publish(self, type: str, data: dict | None = None) -> dict:
        with self._lock:
            self._seq += 1
            event = {"id": self._seq, "type": type, "data": data or {},
                     "ts": datetime.now(timezone.utc).isoformat()}
            self._history.append(event)
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:                      # drop the oldest, keep the newest
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except (queue.Empty, queue.Full):
                    pass
        return event

    def subscribe(self) -> queue.Queue | None:
        with self._lock:
            if len(self._subs) >= MAX_SUBSCRIBERS:
                return None
            q: queue.Queue = queue.Queue(maxsize=self._queue_size)
            self._subs.add(q)
            return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)

    def recent(self, limit: int = 20, after_id: int = 0) -> list[dict]:
        with self._lock:
            events = [e for e in self._history if e["id"] > after_id]
        return events[-limit:]


bus = EventBus()


def format_sse(event: dict) -> str:
    """One SSE frame. `id` lets the browser resume with Last-Event-ID."""
    return f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"


def sse_stream(event_bus: EventBus, last_event_id: int = 0, heartbeat: float = 15.0,
               max_seconds: float = 600.0):
    """Generator of SSE text. Ends after `max_seconds` so connections recycle
    (EventSource reconnects by itself and resumes from Last-Event-ID)."""
    q = event_bus.subscribe()
    if q is None:
        yield "retry: 5000\n: too many live connections\n\n"
        return
    try:
        yield "retry: 3000\n: connected\n\n"
        for event in event_bus.recent(limit=50, after_id=last_event_id):
            yield format_sse(event)
        deadline = time.monotonic() + max_seconds
        while time.monotonic() < deadline:
            try:
                yield format_sse(q.get(timeout=heartbeat))
            except queue.Empty:
                yield ": keepalive\n\n"
    finally:
        event_bus.unsubscribe(q)
