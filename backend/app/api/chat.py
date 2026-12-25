"""POST /chat: streams the assistant's tool calls and answer as Server-Sent Events."""
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints

from app.chat.engine import run_chat
from app.chat.llm import get_chat_llm
from app.chat.repo import SqlRepo
from app.chat.sse import sse
from app.core.config import settings
from app.db.database import SessionLocal
from app.services import metrics
from app.services.ratelimit import RateLimiter

log = logging.getLogger("finops.chat")
router = APIRouter(prefix="/chat", tags=["chat"])
limiter = RateLimiter(settings.CHAT_RATE_LIMIT_PER_MIN, 60.0)

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]          # clients can never inject system or tool messages
    content: Annotated[str, StringConstraints(max_length=4000)]


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                              max_length=settings.CHAT_MAX_MESSAGE_CHARS)]
    history: list[HistoryTurn] = Field(default_factory=list, max_length=40)


def client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("")
def chat(body: ChatRequest, request: Request):
    key = client_key(request)
    if not limiter.allow(key):
        metrics.inc("chat_requests_total", outcome="rate_limited")
        raise HTTPException(429, "Too many messages. Please wait a moment.",
                            headers={"Retry-After": str(limiter.retry_after(key))})
    metrics.inc("chat_requests_total", outcome="accepted")
    history = [turn.model_dump() for turn in body.history]

    def stream():
        db = SessionLocal()                      # own session: the response outlives the request scope
        try:
            for event in run_chat(body.message, history, SqlRepo(db), get_chat_llm(),
                                  settings.CHAT_MAX_TOOL_STEPS, settings.CHAT_MAX_HISTORY):
                yield sse(event)
        except Exception:                        # noqa: BLE001
            log.exception("chat failed")
            yield sse({"type": "error", "text": "Something went wrong. Please try again."})
        finally:
            db.close()

    return StreamingResponse(stream(), media_type="text/event-stream", headers=SSE_HEADERS)
