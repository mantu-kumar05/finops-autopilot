"""Shared test doubles: an in-memory repo and a scripted chat model."""
from app.agents.llm_client import LLMError
from app.chat.llm import ToolCall, Turn

EXCEPTIONS = [
    {"exception_id": "EXC_PAY_000016", "payment_id": "PAY_000016", "exception_type": "MISSING_SETTLEMENT",
     "severity": "HIGH", "status": "OPEN", "currency": "EUR", "expected_amount": 250.0, "actual_amount": None,
     "difference": None, "created_at": "2026-12-01T10:00:00"},
    {"exception_id": "EXC_PAY_000017", "payment_id": "PAY_000017", "exception_type": "SETTLEMENT_MISMATCH",
     "severity": "CRITICAL", "status": "OPEN", "currency": "INR", "expected_amount": 900.0, "actual_amount": 700.0,
     "difference": 200.0, "created_at": "2026-12-02T10:00:00"},
    {"exception_id": "EXC_PAY_000018", "payment_id": "PAY_000018", "exception_type": "SETTLEMENT_MISMATCH",
     "severity": "MEDIUM", "status": "IN_REVIEW", "currency": "GBP", "expected_amount": 100.0, "actual_amount": 95.0,
     "difference": 5.0, "created_at": "2026-12-03T10:00:00"},
]


class FakeRepo:
    def __init__(self):
        self.calls = []

    def summary(self):
        self.calls.append("summary")
        return {"total_payments": 60, "settlements": 40, "exceptions": 3, "open_exceptions": 2,
                "by_status": {"OPEN": 2, "IN_REVIEW": 1}, "by_severity": {"HIGH": 1, "CRITICAL": 1, "MEDIUM": 1},
                "by_type": {"MISSING_SETTLEMENT": 1, "SETTLEMENT_MISMATCH": 2}}

    def list_exceptions(self, status, severity, exception_type, sort_by, limit):
        self.calls.append(("list", status, severity, exception_type, sort_by, limit))
        rows = [e for e in EXCEPTIONS
                if (not status or e["status"] == status) and (not severity or e["severity"] == severity)
                and (not exception_type or e["exception_type"] == exception_type)]
        if sort_by == "difference":
            rows = sorted(rows, key=lambda e: e["difference"] or 0, reverse=True)
        return rows[:limit]

    def exception_details(self, exception_id):
        for e in EXCEPTIONS:
            if e["exception_id"] == exception_id:
                return {"exception": e, "payment": {"payment_id": e["payment_id"], "amount": e["expected_amount"],
                                                    "currency": "EUR", "processor": "processor_a"},
                        "settlement": None, "ai_decisions": [], "human_reviews": []}
        return None

    def payment_details(self, payment_id):
        if payment_id == "PAY_000016":
            return {"payment": {"payment_id": payment_id, "amount": 250.0, "currency": "EUR", "status": "SUCCESS",
                                "processor": "processor_a"}, "settlement": None, "exceptions": [EXCEPTIONS[0]]}
        return None

    def agent_stats(self):
        return {"total_decisions": 4, "by_action": {"ESCALATE": 3, "REQUEST_INFO": 1}, "by_source": {"llm": 4},
                "policy_overrides": 1,
                "human_review": {"reviewed": 2, "approved": 1, "rejected": 1, "agreement_rate": 0.5}}

    def recent_decisions(self, limit):
        return []

    def payments_breakdown(self, group_by):
        return [{"key": "processor_a", "count": 30, "total_amount": 1000.0}]


class ScriptedLLM:
    """Plays back a list of Turns (or exceptions); records what it was sent."""

    def __init__(self, script):
        self.script = list(script)
        self.seen = []

    def stream(self, messages, tools):
        self.seen.append((list(messages), tools))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if item.text:
            yield ("delta", item.text)
        yield ("turn", item)


def call(name, **args):
    return ToolCall(id=f"c_{name}", name=name, args=args)


__all__ = ["FakeRepo", "ScriptedLLM", "call", "Turn", "LLMError", "EXCEPTIONS"]
