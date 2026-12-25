from collections import Counter
from decimal import Decimal

from app.services.demo_scenarios import plan_settlement


def test_same_payment_always_gets_same_scenario():
    assert plan_settlement("PAY_000007", 100.0) == plan_settlement("PAY_000007", 100.0)


def test_scenarios_map_to_the_severities_the_reconciler_uses():
    seen = {}
    for i in range(1, 400):
        scenario, diff = plan_settlement(f"PAY_{i:06d}", 500.0)
        seen.setdefault(scenario, []).append(diff)
    assert set(seen) == {"exact", "fee", "moderate", "large", "missing", "rounding"}
    assert all(d is None for d in seen["missing"]) and all(d == 0 for d in seen["exact"])
    assert all(Decimal("1") <= d < Decimal("10") for d in seen["fee"] + seen["rounding"])   # MEDIUM
    assert all(Decimal("10") <= d < Decimal("100") for d in seen["moderate"])               # HIGH
    assert all(d >= Decimal("100") for d in seen["large"])                                  # CRITICAL


def test_demo_set_exercises_every_path():
    counts = Counter(plan_settlement(f"PAY_{i:06d}", 800.0)[0] for i in range(1, 61))
    assert all(counts[s] >= 3 for s in ("exact", "fee", "moderate", "large", "missing")), counts
