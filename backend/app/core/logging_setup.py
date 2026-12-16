import logging
import time
import uuid


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")


async def request_logger(request, call_next):
    """HTTP middleware: request id + timing for every call."""
    rid = request.headers.get("x-request-id", uuid.uuid4().hex[:8])
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    logging.getLogger("finops.http").info(
        "%s %s -> %s %.0fms rid=%s", request.method, request.url.path, response.status_code, ms, rid)
    response.headers["x-request-id"] = rid
    return response
