"""Read-only tools the chat assistant may call.

The model never sees SQL and never writes anything. It can only call these
functions with validated arguments; every result is plain JSON-able data.
`Repo` is the data-access interface, so the logic here is tested without a database.
"""
import json
from typing import Protocol

from app.core.config import settings

STATUSES = ["OPEN", "IN_REVIEW", "RESOLVED"]
SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM"]
TYPES = ["MISSING_SETTLEMENT", "SETTLEMENT_MISMATCH"]
SORTS = ["newest", "difference", "amount"]
GROUPS = ["processor", "currency", "status", "merchant_id"]
MAX_LIMIT = 20


class Repo(Protocol):
    def summary(self) -> dict: ...
    def list_exceptions(self, status, severity, exception_type, sort_by, limit) -> list[dict]: ...
    def exception_details(self, exception_id: str) -> dict | None: ...
    def payment_details(self, payment_id: str) -> dict | None: ...
    def agent_stats(self) -> dict: ...
    def recent_decisions(self, limit: int) -> list[dict]: ...
    def payments_breakdown(self, group_by: str) -> list[dict]: ...


def _fn(name, description, properties=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {}, "required": required or []}}}


TOOL_SPECS = [
    _fn("get_dashboard_summary",
        "Counts of payments, settlements and exceptions, split by severity and status."),
    _fn("list_exceptions",
        "List reconciliation exceptions. Filter by status, severity or type; sort by newest, "
        "difference or amount. Returns at most 20 rows.",
        {"status": {"type": "string", "enum": STATUSES},
         "severity": {"type": "string", "enum": SEVERITIES},
         "exception_type": {"type": "string", "enum": TYPES},
         "sort_by": {"type": "string", "enum": SORTS},
         "limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT}}),
    _fn("get_exception_details",
        "Full detail of one exception: its payment, settlement, AI decisions and human reviews.",
        {"exception_id": {"type": "string", "description": "e.g. EXC_PAY_000016"}}, ["exception_id"]),
    _fn("get_payment",
        "One payment with its settlement and any exceptions.",
        {"payment_id": {"type": "string", "description": "e.g. PAY_000016"}}, ["payment_id"]),
    _fn("get_agent_stats",
        "AI agent statistics: decisions by action and source, guardrail overrides, human review agreement."),
    _fn("list_recent_decisions", "Most recent AI agent decisions.",
        {"limit": {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT}}),
    _fn("payments_breakdown", "Payment count and total amount grouped by one field.",
        {"group_by": {"type": "string", "enum": GROUPS}}, ["group_by"]),
    _fn("explain_policy",
        "The guardrail rules that decide whether the AI may auto-resolve an exception."),
]

TOOL_NAMES = {t["function"]["name"] for t in TOOL_SPECS}


def policy_description() -> dict:
    return {
        "rule": "The AI only recommends. Deterministic code decides. AUTO_RESOLVE is allowed only if ALL hold.",
        "min_confidence": settings.AUTO_RESOLVE_MIN_CONFIDENCE,
        "max_amount": settings.AUTO_RESOLVE_MAX_AMOUNT,
        "max_difference": settings.AUTO_RESOLVE_MAX_DIFFERENCE,
        "limits_currency": "USD equivalent (amounts in other currencies are converted first)",
        "severity": "must be MEDIUM (a difference under 10); HIGH and CRITICAL always go to a human",
        "ml_check": "the anomaly detector must call the payment normal",
        "settlement": "a settlement record must exist",
        "otherwise": "the recommendation is downgraded to ESCALATE",
    }


def _enum(args: dict, key: str, allowed: list[str], default=None):
    value = args.get(key)
    if value in (None, ""):
        return default
    value = str(value).upper() if key != "sort_by" and key != "group_by" else str(value).lower()
    if value not in allowed:
        raise ValueError(f"{key} must be one of {allowed}")
    return value


def _limit(args: dict, default: int = 10) -> int:
    try:
        value = int(args.get("limit", default))
    except (TypeError, ValueError):
        raise ValueError("limit must be a number")
    return max(1, min(value, MAX_LIMIT))


def execute_tool(name: str, args: dict | None, repo: Repo) -> dict:
    """Run one tool. Never raises: errors come back as {"error": ...} so the model can recover."""
    args = args if isinstance(args, dict) else {}
    try:
        if name == "get_dashboard_summary":
            return repo.summary()
        if name == "list_exceptions":
            rows = repo.list_exceptions(
                _enum(args, "status", STATUSES), _enum(args, "severity", SEVERITIES),
                _enum(args, "exception_type", TYPES), _enum(args, "sort_by", SORTS, "newest"),
                _limit(args))
            return {"count": len(rows), "exceptions": rows}
        if name == "get_exception_details":
            found = repo.exception_details(str(args.get("exception_id", "")).strip())
            return found or {"error": "exception not found"}
        if name == "get_payment":
            found = repo.payment_details(str(args.get("payment_id", "")).strip())
            return found or {"error": "payment not found"}
        if name == "get_agent_stats":
            return repo.agent_stats()
        if name == "list_recent_decisions":
            rows = repo.recent_decisions(_limit(args, 5))
            return {"count": len(rows), "decisions": rows}
        if name == "payments_breakdown":
            group = _enum(args, "group_by", GROUPS)
            if not group:
                raise ValueError("group_by is required")
            result = {"group_by": group, "groups": repo.payments_breakdown(group)}
            if group != "currency":
                result["note"] = ("Amounts are summed across currencies without conversion; "
                                  "trust the counts, or group by currency for money totals.")
            return result
        if name == "explain_policy":
            return policy_description()
        return {"error": f"unknown tool '{name}'"}
    except ValueError as exc:
        return {"error": str(exc)}
    except Exception as exc:                      # noqa: BLE001  a DB hiccup must not kill the chat
        return {"error": f"tool failed: {type(exc).__name__}"}


def summarize_result(name: str, result: dict) -> str:
    """One short line shown in the UI next to the tool chip."""
    if "error" in result:
        return f"error: {result['error']}"
    if name == "list_exceptions":
        return f"{result.get('count', 0)} exceptions"
    if name == "list_recent_decisions":
        return f"{result.get('count', 0)} decisions"
    if name == "payments_breakdown":
        return f"{len(result.get('groups', []))} groups"
    return "ok"


def to_json(result: dict) -> str:
    return json.dumps(result, default=str, separators=(",", ":"))
