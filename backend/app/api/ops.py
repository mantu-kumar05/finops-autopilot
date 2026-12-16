from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import settings
from app.db.database import engine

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
    }
