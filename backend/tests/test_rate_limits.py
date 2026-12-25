"""Free-tier rate limits: pacing for batch jobs and Retry-After handling."""
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.agents import llm_client
from app.agents.llm_client import LLMError, pace, retry_after_seconds
from app.agents.schemas import ExceptionCase
from app.core.config import settings


def test_pace_waits_only_for_the_remaining_time():
    assert pace(started=10.0, interval=2.2, now=10.5) == pytest.approx(1.7)
    assert pace(started=10.0, interval=2.2, now=13.0) == 0.0
    assert pace(started=10.0, interval=0.0, now=10.0) == 0.0


def test_retry_after_parsing_is_safe_and_capped():
    assert retry_after_seconds({"retry-after": "2"}) == 2.0
    assert retry_after_seconds({"retry-after": "9999"}) == 10.0
    assert retry_after_seconds({"retry-after": "-4"}) == 0.0
    assert retry_after_seconds({"retry-after": "soon"}) is None
    assert retry_after_seconds({}) is None and retry_after_seconds(None) is None


def test_default_intervals_follow_the_provider(monkeypatch):
    monkeypatch.setattr(settings, "LLM_MIN_INTERVAL_SECONDS", "")
    for name, expected in (("groq", 2.2), ("gemini", 6.5)):
        monkeypatch.setattr(settings, "LLM_PROVIDER", name)
        monkeypatch.setattr(settings, f"{name.upper()}_API_KEY", "k")
        assert settings.min_interval() == expected
    monkeypatch.setattr(settings, "LLM_MIN_INTERVAL_SECONDS", "0.5")
    assert settings.min_interval() == 0.5
    monkeypatch.setattr(settings, "LLM_MIN_INTERVAL_SECONDS", "")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "")
    for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setattr(settings, key, "")
    assert settings.min_interval() == 0.0                         # rules mode: no waiting


def _server_returning(status, headers, body=b'{"error":"rate limited"}'):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_post_turns_a_429_into_llmerror_with_retry_after():
    server = _server_returning(429, {"Retry-After": "3", "content-type": "application/json"})
    try:
        with pytest.raises(LLMError) as err:
            llm_client._post(f"http://127.0.0.1:{server.server_port}/x", {}, {})
    finally:
        server.shutdown()
    assert err.value.retry_after == 3.0 and "429" in str(err.value)


def test_recommend_sleeps_for_retry_after_then_succeeds(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "k")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "LLM_MAX_RETRIES", 1)
    sleeps, calls = [], []
    monkeypatch.setattr(llm_client.time, "sleep", sleeps.append)

    def flaky(case):
        calls.append(1)
        if len(calls) == 1:
            raise LLMError("HTTP 429", retry_after=4.0)
        return '{"action":"ESCALATE","confidence":0.7,"root_cause":"x","explanation":"y"}'

    case = ExceptionCase(exception_id="E1", payment_id="P1", exception_type="SETTLEMENT_MISMATCH",
                         severity="HIGH", expected_amount=100.0, received_amount=50.0,
                         currency="EUR", has_settlement=True)
    rec = llm_client.recommend(case, call=flaky)
    assert rec.source == "llm" and sleeps == [4.0]
