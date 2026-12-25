import asyncio
import json
import threading
import time

from app.core.logging_setup import RequestLogMiddleware, _route_label
from app.services import metrics
from app.services.events import EventBus, format_sse, sse_stream
from app.services.jobs import JobManager
from app.services.ratelimit import RateLimiter


# ---------------- event bus ----------------

def test_publish_assigns_increasing_ids_and_delivers():
    bus = EventBus()
    q = bus.subscribe()
    first = bus.publish("decision", {"a": 1})
    second = bus.publish("review", {"b": 2})
    assert (first["id"], second["id"]) == (1, 2)
    assert q.get_nowait()["type"] == "decision" and q.get_nowait()["data"] == {"b": 2}


def test_slow_subscriber_never_blocks_and_keeps_newest():
    bus = EventBus(queue_size=3)
    q = bus.subscribe()
    for i in range(10):
        bus.publish("tick", {"i": i})
    seen = [q.get_nowait()["data"]["i"] for _ in range(3)]
    assert seen == [7, 8, 9]


def test_subscriber_cap_and_unsubscribe(monkeypatch):
    from app.services import events
    monkeypatch.setattr(events, "MAX_SUBSCRIBERS", 2)
    bus = EventBus()
    a, b = bus.subscribe(), bus.subscribe()
    assert bus.subscribe() is None
    bus.unsubscribe(a)
    assert bus.subscribe() is not None and bus.subscriber_count() == 2


def test_recent_supports_resume_after_id():
    bus = EventBus(history=5)
    for i in range(8):
        bus.publish("t", {"i": i})
    assert [e["id"] for e in bus.recent(limit=10)] == [4, 5, 6, 7, 8]
    assert [e["id"] for e in bus.recent(after_id=6)] == [7, 8]


def test_sse_frame_format():
    frame = format_sse({"id": 7, "type": "decision", "data": {"x": 1}})
    assert frame.startswith("id: 7\nevent: decision\ndata: ") and frame.endswith("\n\n")
    assert json.loads(frame.split("data: ")[1])["data"] == {"x": 1}


def test_stream_replays_then_goes_live_then_heartbeats_and_cleans_up():
    bus = EventBus()
    bus.publish("old", {})
    gen = sse_stream(bus, last_event_id=0, heartbeat=0.05, max_seconds=5)
    assert "connected" in next(gen)
    assert "event: old" in next(gen)
    assert next(gen) == ": keepalive\n\n"
    bus.publish("live", {})
    assert "event: live" in next(gen)
    assert bus.subscriber_count() == 1
    gen.close()
    assert bus.subscriber_count() == 0


def test_stream_ends_after_max_seconds():
    bus = EventBus()
    frames = list(sse_stream(bus, heartbeat=0.02, max_seconds=0.1))
    assert frames[0].startswith("retry:") and bus.subscriber_count() == 0


def test_stream_rejects_when_full(monkeypatch):
    from app.services import events
    monkeypatch.setattr(events, "MAX_SUBSCRIBERS", 0)
    assert "too many" in "".join(sse_stream(EventBus()))


def test_job_status_changes_are_published():
    seen = []
    m = JobManager(on_change=lambda job: seen.append(job["status"]))
    jid = m.submit("t", lambda: 1)
    end = time.time() + 3
    while m.get(jid)["status"] != "done" and time.time() < end:
        time.sleep(0.01)
    time.sleep(0.05)
    assert seen[0] == "queued" and seen[-1] == "done" and "running" in seen


def test_a_broken_listener_cannot_break_jobs():
    def boom(job):
        raise RuntimeError("listener bug")
    m = JobManager(on_change=boom)
    jid = m.submit("t", lambda: 5)
    end = time.time() + 3
    while m.get(jid)["status"] != "done" and time.time() < end:
        time.sleep(0.01)
    assert m.get(jid)["result"] == 5


# ---------------- rate limiter ----------------

def test_rate_limit_window_and_isolation():
    rl = RateLimiter(limit=3, window_seconds=60)
    assert [rl.allow("a", now=t) for t in (0, 1, 2, 3)] == [True, True, True, False]
    assert rl.allow("b", now=3)                       # other clients unaffected
    assert rl.retry_after("a", now=3) >= 57
    assert rl.allow("a", now=61)                      # window slid past the first hit


def test_rate_limit_memory_is_bounded():
    rl = RateLimiter(limit=1, window_seconds=1, max_keys=10)
    for i in range(50):
        rl.allow(f"k{i}", now=100 + i * 2)
    assert len(rl._hits) <= 12


# ---------------- metrics ----------------

def test_metrics_render_prometheus_text():
    metrics.reset()
    metrics.inc("http_requests_total", method="GET", path="/ready", status=200)
    metrics.inc("http_requests_total", method="GET", path="/ready", status=200)
    metrics.inc("chat_requests_total", outcome='ra"te')
    text = metrics.render_prometheus()
    assert 'http_requests_total{method="GET",path="/ready",status="200"} 2' in text
    assert r'outcome="ra\"te"' in text


def test_route_label_masks_ids():
    assert _route_label({"path": "/exceptions/EXC_PAY_000016/resolve"}) == "/exceptions/{id}/resolve"
    assert _route_label({"path": "/jobs/0123456789ab"}) == "/jobs/{id}"
    assert _route_label({"path": "/agent/stats"}) == "/agent/stats"


# ---------------- ASGI middleware (also proves SSE streams through it unbuffered) ----------------

async def asgi_get(app, path, headers=()):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)
    scope = {"type": "http", "method": "GET", "path": path, "headers": list(headers)}
    await app(scope, receive, send)
    return sent


def make_app(chunks):
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/event-stream")]})
        for c in chunks:
            await send({"type": "http.response.body", "body": c, "more_body": True})
        await send({"type": "http.response.body", "body": b"", "more_body": False})
    return RequestLogMiddleware(app)


def test_middleware_adds_request_id_keeps_chunks_and_counts():
    metrics.reset()
    sent = asyncio.run(asgi_get(make_app([b"a", b"b"]), "/events/stream"))
    start = sent[0]
    assert dict(start["headers"])[b"x-request-id"]
    assert [m.get("body") for m in sent[1:]] == [b"a", b"b", b""]
    assert 'http_requests_total{method="GET",path="/events/stream",status="200"} 1' in metrics.render_prometheus()


def test_middleware_echoes_incoming_request_id():
    sent = asyncio.run(asgi_get(make_app([]), "/x", headers=[(b"x-request-id", b"abc123")]))
    assert dict(sent[0]["headers"])[b"x-request-id"] == b"abc123"


def test_middleware_counts_a_crash_as_500():
    metrics.reset()

    async def broken(scope, receive, send):
        raise RuntimeError("boom")
    try:
        asyncio.run(asgi_get(RequestLogMiddleware(broken), "/jobs/0123456789ab"))
    except RuntimeError:
        pass
    assert 'path="/jobs/{id}",status="500"' in metrics.render_prometheus()


def test_threaded_publish_is_safe():
    bus = EventBus()
    q = bus.subscribe()
    threads = [threading.Thread(target=lambda: [bus.publish("t") for _ in range(50)]) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    ids = [bus.recent(limit=1000)[i]["id"] for i in range(len(bus.recent(limit=1000)))]
    assert bus._seq == 400 and ids == sorted(ids) and q.qsize() == 200
