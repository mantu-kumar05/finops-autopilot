"""Chat adapters against a local fake provider (no network, no API keys)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.agents.llm_client import LLMError
from app.chat import llm as chat_llm
from app.chat.llm import GeminiChat, GroqChat


def sse(*chunks):
    out = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return out.encode()


class Provider:
    """Tiny OpenAI-compatible server. `responses` is a list of (status, body_bytes, content_type)."""

    def __init__(self, responses):
        self.responses, self.requests = list(responses), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.requests.append(body)
                status, payload, ctype = outer.responses.pop(0)
                self.send_response(status)
                self.send_header("content-type", ctype)
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/chat"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture
def provider():
    made = []

    def make(responses):
        p = Provider(responses)
        made.append(p)
        return p
    yield make
    for p in made:
        p.close()


def groq(url):
    g = GroqChat(model="openai/gpt-oss-120b", api_key="k")
    g.URL = url
    return g


def content(text, finish=None):
    return {"choices": [{"delta": {"content": text}, "finish_reason": finish}]}


def test_streams_tokens_then_final_turn(provider):
    p = provider([(200, sse(content("Hel"), content("lo"), content("", "stop")), "text/event-stream")])
    events = list(groq(p.url).stream([{"role": "user", "content": "hi"}], None))
    assert [e[1] for e in events if e[0] == "delta"] == ["Hel", "lo"]
    turn = events[-1][1]
    assert turn.text == "Hello" and turn.tool_calls == []
    assert p.requests[0]["stream"] is True and p.requests[0]["reasoning_effort"] == "low"
    assert "tools" not in p.requests[0]


def test_assembles_tool_call_from_fragments(provider):
    frag = lambda **fn: {"choices": [{"delta": {"tool_calls": [{"index": 0, **fn}]}}]}  # noqa: E731
    p = provider([(200, sse(
        frag(id="call_9", function={"name": "list_exceptions", "arguments": ""}),
        frag(function={"arguments": '{"severity":'}),
        frag(function={"arguments": '"HIGH"}'}),
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}), "text/event-stream")])
    events = list(groq(p.url).stream([{"role": "user", "content": "x"}], [{"type": "function"}]))
    turn = events[-1][1]
    assert [(c.id, c.name, c.args) for c in turn.tool_calls] == [("call_9", "list_exceptions", {"severity": "HIGH"})]
    assert p.requests[0]["tools"] and p.requests[0]["tool_choice"] == "auto"


def test_bad_tool_arguments_become_empty_dict(provider):
    frag = {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c", "function": {"name": "t", "arguments": "{oops"}}]}}]}
    p = provider([(200, sse(frag), "text/event-stream")])
    turn = list(groq(p.url).stream([], None))[-1][1]
    assert turn.tool_calls[0].args == {}


def test_streaming_failure_before_text_retries_without_streaming(provider):
    ok = {"choices": [{"message": {"content": "Plain answer"}, "finish_reason": "stop"}]}
    p = provider([(400, b'{"error":"tool_use_failed"}', "application/json"),
                  (200, json.dumps(ok).encode(), "application/json")])
    events = list(groq(p.url).stream([{"role": "user", "content": "x"}], None))
    assert events[-1][1].text == "Plain answer" and p.requests[1]["stream"] is False


def test_truncated_reply_is_an_error(provider):
    p = provider([(200, sse(content("cut", "length")), "text/event-stream")] * 2
                 + [(200, json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "length"}]}).encode(),
                     "application/json")])
    with pytest.raises(LLMError):
        list(groq(p.url).stream([], None))


def test_error_after_text_is_not_silently_retried(provider):
    body = (f"data: {json.dumps(content('part'))}\n\n" + 'data: {"error": {"message": "overloaded"}}\n\n').encode()
    p = provider([(200, body, "text/event-stream")])
    gen = groq(p.url).stream([], None)
    assert next(gen) == ("delta", "part")
    with pytest.raises(LLMError):
        next(gen)
    assert len(p.requests) == 1


# ---------------- Gemini ----------------

def test_gemini_message_conversion():
    messages = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "a", "type": "function", "function": {"name": "t1", "arguments": '{"x":1}'}},
            {"id": "b", "type": "function", "function": {"name": "t2", "arguments": "{}"},
             "_raw": {"functionCall": {"name": "t2", "args": {}}, "thoughtSignature": "SIG"}}]},
        {"role": "tool", "tool_call_id": "a", "name": "t1", "content": '{"ok":true}'},
        {"role": "tool", "tool_call_id": "b", "name": "t2", "content": '{"n":2}'},
    ]
    system, contents = GeminiChat._contents(messages)
    assert system == "SYS"
    assert [c["role"] for c in contents] == ["user", "model", "user"]
    model_parts = contents[1]["parts"]
    assert model_parts[0] == {"functionCall": {"name": "t1", "args": {"x": 1}}}
    assert model_parts[1]["thoughtSignature"] == "SIG"
    responses = contents[2]["parts"]                      # parallel results share one turn
    assert [p["functionResponse"]["name"] for p in responses] == ["t1", "t2"]
    assert responses[1]["functionResponse"]["response"] == {"result": {"n": 2}}
    assert all("_tool" not in c for c in contents)


def test_gemini_complete_parses_calls_and_strips_unsupported_schema(monkeypatch):
    sent = {}

    def fake_post(url, headers, body):
        sent.update(url=url, headers=headers, body=body)
        return {"candidates": [{"content": {"parts": [
            {"text": "thinking", "thought": True},
            {"functionCall": {"name": "list_exceptions", "args": {"limit": 3}}, "thoughtSignature": "S"}]}}]}
    monkeypatch.setattr(chat_llm, "_post", fake_post)
    tools = [{"type": "function", "function": {"name": "list_exceptions", "description": "d", "parameters": {
        "type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 20}}}}},
        {"type": "function", "function": {"name": "get_agent_stats", "description": "d",
                                          "parameters": {"type": "object", "properties": {}}}}]
    turn = GeminiChat(model="gemini-2.5-flash", api_key="k").complete(
        [{"role": "system", "content": "S"}, {"role": "user", "content": "q"}], tools)
    assert turn.text == "" and turn.tool_calls[0].args == {"limit": 3}
    assert turn.tool_calls[0].raw["thoughtSignature"] == "S"
    decls = sent["body"]["tools"][0]["functionDeclarations"]
    assert "minimum" not in json.dumps(decls) and "parameters" not in decls[1]
    assert sent["headers"] == {"x-goog-api-key": "k"} and "gemini-2.5-flash" in sent["url"]


def test_gemini_empty_or_truncated_reply_is_an_error(monkeypatch):
    g = GeminiChat(model="m", api_key="k")
    monkeypatch.setattr(chat_llm, "_post", lambda *a: {"candidates": [{"content": {"parts": []}}]})
    with pytest.raises(LLMError):
        g.complete([{"role": "user", "content": "q"}], None)
    monkeypatch.setattr(chat_llm, "_post", lambda *a: {"candidates": [{"finishReason": "MAX_TOKENS", "content": {}}]})
    with pytest.raises(LLMError):
        g.complete([{"role": "user", "content": "q"}], None)


def test_provider_selection(monkeypatch):
    from app.core.config import settings
    for name in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "")
    assert chat_llm.get_chat_llm() is None
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "k")
    assert isinstance(chat_llm.get_chat_llm(), GeminiChat)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "k")
    assert isinstance(chat_llm.get_chat_llm(), GroqChat)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "k")
    assert chat_llm.get_chat_llm() is None
