import logging
import re
import time
import uuid

from app.services import metrics

_ID_SEGMENT = re.compile(r"/(?:(?:EXC|PAY|CUS|MER|SET)_[A-Za-z0-9_]+|[0-9a-f]{12}|\d+)(?=/|$)")


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _route_label(scope) -> str:
    """Low-cardinality path for metrics: the route template, else IDs masked."""
    route = scope.get("route")
    path = getattr(route, "path", None)
    return path or _ID_SEGMENT.sub("/{id}", scope.get("path", ""))[:80]


class RequestLogMiddleware:
    """Pure ASGI middleware: request id, timing, access log and metrics.

    Written as plain ASGI (not BaseHTTPMiddleware) so long-lived streaming
    responses (SSE) pass straight through without buffering.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")[:64]
        rid = incoming or uuid.uuid4().hex[:8]
        start = time.perf_counter()
        status = 500

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = dict(message)
                message["headers"] = [*message.get("headers", []), (b"x-request-id", rid.encode("latin-1"))]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            ms = (time.perf_counter() - start) * 1000
            label = _route_label(scope)
            logging.getLogger("finops.http").info(
                "%s %s -> %s %.0fms rid=%s", scope["method"], scope["path"], status, ms, rid)
            metrics.inc("http_requests_total", method=scope["method"], path=label, status=status)
            metrics.inc("http_request_duration_ms_sum", ms, path=label)
            metrics.inc("http_request_duration_ms_count", path=label)
