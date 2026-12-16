"""Labeled scenarios for measuring recommendation quality (rules or LLM).
Run: python -m tests.eval_set"""
from app.agents.analyst import analyze
from app.agents.schemas import Action, ExceptionCase

SCENARIOS = [
    (dict(expected_amount=1000, received_amount=995), Action.AUTO_RESOLVE),
    (dict(expected_amount=3710.34, received_amount=3690.34, severity="HIGH"), Action.ESCALATE),
    (dict(expected_amount=566.65, received_amount=None, has_settlement=False,
          exception_type="MISSING_SETTLEMENT"), Action.REQUEST_INFO),
    (dict(expected_amount=20000, received_amount=19000, severity="CRITICAL"), Action.ESCALATE),
    (dict(expected_amount=200, received_amount=199.5), Action.AUTO_RESOLVE),
    (dict(expected_amount=800, received_amount=700, anomaly_prediction=-1), Action.ESCALATE),
]

if __name__ == "__main__":
    ok = 0
    for i, (kw, want) in enumerate(SCENARIOS, 1):
        base = dict(exception_id=i, payment_id=f"P{i}", exception_type="SETTLEMENT_MISMATCH", severity="MEDIUM")
        base.update(kw)
        got = analyze(ExceptionCase(**base)).action
        ok += got == want
        print(f"{i}: want={want.value:13} got={got.value:13} {'OK' if got == want else 'FAIL'}")
    print(f"accuracy {ok}/{len(SCENARIOS)}")
