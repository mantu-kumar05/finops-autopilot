from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from sqlalchemy import text

from app.chat.llm import get_chat_llm
from app.core.config import settings
from app.db.database import engine
from app.services import metrics
from app.services.events import bus

router = APIRouter(tags=["ops"])


@router.get("/ready")
def ready():
    """Readiness: DB reachable + which analyst mode is active."""
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        db = "connected"
    except Exception as exc:                       # noqa: BLE001
        db = f"error: {exc}"
    return {
        "ready": db == "connected",
        "database": db,
        "analyst_mode": "llm" if settings.provider() else "rules",
        "llm_provider": settings.provider(),
        "llm_model": settings.model(),
        "chat_mode": "llm" if get_chat_llm() else "rules",
        "live_clients": bus.subscriber_count(),
    }


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics():
    """Prometheus text format: request counts and latency, chat and LLM outcomes."""
    return metrics.render_prometheus()
