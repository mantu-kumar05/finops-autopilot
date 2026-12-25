"""Deterministic guardrails. The LLM only *recommends*; this decides.

Auto-resolve is allowed only if every check passes. Anything else is downgraded to ESCALATE.

The amount and difference limits are in US-dollar equivalent, so the same rule is fair for
USD, EUR, GBP and INR payments. An unknown currency fails closed (a human decides).
"""
from app.agents.schemas import Action, Decision, ExceptionCase, Recommendation
from app.core.config import settings
from app.core.currency import to_usd


def apply_policy(case: ExceptionCase, rec: Recommendation,
                 min_confidence: float | None = None,
                 max_amount: float | None = None,
                 max_difference: float | None = None) -> Decision:
    min_confidence = settings.AUTO_RESOLVE_MIN_CONFIDENCE if min_confidence is None else min_confidence
    max_amount = settings.AUTO_RESOLVE_MAX_AMOUNT if max_amount is None else max_amount
    max_difference = settings.AUTO_RESOLVE_MAX_DIFFERENCE if max_difference is None else max_difference

    if rec.action != Action.AUTO_RESOLVE:
        return Decision(action=rec.action, recommendation=rec,
                        policy_reasons=["Recommendation is not an auto-resolve; accepted as-is."],
                        overridden=False)

    failures: list[str] = []
    if rec.confidence < min_confidence:
        failures.append(f"confidence {rec.confidence:.2f} below {min_confidence:.2f}")
    amount_usd = to_usd(case.expected_amount, case.currency)
    difference_usd = to_usd(case.difference, case.currency)
    if amount_usd is None or difference_usd is None:
        failures.append(f"currency {case.currency} has no exchange rate, so the limits cannot be checked")
    else:
        if amount_usd > max_amount:
            failures.append(
                f"amount {case.expected_amount:.2f} {case.currency} (about {amount_usd:,.0f} USD) "
                f"above limit {max_amount:,.0f} USD")
        if difference_usd > max_difference:
            failures.append(
                f"difference {case.difference:.2f} {case.currency} (about {difference_usd:,.2f} USD) "
                f"above tolerance {max_difference:,.2f} USD")
    if case.severity.upper() in ("CRITICAL", "HIGH"):
        failures.append("severity CRITICAL/HIGH needs human review")
    if case.anomaly_prediction == -1:
        failures.append("ML flagged payment as anomalous")
    if not case.has_settlement:
        failures.append("no settlement record exists")

    if failures:
        return Decision(action=Action.ESCALATE, recommendation=rec,
                        policy_reasons=failures, overridden=True)
    return Decision(action=Action.AUTO_RESOLVE, recommendation=rec,
                    policy_reasons=["All auto-resolve checks passed."], overridden=False)
