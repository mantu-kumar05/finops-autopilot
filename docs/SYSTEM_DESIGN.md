# FinOps Autopilot – System Design

## Goal
Reconcile payments with settlements, detect exceptions, and resolve the safe ones automatically while escalating risky ones to humans, with a full audit trail.

## Architecture
React (Vercel) → FastAPI (Render) → PostgreSQL (Neon)
FastAPI modules: reconciliation service · ML anomaly detector (Isolation Forest) · LLM analyst · policy engine · audit log.

## Agent decision flow
1. Load the exception, payment and settlement into an `ExceptionCase`.
2. **LLM analyst** (Groq or Gemini free tier, or Claude; JSON output; provider auto-detected from the API key) proposes: action, confidence, root cause, explanation.
   On missing key, timeout or invalid JSON (after retries) a **rules fallback** is used.
3. **Policy engine** (deterministic) decides. Auto-resolve only if confidence ≥ 0.85, amount ≤ limit, difference ≤ tolerance, severity MEDIUM or lower, ML says normal, a settlement exists. Otherwise it is downgraded to ESCALATE.
4. The outcome is written to `agent_decisions` (who/why/overridden).

## Key decisions
| Decision | Why |
|---|---|
| LLM recommends, code decides | Money movement must not depend on non-deterministic output |
| Rules fallback | Service stays up if the LLM is down or no key is set |
| Stdlib HTTP client, multi-provider | No SDK lock-in; free Groq/Gemini tiers; easy to mock in tests |
| Truncated or invalid replies rejected | A cut-off JSON never becomes a decision; rules fallback instead |
| Audit table | Explainability and compliance |
| Config via env vars | Same image runs locally, on Render and in CI |

## Background jobs
Long operations (`reconcile-all`, agent over all OPEN exceptions) return `202 + job_id`; the UI polls `GET /jobs/{id}`.
The runner is in-memory and single-process (gunicorn `-w 1`) - fine for one instance; replace with Celery/RQ + Redis to scale out.

## Observability
Structured request logs with request id and latency, `/health` (liveness), `/ready` (DB + analyst mode), `/agent/stats` (decisions by action/source, policy overrides).

## Failure modes
- LLM timeout / bad JSON → retry with backoff, then rules fallback.
- LLM over-confident → policy overrides (tested).
- DB down → `/health` fails, Render restarts the service.

## Scaling notes (next steps)
Replace the in-memory job runner with Celery/RQ; add auth (JWT) and per-role access; add rate limiting on `/agent`.

## Testing
`pytest` covers policy guardrails, fallback, JSON parsing and the "LLM cannot bypass policy" case. `python -m tests.eval_set` scores recommendations on labeled scenarios.
