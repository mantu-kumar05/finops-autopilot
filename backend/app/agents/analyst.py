from app.agents.llm_client import recommend
from app.agents.policy import apply_policy
from app.agents.schemas import Decision, ExceptionCase


def analyze(case: ExceptionCase, call=None) -> Decision:
    rec = recommend(case, call) if call else recommend(case)
    return apply_policy(case, rec)
