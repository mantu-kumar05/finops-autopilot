"""Human-in-the-loop: a person approves or rejects what the AI agent decided."""
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Integer, String, Text

from app.db.base import Base


class DecisionReview(Base):
    __tablename__ = "decision_reviews"

    id = Column(Integer, primary_key=True, index=True)
    decision_id = Column(Integer, index=True, nullable=True)      # agent_decisions.id (empty if no AI decision existed)
    exception_id = Column(String, index=True, nullable=False)
    verdict = Column(String(10), nullable=False)                  # approved | rejected
    note = Column(Text)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
