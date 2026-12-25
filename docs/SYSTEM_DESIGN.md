# FinOps Autopilot – System Design

## 1. Problem
Payment teams reconcile what customers paid against what processors settled. Differences ("exceptions") pile up, and most are small and boring while a few are risky. The system finds exceptions, lets an AI analyst propose what to do, **decides with deterministic guardrails**, keeps a full audit trail, and puts a human in the loop for anything risky.

**Non-goals:** moving real money, multi-tenant auth, horizontal scale (see section 9).

## 2. Architecture

```mermaid
flowchart LR
  UI["React dashboard<br/>(Vercel)"] -->|REST| API
  UI -->|"POST /chat (SSE stream)"| API
  UI -->|"GET /events/stream (SSE)"| API
  subgraph API["FastAPI (Render, 1 worker)"]
    REC[Reconciliation service]
    ML[Anomaly detector<br/>Isolation Forest]
    AGENT[LLM analyst] --> POL[Policy engine<br/>deterministic]
    CHAT[Chat engine<br/>tool-calling loop] --> TOOLS[Read-only tools]
    BUS[(Event bus)]
    JOBS[Job runner]
  end
  API --> DB[(PostgreSQL / Neon)]
  AGENT -->|free tier| LLM[[Groq or Gemini]]
  CHAT --> LLM
  POL --> DB
  AGENT --> BUS
  JOBS --> BUS
```

| Layer | Choice | Why |
|---|---|---|
| UI | React + Vite | Static hosting, fast iteration |
| API | FastAPI | Typed request models, OpenAPI docs for free |
| Data | PostgreSQL | Transactions, constraints, `GROUP BY` analytics |
| LLM | Groq (free) or Gemini (free), plain HTTPS | No SDK lock-in, easy to fake in tests |
| Realtime | Server-Sent Events | One-way push over plain HTTP; works through proxies; browser reconnects by itself |

## 3. Exception decision flow (agent)
1. Load the exception, payment and settlement into an `ExceptionCase` (decoupled from the ORM).
2. **LLM analyst** returns JSON: action, confidence, root cause, explanation. On a missing key, timeout, truncated or invalid JSON the call is retried, then a **rules fallback** answers.
3. **Policy engine** decides. `AUTO_RESOLVE` needs *all* of: confidence ≥ 0.85, amount ≤ 5000 and difference ≤ 50 (both in US-dollar equivalent, so a rupee payment is judged fairly; an unknown currency goes to a human), severity MEDIUM, ML says normal, a settlement exists. Otherwise it becomes `ESCALATE`.
4. The result is written to `agent_decisions` (what the model said, what was decided, why, whether the guardrails overrode it) and published on the event bus.
5. Anything `IN_REVIEW` waits for a person: **Approve** closes it, **Reject** reopens it. Every verdict is stored in `decision_reviews`. The dashboard shows the *human agreement rate*, a real quality metric for the AI.

## 4. Chat assistant ("FinOps Copilot")
A user asks in plain English; the model answers **from live data**.

```
browser ──POST /chat──▶ rate limit ─▶ chat engine ─▶ LLM (tools offered)
   ▲                                      │  tool call?
   │ SSE: tool_call, tool_result, token…  ▼
   └──────────────────────────────  execute_tool ─▶ read-only repository ─▶ SQL
```

Safety by design:
- **No SQL from the model.** It can only call 8 named tools with enum-validated, size-capped arguments (`limit` ≤ 20). Tools are read-only, so the assistant cannot change a record, and says so.
- **Grounding check.** Every record ID (`EXC_…`, `PAY_…`) in the answer must appear in the tool results of that turn. Otherwise the UI shows a warning instead of silently trusting the model.
- **Prompt-injection hygiene.** Clients can only send `user`/`assistant` turns (no `system`/`tool`). History is capped. Tool output is labelled as data in the system prompt.
- **Bounded loop.** At most 4 tool rounds and 4 calls per round; the last round offers no tools so a final answer is forced.
- **Graceful degradation.** Model error → one retry → a built-in rules assistant answers the common questions from the same tools (so chat still works with no API key). The UI is told when this happens.
- **Cost control.** Free tier only, per-IP rate limit (20 messages/min), message and history size caps.
- **Streaming.** Groq tokens are streamed as they arrive; partial text is discarded (`reset` event) if a stream fails halfway.

## 5. Real-time updates
`EventBus` (in-process pub/sub) → `GET /events/stream` (SSE). Publishers: agent decisions, human reviews, background-job status. Properties:
- Each subscriber has a **bounded queue**; a slow tab drops its oldest events instead of blocking the publisher.
- A 100-event ring buffer + `Last-Event-ID` lets a reconnecting browser catch up.
- 15 s keep-alive comments keep proxies from closing the connection; streams recycle every 10 minutes; at most 100 concurrent streams.
- The dashboard debounces refreshes (a batch of 20 decisions triggers one reload).

## 6. Background jobs
`reconcile-all` and "run the agent on every open exception" return `202 + job_id`; the UI polls `/jobs/{id}` and also sees progress on the live feed. The runner is a small in-memory thread pool.

## 7. Observability
- Access log with request id (accepted from the client or generated) and latency.
- `/metrics` (Prometheus text): request count and latency per route template, chat answers (mode, grounded), tool calls, LLM errors, agent decisions (action, source, overridden), human reviews.
- `/health` (liveness), `/ready` (database, analyst mode, chat mode, live clients).
- The request middleware is plain ASGI so streaming responses are never buffered.

## 8. Key decisions
| Decision | Why |
|---|---|
| LLM recommends, code decides | Money-related actions must not depend on non-deterministic output |
| Rules fallback everywhere | The product keeps working when the LLM is down or no key is set |
| Read-only tools, no text-to-SQL | Removes SQL injection and data-modification risk from the model |
| Audit table + human review table | Explainability; measure how often people agree with the AI |
| SSE instead of WebSockets | Server→client only; simpler, proxy-friendly, auto-reconnect |
| New tables only, no migrations needed | `create_all` adds `decision_reviews`; existing data is untouched |
| Free providers first | No cost to run or demo |

## 9. Limits and how to scale
| Today | Next step |
|---|---|
| Job runner, event bus and rate limiter are in memory, so run **one** worker | Redis (pub/sub + rate limit) and a queue (Celery/RQ) for several instances |
| No user login; CORS limits browsers only | JWT auth, roles (viewer / reviewer), per-user rate limits |
| `create_all` for schema | Alembic migrations |
| Chat answers are checked for IDs, not for every number | Numeric claim checking, evaluation set for chat quality |
| Free hosting sleeps when idle (first request ~30-60 s) | Paid always-on instance |

## 10. Testing
- `pytest` (about 85 tests): policy guardrails and LLM bypass attempts, parser and fallback, tool validation, chat loop (retry, fallback, step cap, injection attempts, grounding), provider adapters against a fake streaming server, event bus, SSE framing, rate limiter, metrics, ASGI middleware, demo-data scenarios, and the SQL repository on SQLite.
- `node frontend/tests_js/sse.test.mjs`: the SSE parser used by the chat UI.
- `python -m tests.eval_set`: scores agent recommendations on labelled scenarios.
- CI (GitHub Actions) runs all of the above plus the frontend build.
