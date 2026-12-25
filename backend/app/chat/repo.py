"""SQLAlchemy implementation of the chat tools' data access (read-only)."""
from datetime import datetime

from sqlalchemy import func, nullslast
from sqlalchemy.orm import Session

from app.models.agent_decision import AgentDecision
from app.models.decision_review import DecisionReview
from app.models.exception import ExceptionRecord
from app.models.payment import Payment
from app.models.settlement import Settlement


def _num(value):
    return float(value) if value is not None else None


def _plain(value):
    return value.isoformat() if isinstance(value, datetime) else value


def _row(obj) -> dict:
    return {c.name: _plain(getattr(obj, c.name)) for c in obj.__table__.columns}


def _exc(e: ExceptionRecord, currency: str | None = None) -> dict:
    return {"exception_id": e.exception_id, "payment_id": e.payment_id,
            "exception_type": e.exception_type, "severity": e.severity, "status": e.status,
            "currency": currency, "expected_amount": _num(e.expected_amount),
            "actual_amount": _num(e.actual_amount), "difference": _num(e.difference),
            "created_at": _plain(e.created_at)}


def _payment(p: Payment) -> dict:
    return {"payment_id": p.payment_id, "customer_id": p.customer_id, "merchant_id": p.merchant_id,
            "amount": _num(p.amount), "currency": p.currency, "status": p.status,
            "processor": p.processor, "created_at": _plain(p.created_at)}


def _settlement(s: Settlement) -> dict:
    return {"settlement_id": s.settlement_id, "expected_amount": _num(s.expected_amount),
            "received_amount": _num(s.received_amount), "currency": s.currency,
            "status": s.status, "settled_at": _plain(s.settled_at)}


def _decision(d: AgentDecision) -> dict:
    return {"id": d.id, "exception_id": d.exception_id, "payment_id": d.payment_id,
            "final_action": d.final_action, "llm_action": d.llm_action,
            "confidence": d.confidence, "source": d.source, "root_cause": d.root_cause,
            "explanation": d.explanation, "overridden": d.overridden == "true",
            "policy_reasons": d.policy_reasons, "created_at": _plain(d.created_at)}


class SqlRepo:
    def __init__(self, db: Session):
        self.db = db

    def _counts(self, col) -> dict:
        return {k: v for k, v in self.db.query(col, func.count()).group_by(col).all()}

    def summary(self) -> dict:
        q = self.db.query
        by_status = self._counts(ExceptionRecord.status)
        return {
            "total_payments": q(func.count(Payment.payment_id)).scalar() or 0,
            "settlements": q(func.count(Settlement.settlement_id)).scalar() or 0,
            "exceptions": q(func.count(ExceptionRecord.exception_id)).scalar() or 0,
            "open_exceptions": by_status.get("OPEN", 0),
            "by_status": by_status,
            "by_severity": self._counts(ExceptionRecord.severity),
            "by_type": self._counts(ExceptionRecord.exception_type),
        }

    def list_exceptions(self, status, severity, exception_type, sort_by, limit) -> list[dict]:
        query = self.db.query(ExceptionRecord)
        if status:
            query = query.filter(ExceptionRecord.status == status)
        if severity:
            query = query.filter(ExceptionRecord.severity == severity)
        if exception_type:
            query = query.filter(ExceptionRecord.exception_type == exception_type)
        if sort_by == "difference":
            query = query.order_by(nullslast(ExceptionRecord.difference.desc()))
        elif sort_by == "amount":
            query = query.order_by(nullslast(ExceptionRecord.expected_amount.desc()))
        else:
            query = query.order_by(ExceptionRecord.created_at.desc())
        rows = query.limit(limit).all()
        currencies = {}
        if rows:
            currencies = dict(self.db.query(Payment.payment_id, Payment.currency)
                              .filter(Payment.payment_id.in_([e.payment_id for e in rows])).all())
        return [_exc(e, currencies.get(e.payment_id)) for e in rows]

    def exception_details(self, exception_id: str) -> dict | None:
        exc = self.db.get(ExceptionRecord, exception_id)
        if not exc:
            return None
        payment = self.db.get(Payment, exc.payment_id)
        settlement = self.db.query(Settlement).filter(Settlement.payment_id == exc.payment_id).first()
        decisions = (self.db.query(AgentDecision).filter(AgentDecision.exception_id == str(exception_id))
                     .order_by(AgentDecision.id.desc()).limit(3).all())
        reviews = (self.db.query(DecisionReview).filter(DecisionReview.exception_id == str(exception_id))
                   .order_by(DecisionReview.id.desc()).limit(3).all())
        return {"exception": _exc(exc, payment.currency if payment else None),
                "payment": _payment(payment) if payment else None,
                "settlement": _settlement(settlement) if settlement else None,
                "ai_decisions": [_decision(d) for d in decisions],
                "human_reviews": [_row(r) for r in reviews]}

    def payment_details(self, payment_id: str) -> dict | None:
        payment = self.db.get(Payment, payment_id)
        if not payment:
            return None
        settlement = self.db.query(Settlement).filter(Settlement.payment_id == payment_id).first()
        excs = self.db.query(ExceptionRecord).filter(ExceptionRecord.payment_id == payment_id).all()
        return {"payment": _payment(payment),
                "settlement": _settlement(settlement) if settlement else None,
                "exceptions": [_exc(e, payment.currency) for e in excs]}

    def agent_stats(self) -> dict:
        total = self.db.query(func.count(AgentDecision.id)).scalar() or 0
        overridden = (self.db.query(func.count(AgentDecision.id))
                      .filter(AgentDecision.overridden == "true").scalar() or 0)
        verdicts = {k: v for k, v in self.db.query(DecisionReview.verdict, func.count())
                    .filter(DecisionReview.decision_id.is_not(None))
                    .group_by(DecisionReview.verdict).all()}
        approved, rejected = verdicts.get("approved", 0), verdicts.get("rejected", 0)
        reviewed = approved + rejected
        return {
            "total_decisions": total,
            "by_action": self._counts(AgentDecision.final_action),
            "by_source": self._counts(AgentDecision.source),
            "policy_overrides": overridden,
            "human_review": {"reviewed": reviewed, "approved": approved, "rejected": rejected,
                             "agreement_rate": round(approved / reviewed, 2) if reviewed else None},
        }

    def recent_decisions(self, limit: int) -> list[dict]:
        rows = self.db.query(AgentDecision).order_by(AgentDecision.id.desc()).limit(limit).all()
        return [_decision(d) for d in rows]

    def payments_breakdown(self, group_by: str) -> list[dict]:
        col = {"processor": Payment.processor, "currency": Payment.currency,
               "status": Payment.status, "merchant_id": Payment.merchant_id}[group_by]
        rows = (self.db.query(col, func.count(), func.sum(Payment.amount))
                .group_by(col).order_by(func.count().desc()).all())
        return [{"key": k, "count": c, "total_amount": round(float(t or 0), 2)} for k, c, t in rows]
