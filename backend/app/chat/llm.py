"""Chat adapters with tool calling: Groq (streams tokens) and Gemini. Both are free tiers.

Internally messages use the OpenAI shape (system/user/assistant/tool). Each adapter
exposes `stream(messages, tools)` yielding ("delta", text) pieces and finally
("turn", Turn). If streaming fails before any text was sent, Groq quietly retries
without streaming.
"""
import json
import logging
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field

from app.agents.llm_client import LLMError, _UA, _post, retry_after_seconds
from app.core.config import settings

log = logging.getLogger("finops.chat.llm")


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict
    raw: dict | None = None            # provider-specific part, echoed back (Gemini thought signatures)


@dataclass
class Turn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


def _parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


class GroqChat:
    URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, model: str | None = None, api_key: str | None = None):
        self.model = model or settings.model()
        self.api_key = api_key or settings.GROQ_API_KEY

    def _body(self, messages, tools, stream: bool) -> dict:
        body = {"model": self.model, "messages": messages, "temperature": 0.2,
                "max_tokens": 2000, "stream": stream}
        if "gpt-oss" in (self.model or ""):
            body["reasoning_effort"] = "low"
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        return body

    def _headers(self) -> dict:
        return {"content-type": "application/json", "user-agent": _UA,
                "authorization": f"Bearer {self.api_key}"}

    def complete(self, messages, tools) -> Turn:
        data = _post(self.URL, {"authorization": f"Bearer {self.api_key}"},
                     self._body(messages, tools, stream=False))
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise LLMError("reply truncated (finish_reason=length)")
        msg = choice["message"]
        calls = [ToolCall(tc.get("id") or f"call_{i}", tc["function"]["name"],
                          _parse_args(tc["function"].get("arguments")))
                 for i, tc in enumerate(msg.get("tool_calls") or [])]
        return Turn(msg.get("content") or "", calls)

    def _stream(self, messages, tools):
        req = urllib.request.Request(self.URL, data=json.dumps(self._body(messages, tools, True)).encode(),
                                     method="POST", headers=self._headers())
        try:
            resp = urllib.request.urlopen(req, timeout=settings.CHAT_TIMEOUT_SECONDS)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:                                  # noqa: BLE001
                pass
            raise LLMError(f"HTTP {exc.code} {detail}", retry_after_seconds(exc.headers)) from exc
        text, calls, finish = [], {}, None
        try:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                chunk = json.loads(payload)
                if chunk.get("error"):
                    raise LLMError(f"stream error: {str(chunk['error'])[:200]}")
                choice = (chunk.get("choices") or [{}])[0]
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    text.append(delta["content"])
                    yield ("delta", delta["content"])
                for tc in delta.get("tool_calls") or []:
                    slot = calls.setdefault(tc.get("index", 0), {"id": None, "name": "", "args": ""})
                    slot["id"] = tc.get("id") or slot["id"]
                    fn = tc.get("function") or {}
                    slot["name"] += fn.get("name") or ""
                    slot["args"] += fn.get("arguments") or ""
                finish = choice.get("finish_reason") or finish
        finally:
            resp.close()
        if finish == "length":
            raise LLMError("reply truncated (finish_reason=length)")
        tool_calls = [ToolCall(c["id"] or f"call_{i}", c["name"], _parse_args(c["args"]))
                      for i, c in sorted(calls.items()) if c["name"]]
        yield ("turn", Turn("".join(text), tool_calls))

    def stream(self, messages, tools):
        sent = False
        try:
            for event in self._stream(messages, tools):
                sent = sent or event[0] == "delta"
                yield event
            return
        except (LLMError, urllib.error.URLError, OSError, ValueError, KeyError, IndexError) as exc:
            if sent:
                raise LLMError(f"stream interrupted: {exc}") from exc
            log.warning("groq streaming failed (%s); retrying without streaming", exc)
        turn = self.complete(messages, tools)
        if turn.text:
            yield ("delta", turn.text)
        yield ("turn", turn)


def _gemini_schema(schema: dict) -> dict:
    """Gemini accepts an OpenAPI subset: drop keys it may reject."""
    out = {k: v for k, v in schema.items() if k not in ("minimum", "maximum")}
    if "properties" in out:
        out["properties"] = {k: _gemini_schema(v) for k, v in out["properties"].items()}
    return out


class GeminiChat:
    def __init__(self, model: str | None = None, api_key: str | None = None):
        self.model = model or settings.model()
        self.api_key = api_key or settings.GEMINI_API_KEY

    @staticmethod
    def _contents(messages):
        system, contents = "", []
        for m in messages:
            role = m["role"]
            if role == "system":
                system = m["content"]
            elif role == "user":
                contents.append({"role": "user", "parts": [{"text": m["content"]}]})
            elif role == "assistant":
                parts = [{"text": m["content"]}] if m.get("content") else []
                for tc in m.get("tool_calls") or []:
                    parts.append(tc.get("_raw") or {"functionCall": {
                        "name": tc["function"]["name"], "args": _parse_args(tc["function"]["arguments"])}})
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
            elif role == "tool":
                part = {"functionResponse": {"name": m.get("name", "tool"),
                                             "response": {"result": _parse_args(m["content"])}}}
                if contents and contents[-1]["role"] == "user" and contents[-1].get("_tool"):
                    contents[-1]["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part], "_tool": True})
        for c in contents:
            c.pop("_tool", None)
        return system, contents

    def complete(self, messages, tools) -> Turn:
        system, contents = self._contents(messages)
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2000}}
        if tools:
            decls = []
            for t in tools:
                fn = dict(t["function"])
                params = fn.pop("parameters", None)
                if params and params.get("properties"):
                    fn["parameters"] = _gemini_schema(params)
                decls.append(fn)
            body["tools"] = [{"functionDeclarations": decls}]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        data = _post(url, {"x-goog-api-key": self.api_key}, body)
        cand = data["candidates"][0]
        if cand.get("finishReason") == "MAX_TOKENS":
            raise LLMError("reply truncated (MAX_TOKENS)")
        text, calls = [], []
        for part in (cand.get("content") or {}).get("parts", []):
            if part.get("functionCall"):
                fc = part["functionCall"]
                calls.append(ToolCall(f"call_{uuid.uuid4().hex[:8]}", fc["name"],
                                      _parse_args(fc.get("args")), raw=part))
            elif part.get("text") and not part.get("thought"):
                text.append(part["text"])
        if not text and not calls:
            raise LLMError("empty reply")
        return Turn("".join(text), calls)

    def stream(self, messages, tools):
        turn = self.complete(messages, tools)
        if turn.text:
            yield ("delta", turn.text)
        yield ("turn", turn)


def get_chat_llm():
    """The active free provider's chat adapter, or None (rules mode)."""
    provider = settings.provider()
    if provider == "groq":
        return GroqChat()
    if provider == "gemini":
        return GeminiChat()
    return None            # anthropic is paid and not wired for chat: the rules assistant is used
