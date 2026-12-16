"""Provider selection, request shape and failure handling - no network is used."""
import io
import json
import urllib.error

import pytest

from app.agents import llm_client
from app.agents.schemas import ExceptionCase
from app.core.config import settings


def case():
    return ExceptionCase(exception_id=1, payment_id="P1", exception_type="SETTLEMENT_MISMATCH",
                         severity="MEDIUM", expected_amount=1000.0, received_amount=995.0)


GOOD = '{"action":"ESCALATE","confidence":0.7,"root_cause":"r","explanation":"e"}'


class FakeResp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture(autouse=True)
def clean_keys(monkeypatch):
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDER", "LLM_MODEL"):
        monkeypatch.setattr(settings, k, "")
    monkeypatch.setattr(settings, "LLM_MAX_RETRIES", 0)
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)


def test_no_key_means_rules(monkeypatch):
    assert settings.provider() is None
    assert llm_client.recommend(case()).source == "rules"


def test_free_providers_win_over_paid(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "a")
    assert settings.provider() == "anthropic"
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "g")
    assert settings.provider() == "gemini"
    monkeypatch.setattr(settings, "GROQ_API_KEY", "q")
    assert settings.provider() == "groq"


def test_explicit_provider_needs_its_key(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "q")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    assert settings.provider() is None            # asked for gemini but no gemini key


def test_default_and_overridden_model(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "q")
    assert settings.model() == "openai/gpt-oss-120b"
    monkeypatch.setattr(settings, "LLM_MODEL", "other-model")
    assert settings.model() == "other-model"


def test_groq_request_shape_and_parse(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "secret-q")
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"], seen["auth"], seen["ua"] = req.full_url, req.get_header("Authorization"), req.get_header("User-agent")
        seen["body"] = json.loads(req.data)
        return FakeResp({"choices": [{"finish_reason": "stop", "message": {"content": GOOD}}]})

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", fake_urlopen)
    rec = llm_client.recommend(case())
    assert rec.source == "llm" and rec.action.value == "ESCALATE"
    assert seen["url"].startswith("https://api.groq.com/openai/v1/")
    assert seen["auth"] == "Bearer secret-q" and seen["ua"].startswith("finops-autopilot")
    assert seen["body"]["reasoning_effort"] == "low" and seen["body"]["temperature"] == 0


def test_gemini_request_shape_and_parse(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "secret-g")
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"], seen["key"] = req.full_url, req.get_header("X-goog-api-key")
        return FakeResp({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": GOOD}]}}]})

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", fake_urlopen)
    assert llm_client.recommend(case()).source == "llm"
    assert "gemini-2.5-flash:generateContent" in seen["url"] and seen["key"] == "secret-g"
    assert "secret-g" not in seen["url"]          # key travels in a header, never the URL


def test_truncated_reply_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "q")
    monkeypatch.setattr(llm_client.urllib.request, "urlopen", lambda req, timeout: FakeResp(
        {"choices": [{"finish_reason": "length", "message": {"content": '{"action":"ESC'}}]}))
    assert llm_client.recommend(case()).source == "rules"


def test_http_error_falls_back_without_leaking_key(monkeypatch, caplog):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "super-secret-key")

    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"Invalid API Key"}'))

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", boom)
    with caplog.at_level("WARNING"):
        assert llm_client.recommend(case()).source == "rules"
    assert "401" in caplog.text and "super-secret-key" not in caplog.text


def test_garbage_json_falls_back(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "q")
    monkeypatch.setattr(llm_client.urllib.request, "urlopen", lambda req, timeout: FakeResp(
        {"choices": [{"finish_reason": "stop", "message": {"content": "I cannot help"}}]}))
    assert llm_client.recommend(case()).source == "rules"
