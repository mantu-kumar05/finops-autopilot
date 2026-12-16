import json
import pytest

from app.agents import llm_client
from app.agents.analyst import analyze
from app.agents.llm_client import parse_recommendation, rules_recommendation
from app.agents.policy import apply_policy
from app.agents.schemas import Action, ExceptionCase, Recommendation
from app.core.config import settings


def case(**kw):
    base = dict(exception_id=1, payment_id="PAY_1", exception_type="SETTLEMENT_MISMATCH",
                severity="MEDIUM", expected_amount=1000.0, received_amount=995.0)
    base.update(kw)
    return ExceptionCase(**base)


def rec(action=Action.AUTO_RESOLVE, conf=0.95):
    return Recommendation(action=action, confidence=conf, root_cause="x", explanation="y", source="llm")


def test_policy_allows_safe_auto_resolve():
    d = apply_policy(case(), rec())
    assert d.action == Action.AUTO_RESOLVE and not d.overridden


@pytest.mark.parametrize("kw,reason", [
    (dict(expected_amount=9000.0, received_amount=8999.0), "above limit"),
    (dict(received_amount=800.0), "tolerance"),
    (dict(severity="CRITICAL"), "CRITICAL"),
    (dict(anomaly_prediction=-1), "anomalous"),
    (dict(has_settlement=False), "no settlement"),
])
def test_policy_blocks_risky(kw, reason):
    d = apply_policy(case(**kw), rec())
    assert d.action == Action.ESCALATE and d.overridden
    assert any(reason in r for r in d.policy_reasons)


def test_policy_blocks_low_confidence():
    assert apply_policy(case(), rec(conf=0.5)).action == Action.ESCALATE


def test_non_auto_actions_pass_through():
    assert apply_policy(case(), rec(Action.REQUEST_INFO)).action == Action.REQUEST_INFO


def test_rules_missing_settlement():
    r = rules_recommendation(case(has_settlement=False, received_amount=None, exception_type="MISSING_SETTLEMENT"))
    assert r.action == Action.REQUEST_INFO


def test_rules_small_diff_vs_large():
    assert rules_recommendation(case()).action == Action.AUTO_RESOLVE
    assert rules_recommendation(case(received_amount=500.0)).action == Action.ESCALATE


def test_parse_handles_wrapped_json_and_rejects_bad():
    text = 'Sure! ' + json.dumps({"action": "ESCALATE", "confidence": 0.4, "root_cause": "a", "explanation": "b"})
    assert parse_recommendation(text).source == "llm"
    with pytest.raises(ValueError):
        parse_recommendation("no json here")
    with pytest.raises(Exception):
        parse_recommendation('{"action": "DELETE_EVERYTHING", "confidence": 2}')


def test_llm_used_when_key_set(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "k")
    out = '{"action":"ESCALATE","confidence":0.7,"root_cause":"r","explanation":"e"}'
    assert llm_client.recommend(case(), call=lambda c: out).source == "llm"


def test_llm_failure_falls_back_to_rules(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(settings, "LLM_MAX_RETRIES", 1)
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)
    r = llm_client.recommend(case(), call=lambda c: "garbage")
    assert r.source == "rules"


def test_llm_cannot_bypass_policy(monkeypatch):
    """Even if the model says AUTO_RESOLVE with 0.99 confidence, guardrails win."""
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "k")
    out = '{"action":"AUTO_RESOLVE","confidence":0.99,"root_cause":"r","explanation":"e"}'
    d = analyze(case(severity="CRITICAL"), call=lambda c: out)
    assert d.action == Action.ESCALATE and d.overridden
