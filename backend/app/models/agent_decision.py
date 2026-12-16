"""Audit trail: every agent decision is stored so it can be reviewed."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, Float, Integer, String, Text

from app.db.base import Base


class AgentDecision(Base):
    __tablename__ = "agent_decisions"

    id = Column(Integer, primary_key=True, index=True)
    exception_id = Column(String, index=True, nullable=False)
    payment_id = Column(String, nullable=False)
    final_action = Column(String, nullable=False)
    llm_action = Column(String, nullable=False)
    confidence = Column(Float, nullable=False)
    source = Column(String, nullable=False)          # llm | rules
    root_cause = Column(String)
    explanation = Column(Text)
    policy_reasons = Column(JSON)
    overridden = Column(String, nullable=False, default="false")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
