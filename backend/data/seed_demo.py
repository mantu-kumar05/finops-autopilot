"""Seed realistic demo data: more payments plus settlements covering every agent path.

    cd backend
    python -m data.seed_demo            # add payments and settlements (safe to repeat)
    python -m data.seed_demo --reset    # first clear settlements, exceptions, AI decisions, reviews

Afterwards click "Run Reconciliation" in the dashboard (or POST /reconcile-all).
All data is synthetic. --reset deletes rows from those four tables only.
"""
import random
import sys
from datetime import datetime, timedelta
from decimal import Decimal

from app.db.database import SessionLocal
from app.db.init_db import init_db
from app.models.agent_decision import AgentDecision
from app.models.customer import Customer
from app.models.decision_review import DecisionReview
from app.models.exception import ExceptionRecord
from app.models.merchant import Merchant
from app.models.payment import Payment
from app.models.settlement import Settlement
from app.services.demo_scenarios import plan_settlement

TARGET_PAYMENTS = 60
BIG_TICKETS = 3                       # payments above the auto-resolve amount limit
CURRENCIES = ["USD", "EUR", "GBP", "INR"]
PROCESSORS = ["processor_a", "processor_b", "processor_c"]


def main(reset: bool) -> None:
    init_db()                         # creates any missing tables (never touches existing data)
    db = SessionLocal()
    try:
        customers = [c for (c,) in db.query(Customer.customer_id).all()]
        merchants = [m for (m,) in db.query(Merchant.merchant_id).all()]
        if not customers or not merchants:
            sys.exit("No customers or merchants yet. Run: python -m data.generate_data")

        if reset:
            for model in (DecisionReview, AgentDecision, ExceptionRecord, Settlement):
                db.query(model).delete()
            db.commit()
            print("Cleared settlements, exceptions, AI decisions and reviews.")

        rng = random.Random(2026)
        existing = {p for (p,) in db.query(Payment.payment_id).all()}
        added_payments = 0
        for i in range(1, TARGET_PAYMENTS + 1):
            payment_id = f"PAY_{i:06d}"
            if payment_id in existing:
                continue
            big = i > TARGET_PAYMENTS - BIG_TICKETS
            amount = round(rng.uniform(5200, 9000) if big else rng.uniform(20, 3000), 2)
            db.add(Payment(
                payment_id=payment_id, customer_id=rng.choice(customers), merchant_id=rng.choice(merchants),
                amount=Decimal(str(amount)), currency=rng.choice(CURRENCIES), status="SUCCESS",
                processor=rng.choice(PROCESSORS),
                created_at=datetime.utcnow() - timedelta(minutes=rng.randint(10, 20 * 24 * 60))))
            added_payments += 1
        db.commit()

        have_settlement = {p for (p,) in db.query(Settlement.payment_id).all()}
        added = {"exact": 0, "fee": 0, "rounding": 0, "moderate": 0, "large": 0, "missing": 0}
        for payment in db.query(Payment).order_by(Payment.payment_id).all():
            amount = Decimal(str(payment.amount))
            scenario, diff = plan_settlement(payment.payment_id, float(amount))
            if payment.payment_id > f"PAY_{TARGET_PAYMENTS - BIG_TICKETS:06d}":   # big tickets: tiny diff
                scenario, diff = "fee", Decimal("3.00")
            added[scenario] += 1
            if diff is None or payment.payment_id in have_settlement:
                continue
            db.add(Settlement(
                settlement_id=f"SET_{payment.payment_id}", payment_id=payment.payment_id,
                expected_amount=amount, received_amount=amount - diff, currency=payment.currency,
                status="SETTLED", settled_at=min(datetime.utcnow(), payment.created_at + timedelta(days=2))))
        db.commit()
        print(f"Added {added_payments} payments. Scenarios: {added}")
        print('Next: click "Run Reconciliation" in the dashboard, then "Run AI Agent on All Open".')
    finally:
        db.close()


if __name__ == "__main__":
    main(reset="--reset" in sys.argv)
