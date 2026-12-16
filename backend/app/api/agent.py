"""Agent endpoints. ONLY `load_case` touches the existing models."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.agents.analyst import analyze
from app.agents.schemas import ExceptionCase
from app.db.database import get_db
from app.models.agent_decision import AgentDecision
from app.models.exception import ExceptionRecord
from app.models.payment import Payment
from app.models.settlement import Settlement

log = logging.getLogger("finops.agent")
router = APIRouter(prefix="/agent", tags=["agent"])


def load_case(db: Session, exception_id: str) -> ExceptionCase | None:
    exc = db.get(ExceptionRecord, exception_id)
    if not exc:
        return None
    pay = db.get(Payment, exc.payment_id)
    st = db.query(Settlement).filter(Settlement.payment_id == exc.payment_id).first()

    expected = exc.expected_amount if exc.expected_amount is not None else (pay.amount if pay else 0)
    received = exc.actual_amount if exc.actual_amount is not None else (st.received_amount if st else None)

    return ExceptionCase(
        exception_id=exc.exception_id,
        payment_id=exc.payment_id,
        exception_type=exc.exception_type,
        severity=exc.severity,
        expected_amount=float(expected),
        received_amount=float(received) if received is not None else None,
        currency=pay.currency if pay else "EUR",
        has_settlement=st is not None,
    )


def run_agent(db: Session, exception_id: str) -> dict | None:
    """Analyze one exception, store the audit row, update status. Returns the decision."""
    case = load_case(db, exception_id)
    if case is None:
        return None
    decision = analyze(case)
    rec = decision.recommendation
    db.add(AgentDecision(
        exception_id=str(case.exception_id), payment_id=case.payment_id,
        final_action=decision.action.value, llm_action=rec.action.value,
        confidence=rec.confidence, source=rec.source, root_cause=rec.root_cause,
        explanation=rec.explanation, policy_reasons=decision.policy_reasons,
        overridden=str(decision.overridden).lower(),
    ))
    exc = db.get(ExceptionRecord, exception_id)
    if exc and exc.status == "OPEN":        # same convention as resolution_agent.py
        exc.status = "RESOLVED" if decision.action.value == "AUTO_RESOLVE" else "IN_REVIEW"
    db.commit()
    log.info("decision exception=%s action=%s source=%s overridden=%s",
             exception_id, decision.action.value, rec.source, decision.overridden)
    return decision.model_dump(mode="json")


@router.post("/exceptions/{exception_id}/analyze")
def analyze_exception(exception_id: str, db: Session = Depends(get_db)):
    result = run_agent(db, exception_id)
    if result is None:
        raise HTTPException(404, "Exception not found")
    return result


@router.get("/decisions")
def list_decisions(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.query(AgentDecision).order_by(AgentDecision.id.desc()).limit(limit).all()
    return [{c.name: getattr(r, c.name) for c in r.__table__.columns} for r in rows]


@router.get("/stats")
def agent_stats(db: Session = Depends(get_db)):
    def counts(col):
        return {k: v for k, v in db.query(col, func.count()).group_by(col).all()}
    total = db.query(func.count(AgentDecision.id)).scalar() or 0
    overridden = db.query(func.count(AgentDecision.id)).filter(AgentDecision.overridden == "true").scalar() or 0
    return {
        "total_decisions": total,
        "by_action": counts(AgentDecision.final_action),
        "by_source": counts(AgentDecision.source),
        "policy_overrides": overridden,
    }
