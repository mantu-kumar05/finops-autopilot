from enum import Enum
from pydantic import BaseModel, Field


class Action(str, Enum):
    AUTO_RESOLVE = "AUTO_RESOLVE"      # safe to close automatically
    ESCALATE = "ESCALATE"              # needs a human
    REQUEST_INFO = "REQUEST_INFO"      # chase the settlement / data source


class ExceptionCase(BaseModel):
    """Plain input to the agent - decoupled from the SQLAlchemy models."""
    exception_id: int | str
    payment_id: str
    exception_type: str                # SETTLEMENT_MISMATCH | MISSING_SETTLEMENT | ...
    severity: str                      # CRITICAL | HIGH | MEDIUM
    expected_amount: float
    received_amount: float | None = None
    currency: str = "EUR"
    anomaly_prediction: int = 1        # ML: -1 anomaly, 1 normal
    anomaly_score: float | None = None
    has_settlement: bool = True

    @property
    def difference(self) -> float:
        return abs(self.expected_amount - (self.received_amount or 0.0))


class Recommendation(BaseModel):
    """What the LLM (or fallback) proposes. Never executed directly."""
    action: Action
    confidence: float = Field(ge=0, le=1)
    root_cause: str
    explanation: str
    source: str = "rules"              # "llm" | "rules"


class Decision(BaseModel):
    """Final outcome after the deterministic policy engine has run."""
    action: Action
    recommendation: Recommendation
    policy_reasons: list[str]
    overridden: bool
