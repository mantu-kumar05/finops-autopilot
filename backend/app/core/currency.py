"""Approximate currency conversion used ONLY by the guardrails.

Why this exists: a limit like "auto-resolve up to 5000" means something very different in
USD and in INR. The policy engine converts amounts to a US-dollar equivalent before it
compares them with the limits.

These are fixed, rounded demo rates. A production system would read live rates from an FX
feed. For a currency that is not listed, `to_usd` returns None and the policy fails closed
(it sends the case to a human instead of guessing).
"""

# 1 unit of the currency expressed in US dollars (rounded, for demonstration only).
RATES_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "INR": 0.012,
    "JPY": 0.0067,
    "AUD": 0.65,
    "CAD": 0.73,
    "SGD": 0.74,
    "AED": 0.272,
}


def to_usd(amount: float, currency: str | None) -> float | None:
    """US-dollar equivalent of `amount`, or None when the currency is unknown."""
    rate = RATES_TO_USD.get((currency or "").strip().upper())
    return None if rate is None else amount * rate
