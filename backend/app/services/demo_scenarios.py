"""Deterministic demo scenarios for synthetic settlements (used by data/seed_demo.py).

The same payment id always gets the same scenario, so the seed script is idempotent
and the demo shows every path of the agent: matches, auto-resolves, guardrail
overrides, escalations and missing settlements.
"""
import random
from decimal import Decimal

# (scenario, probability weight)
SCENARIOS = [("exact", 35), ("fee", 22), ("moderate", 10), ("large", 10), ("missing", 15), ("rounding", 8)]


def plan_settlement(payment_id: str, amount: float) -> tuple[str, Decimal | None]:
    """Returns (scenario, difference). difference is None when no settlement exists."""
    rng = random.Random(payment_id)
    names, weights = zip(*SCENARIOS)
    scenario = rng.choices(names, weights=weights)[0]
    if scenario == "exact":
        return scenario, Decimal("0")
    if scenario == "missing":
        return scenario, None
    if scenario == "rounding":
        return scenario, Decimal("1.00")                          # MEDIUM, smallest mismatch
    if scenario == "fee":
        return scenario, Decimal(str(round(rng.uniform(2.0, 9.5), 2)))      # MEDIUM
    if scenario == "moderate":
        return scenario, Decimal(str(round(rng.uniform(10.0, 95.0), 2)))    # HIGH
    cap = max(120.0, min(400.0, float(amount) * 0.3))
    return scenario, Decimal(str(round(rng.uniform(100.0, cap), 2)))        # CRITICAL
