"""SQL layer + endpoint logic on an in-memory SQLite database (never touches your real DB)."""
import os

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("fastapi")
os.environ.setdefault("DATABASE_URL", "sqlite://")     # importing app.db.database needs a URL; unused here

from datetime import datetime  # noqa: E402
from decimal import Decimal  # noqa: E402

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.api.agent import ReviewIn, review_exception, run_agent  # noqa: E402
from app.chat.engine import run_chat  # noqa: E402
from app.chat.repo import SqlRepo  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.models import (AgentDecision, Customer, DecisionReview, ExceptionRecord, Merchant,  # noqa: E402
                        Payment, Settlement)
from app.services.events import bus  # noqa: E402
from tests.fakes import ScriptedLLM, Turn, call  # noqa: E402

NOW = datetime(2026, 12, 1, 10, 0, 0)


@pytest.fixture
def db(monkeypatch):
    for name in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDER"):
        monkeypatch.setattr(settings, name, "")          # force the rules analyst: no network in tests
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add_all([Customer(customer_id="CUS_1", name="A", email="a@example.com"),
                     Merchant(merchant_id="MER_1", name="M", country="US")])
    for i, (amount, cur, proc) in enumerate([(100, "EUR", "processor_a"), (250, "EUR", "processor_b"),
                                             (900, "USD", "processor_a")], start=16):
        session.add(Payment(payment_id=f"PAY_{i:06d}", customer_id="CUS_1", merchant_id="MER_1",
                            amount=Decimal(amount), currency=cur, status="SUCCESS",
                            processor=proc, created_at=NOW))
    session.add(Settlement(settlement_id="SET_PAY_000016", payment_id="PAY_000016",
                           expected_amount=Decimal(100), received_amount=Decimal(95), currency="EUR",
                           status="SETTLED", settled_at=NOW))
    session.add(Settlement(settlement_id="SET_PAY_000018", payment_id="PAY_000018",
                           expected_amount=Decimal(900), received_amount=Decimal(700), currency="USD",
                           status="SETTLED", settled_at=NOW))
    session.add_all([
        ExceptionRecord(exception_id="EXC_PAY_000016", payment_id="PAY_000016", exception_type="SETTLEMENT_MISMATCH",
                        severity="MEDIUM", expected_amount=Decimal(100), actual_amount=Decimal(95),
                        difference=Decimal(5), status="OPEN", created_at=NOW),
        ExceptionRecord(exception_id="EXC_PAY_000017", payment_id="PAY_000017", exception_type="MISSING_SETTLEMENT",
                        severity="HIGH", expected_amount=Decimal(250), actual_amount=None,
                        difference=None, status="OPEN", created_at=NOW),
        ExceptionRecord(exception_id="EXC_PAY_000018", payment_id="PAY_000018", exception_type="SETTLEMENT_MISMATCH",
                        severity="CRITICAL", expected_amount=Decimal(900), actual_amount=Decimal(700),
                        difference=Decimal(200), status="OPEN", created_at=NOW)])
    session.commit()
    yield session
    session.close()


def test_summary_and_filters(db):
    repo = SqlRepo(db)
    s = repo.summary()
    assert (s["total_payments"], s["settlements"], s["exceptions"], s["open_exceptions"]) == (3, 2, 3, 3)
    assert s["by_severity"] == {"MEDIUM": 1, "HIGH": 1, "CRITICAL": 1}
    crit = repo.list_exceptions(None, "CRITICAL", None, "newest", 10)
    assert [e["exception_id"] for e in crit] == ["EXC_PAY_000018"] and crit[0]["difference"] == 200.0
    assert crit[0]["currency"] == "USD"                       # the assistant must never have to guess a currency
    assert SqlRepo(db).exception_details("EXC_PAY_000016")["exception"]["currency"] == "EUR"
    missing = repo.list_exceptions(None, None, "MISSING_SETTLEMENT", "newest", 10)
    assert missing[0]["difference"] is None


def test_sort_by_difference_puts_nulls_last(db):
    ids = [e["exception_id"] for e in SqlRepo(db).list_exceptions(None, None, None, "difference", 10)]
    assert ids == ["EXC_PAY_000018", "EXC_PAY_000016", "EXC_PAY_000017"]


def test_details_payment_and_breakdown(db):
    repo = SqlRepo(db)
    d = repo.exception_details("EXC_PAY_000018")
    assert d["payment"]["currency"] == "USD" and d["settlement"]["received_amount"] == 700.0
    assert repo.exception_details("nope") is None and repo.payment_details("nope") is None
    p = repo.payment_details("PAY_000017")
    assert p["settlement"] is None and p["exceptions"][0]["exception_id"] == "EXC_PAY_000017"
    groups = {g["key"]: g for g in repo.payments_breakdown("currency")}
    assert groups["EUR"]["count"] == 2 and groups["EUR"]["total_amount"] == 350.0


def test_agent_then_human_review_flow_updates_status_stats_and_events(db):
    last_id = bus.recent(limit=1)[-1]["id"] if bus.recent(limit=1) else 0

    result = run_agent(db, "EXC_PAY_000017")                  # missing settlement -> REQUEST_INFO
    assert result["action"] == "REQUEST_INFO"
    assert db.get(ExceptionRecord, "EXC_PAY_000017").status == "IN_REVIEW"

    out = review_exception("EXC_PAY_000017", ReviewIn(verdict="approved", note="chased processor"), db)
    assert out["status"] == "RESOLVED" and out["ai_decision_id"] is not None
    assert db.get(ExceptionRecord, "EXC_PAY_000017").status == "RESOLVED"

    run_agent(db, "EXC_PAY_000018")                           # critical mismatch -> escalated
    assert review_exception("EXC_PAY_000018", ReviewIn(verdict="rejected"), db)["status"] == "OPEN"

    stats = SqlRepo(db).agent_stats()
    assert stats["total_decisions"] == 2
    assert stats["human_review"] == {"reviewed": 2, "approved": 1, "rejected": 1, "agreement_rate": 0.5}

    types = [e["type"] for e in bus.recent(limit=20, after_id=last_id)]
    assert types.count("decision") == 2 and types.count("review") == 2


def test_review_rules(db):
    with pytest.raises(HTTPException) as err:
        review_exception("EXC_PAY_000016", ReviewIn(verdict="approved"), db)       # still OPEN
    assert err.value.status_code == 409
    with pytest.raises(HTTPException) as err:
        review_exception("EXC_NOPE", ReviewIn(verdict="approved"), db)
    assert err.value.status_code == 404
    assert db.query(DecisionReview).count() == 0 and db.query(AgentDecision).count() == 0


def test_review_without_ai_decision_is_allowed_but_not_counted(db):
    db.get(ExceptionRecord, "EXC_PAY_000016").status = "IN_REVIEW"     # e.g. set by the old Resolve button
    db.commit()
    out = review_exception("EXC_PAY_000016", ReviewIn(verdict="approved"), db)
    assert out["ai_decision_id"] is None
    assert SqlRepo(db).agent_stats()["human_review"]["reviewed"] == 0


def test_copilot_end_to_end_on_real_sql(db):
    llm = ScriptedLLM([Turn("", [call("list_exceptions", severity="CRITICAL")]),
                       Turn("EXC_PAY_000018 is the only critical one (200.00 USD difference).")])
    events = list(run_chat("critical?", [], SqlRepo(db), llm))
    done = events[-1]
    assert done["grounded"] and done["tools"] == ["list_exceptions"]
    tool_message = llm.seen[1][0][-1]["content"]
    assert "EXC_PAY_000018" in tool_message and "EXC_PAY_000016" not in tool_message
