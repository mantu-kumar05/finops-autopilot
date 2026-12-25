"""LLM adapter: Groq or Gemini (free tiers) or Claude (paid), over plain HTTPS (stdlib only).

The model only RECOMMENDS. If no key is set, or the call fails after retries, or the
output is invalid/truncated, a deterministic rules fallback is used so the system
keeps working. The policy engine (policy.py) makes the final decision.
"""
import json
import logging
import re
import time
import urllib.error
import urllib.request

from app.agents.schemas import Action, ExceptionCase, Recommendation
from app.core.config import settings

log = logging.getLogger("finops.llm")

SYSTEM_PROMPT = (
    "You are a payments reconciliation analyst. Given one exception, respond with ONLY a JSON object: "
    '{"action": "AUTO_RESOLVE|ESCALATE|REQUEST_INFO", "confidence": 0..1, '
    '"root_cause": "short phrase", "explanation": "1-2 sentences"}. '
    "Use REQUEST_INFO when a settlement is missing. Use AUTO_RESOLVE only for small, "
    "clearly benign differences (e.g. fees, rounding). When unsure, ESCALATE with low confidence."
)

# Some providers sit behind bot filters that reject Python's default user agent.
_UA = "finops-autopilot/0.3 (+https://github.com/mantu-kumar05/finops-autopilot)"


class LLMError(Exception):
    """Provider call failed or returned an unusable reply (retryable)."""

    def __init__(self, message: str = "", retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after          # seconds the provider asked us to wait (HTTP 429)


def retry_after_seconds(headers) -> float | None:
    """Parse a Retry-After header (seconds). Capped so a bad value cannot stall a request."""
    try:
        value = float(headers.get("retry-after")) if headers else None
    except (TypeError, ValueError):
        return None
    return min(max(value, 0.0), 10.0) if value is not None else None


def pace(started: float, interval: float, now: float | None = None) -> float:
    """Seconds still to wait so calls are at least `interval` apart (free-tier rate limits)."""
    now = time.monotonic() if now is None else now
    return max(0.0, interval - (now - started))


def rules_recommendation(case: ExceptionCase) -> Recommendation:
    """Deterministic fallback used with no API key or on LLM failure."""
    if not case.has_settlement or case.exception_type == "MISSING_SETTLEMENT":
        return Recommendation(action=Action.REQUEST_INFO, confidence=0.9, source="rules",
                              root_cause="Settlement not received",
                              explanation="No settlement record found; request it from the processor.")
    ratio = case.difference / case.expected_amount if case.expected_amount else 1.0
    if ratio <= 0.01:
        return Recommendation(action=Action.AUTO_RESOLVE, confidence=0.9, source="rules",
                              root_cause="Likely fee or rounding difference",
                              explanation=f"Difference of {case.difference:.2f} is within 1% of the expected amount.")
    return Recommendation(action=Action.ESCALATE, confidence=0.6, source="rules",
                          root_cause="Unexplained amount mismatch",
                          explanation=f"Difference of {case.difference:.2f} exceeds 1%; needs review.")


def parse_recommendation(text: str) -> Recommendation:
    """Extract and validate JSON from model output. Raises ValueError if invalid."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON object in model output")
    data = json.loads(match.group(0))
    data["source"] = "llm"
    return Recommendation(**data)


def _post(url: str, headers: dict, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", "user-agent": _UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=settings.LLM_TIMEOUT_SECONDS) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:                      # keep the provider's reason, never the key
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:200]
        except Exception:                                      # noqa: BLE001
            pass
        raise LLMError(f"HTTP {exc.code} {detail}", retry_after_seconds(exc.headers)) from exc


def _call_groq(case: ExceptionCase) -> str:
    model = settings.model()
    body = {
        "model": model,
        "temperature": 0,
        # reasoning models (gpt-oss) spend part of the budget thinking, so leave headroom
        "max_tokens": 1500,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": case.model_dump_json()}],
    }
    if "gpt-oss" in (model or ""):
        body["reasoning_effort"] = "low"
    data = _post("https://api.groq.com/openai/v1/chat/completions",
                 {"authorization": f"Bearer {settings.GROQ_API_KEY}"}, body)
    choice = data["choices"][0]
    if choice.get("finish_reason") == "length":
        raise LLMError("reply truncated (finish_reason=length)")
    return choice["message"]["content"] or ""


def _call_gemini(case: ExceptionCase) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.model()}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": case.model_dump_json()}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 1500, "responseMimeType": "application/json"},
    }
    data = _post(url, {"x-goog-api-key": settings.GEMINI_API_KEY}, body)
    cand = data["candidates"][0]
    if cand.get("finishReason") == "MAX_TOKENS":
        raise LLMError("reply truncated (MAX_TOKENS)")
    return "".join(p.get("text", "") for p in cand["content"]["parts"])


def _call_anthropic(case: ExceptionCase) -> str:
    data = _post("https://api.anthropic.com/v1/messages",
                 {"x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"},
                 {"model": settings.model(), "max_tokens": 400, "system": SYSTEM_PROMPT,
                  "messages": [{"role": "user", "content": case.model_dump_json()}]})
    if data.get("stop_reason") == "max_tokens":
        raise LLMError("reply truncated (max_tokens)")
    return "".join(b.get("text", "") for b in data.get("content", []))


_CALLERS = {"groq": _call_groq, "gemini": _call_gemini, "anthropic": _call_anthropic}


def _call_api(case: ExceptionCase) -> str:
    return _CALLERS[settings.provider()](case)


def recommend(case: ExceptionCase, call=None) -> Recommendation:
    provider = settings.provider()
    if not provider:
        return rules_recommendation(case)
    call = call or _call_api
    for attempt in range(settings.LLM_MAX_RETRIES + 1):
        try:
            rec = parse_recommendation(call(case))
            rec.source = "llm"
            return rec
        except (LLMError, urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError) as exc:
            log.warning("LLM %s attempt %d failed: %s", provider, attempt + 1, exc)
            wait = getattr(exc, "retry_after", None)          # 429: wait as long as the provider asks
            time.sleep(wait if wait else min(2 ** attempt, 4) * 0.25)
    log.error("LLM unavailable, using rules fallback for %s", case.exception_id)
    return rules_recommendation(case)
