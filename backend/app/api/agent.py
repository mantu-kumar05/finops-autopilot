"""Agent endpoints. ONLY `load_case` touches the existing models."""
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy.orm import Session

from app.agents.analyst import analyze
from app.agents.schemas import ExceptionCase
from app.chat.repo import SqlRepo
from app.db.database import get_db
from app.models.agent_decision import AgentDecision
from app.models.decision_review import DecisionReview
from app.models.exception import ExceptionRecord
from app.models.payment import Payment
from app.models.settlement import Settlement
from app.services import metrics
from app.services.events import bus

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
    new_status = exc.status if exc else None
    db.commit()
    log.info("decision exception=%s action=%s source=%s overridden=%s",
             exception_id, decision.action.value, rec.source, decision.overridden)
    metrics.inc("agent_decisions_total", action=decision.action.value, source=rec.source,
                overridden=str(decision.overridden).lower())
    bus.publish("decision", {"exception_id": str(case.exception_id), "action": decision.action.value,
                             "source": rec.source, "overridden": decision.overridden,
                             "status": new_status, "root_cause": rec.root_cause})
    return decision.model_dump(mode="json")


@router.post("/exceptions/{exception_id}/analyze")
def analyze_exception(exception_id: str, db: Session = Depends(get_db)):
    result = run_agent(db, exception_id)
    if result is None:
        raise HTTPException(404, "Exception not found")
    return result


class ReviewIn(BaseModel):
    verdict: Literal["approved", "rejected"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


@router.post("/exceptions/{exception_id}/review")
def review_exception(exception_id: str, body: ReviewIn, db: Session = Depends(get_db)):
    """Human-in-the-loop: a person approves (close it) or rejects (reopen it) the AI's outcome."""
    exc = db.get(ExceptionRecord, exception_id)
    if not exc:
        raise HTTPException(404, "Exception not found")
    if exc.status != "IN_REVIEW":
        raise HTTPException(409, f"Only IN_REVIEW exceptions can be reviewed (this one is {exc.status}).")
    decision = (db.query(AgentDecision).filter(AgentDecision.exception_id == exception_id)
                .order_by(AgentDecision.id.desc()).first())
    decision_id = decision.id if decision else None
    db.add(DecisionReview(decision_id=decision_id, exception_id=exception_id,
                          verdict=body.verdict, note=body.note or None))
    exc.status = "RESOLVED" if body.verdict == "approved" else "OPEN"
    new_status = exc.status
    db.commit()
    metrics.inc("human_reviews_total", verdict=body.verdict)
    bus.publish("review", {"exception_id": exception_id, "verdict": body.verdict, "status": new_status})
    return {"exception_id": exception_id, "verdict": body.verdict, "status": new_status,
            "ai_decision_id": decision_id}


@router.get("/decisions")
def list_decisions(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.query(AgentDecision).order_by(AgentDecision.id.desc()).limit(limit).all()
    return [{c.name: getattr(r, c.name) for c in r.__table__.columns} for r in rows]


@router.get("/stats")
def agent_stats(db: Session = Depends(get_db)):
    return SqlRepo(db).agent_stats()
