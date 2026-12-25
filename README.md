# FinOps Autopilot

**Agentic Financial Reconciliation & Exception Resolution Platform**

**Live demo:** https://finops-autopilot-pi.vercel.app

> The backend runs on a free Render instance that sleeps when idle, so the first load can take up to 50 seconds. The demo uses synthetic data.

![FinOps Autopilot overview](docs/dashboard-overview.png)

FinOps Autopilot is an intelligent financial operations platform that automates payment reconciliation, detects settlement exceptions, identifies anomalous transactions using machine learning, and assists with exception resolution.

## 🚀 Features

- Payment reconciliation and settlement matching
- Missing settlement and settlement mismatch detection
- Exception severity classification (CRITICAL / HIGH / MEDIUM)
- Bulk reconciliation
- ML-based anomaly detection
- Agent-assisted exception resolution
- **AI analyst** (free Groq/Gemini) proposes an action; **deterministic guardrails decide**; every decision is audited
- **FinOps Copilot**: a chat assistant that answers from live data using read-only tools, streams its steps, and checks its own answers
- **Human-in-the-loop** approve/reject with a measured human-AI agreement rate
- **Live activity feed** (Server-Sent Events) for decisions, reviews and background jobs
- Metrics endpoint, request ids, rate limiting, CI
- Real-time operational dashboard with automated refresh
- Exception management and Payment Operations monitoring
- PostgreSQL persistence

## 🏗️ System Architecture

```
┌──────────────────────────┐
│     React Dashboard      │
│      Vite + Axios        │
│     localhost:5173       │
└────────────┬─────────────┘
             │
             ▼
┌──────────────────────────┐
│         FastAPI          │
│       Backend API        │
│     localhost:8000       │
└────────────┬─────────────┘
             │
      ┌──────┼───────────────┐
      │      │               │
      ▼      ▼               ▼
┌──────────┐ ┌─────────────┐ ┌─────────────────┐
│Reconcil- │ │ML Detection │ │Resolution Agent │
│iation    │ │Scikit-learn │ │Workflow         │
│Service   │ │             │ │                 │
└────┬─────┘ └──────┬──────┘ └────────┬────────┘
     │              │                 │
     └──────────────┼─────────────────┘
                    │
                    ▼
         ┌──────────────────────┐
         │      PostgreSQL      │
         │       finops DB      │
         └──────────────────────┘
```

> Full design write-up with diagrams, safety decisions and scaling limits: **[docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md)**

## 🤖 AI features

| Feature | How it works |
|---|---|
| AI analyst | Groq/Gemini returns action + confidence + reason as JSON; invalid or truncated output is rejected and a rules fallback is used |
| Guardrails | `AUTO_RESOLVE` only if confidence, amount, difference, severity, ML score and settlement checks all pass. The model can never bypass them (tested) |
| Copilot chat | `POST /chat` streams tool calls, results and the answer. 8 read-only tools, no SQL from the model, a hard step limit, an ID grounding check, and a rules fallback when the model is down |
| Human review | `POST /agent/exceptions/{id}/review` approves (closes) or rejects (reopens). Stats show how often humans agree with the AI |
| Live feed | `GET /events/stream` pushes decisions, reviews and job status to the dashboard |

Try asking the Copilot: *"Which critical exceptions are still open?"*, *"Why was EXC_PAY_000016 escalated?"*, *"How is the AI agent doing?"*

## 🔄 How It Works

```
Payment Data
     │
     ▼
Payment Reconciliation
     │
     ├──────── Match ──────────────► Successful
     │
     └──────── Mismatch / Missing
                    │
                    ▼
            Exception Detection
                    │
                    ▼
           Severity Classification
                    │
                    ▼
            ML Anomaly Detection
                    │
                    ▼
              Resolution Agent
                    │
                    ▼
             Dashboard Update
```

## 🧠 Core Components

### Payment Reconciliation
Compares payment records against settlement records and identifies whether transactions are successfully reconciled.

### Exception Detection
Detects financial exceptions including:
- Missing settlements
- Settlement mismatches
- Amount differences
- High-value discrepancies

### Severity Classification
Exceptions are automatically classified as `CRITICAL`, `HIGH` or `MEDIUM`.

### ML Anomaly Detection
Uses Scikit-learn to identify unusual payment activity based on transaction and settlement-related features. The ML service produces an anomaly score and a prediction for each payment (`-1` = anomaly, `1` = normal).

### Resolution Agent
Processes detected exceptions and updates their operational status. Users can trigger exception resolution directly from the dashboard.

## 📊 Demo Data

`python -m data.generate_data` creates 20 payments. For a richer demo run `python -m data.seed_demo --reset`: it grows the set to 60 payments with settlements that cover every agent path (exact matches, small fee differences the AI may auto-resolve, large-ticket payments that guardrails must block, HIGH/CRITICAL mismatches, missing settlements). Then click **Run Reconciliation** and **Run AI Agent on All Open**.

Original small data set for reference:

| Metric | Value |
|---|---|
| Payments | 20 |
| Settlements | 1 |
| Exceptions | 20 |
| Settlement Mismatch | PAY_000001 |
| Missing Settlements | 19 |

Example exception:

| Field | Value |
|---|---|
| Payment ID | PAY_000001 |
| Expected Amount | 3710.34 EUR |
| Received Amount | 3690.34 EUR |
| Difference | 20.00 EUR |
| Exception Type | SETTLEMENT_MISMATCH |
| Severity | HIGH |

## 🛠️ Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, Axios, hand-made SVG charts, light and dark theme |
| Backend | FastAPI (Python), Server-Sent Events for live updates |
| AI | Groq or Gemini (free tier) through a small stdlib client, with a rules fallback |
| ORM and database | SQLAlchemy 2, PostgreSQL (Psycopg2) |
| Machine learning | Scikit-learn (anomaly detection) |
| Quality | pytest (100+ tests), GitHub Actions CI, Prometheus metrics |
| Deployment | Docker, Render (API), Vercel (dashboard), Neon (PostgreSQL) |

## 📁 Project Structure

```text
finops-autopilot/
├── backend/
│   ├── app/
│   │   ├── agents/      analyst.py, policy.py (guardrails), llm_client.py, resolution_agent.py
│   │   ├── chat/        Copilot: engine, tools, grounding check, SSE streaming, rules fallback
│   │   ├── api/         dashboard, reconciliation, agent, chat, events, jobs, ops
│   │   ├── core/        config, currency (USD-equivalent limits), logging
│   │   ├── db/          base, database, init_db
│   │   ├── ml/          anomaly_detector.py
│   │   ├── models/      payment, settlement, exception, agent_decision, decision_review ...
│   │   ├── services/    reconciliation, jobs, events, metrics, ratelimit, demo_scenarios
│   │   └── main.py
│   ├── data/            generate_data.py, seed_demo.py
│   ├── tests/           agent, guardrails, chat, jobs, rate limits, data layer
│   ├── Dockerfile
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── views/       Overview, Exceptions, Payments, Agent, CaseDrawer
│   │   ├── ui/          charts, icons, formatting, shared parts
│   │   ├── App.jsx, Chat.jsx, live.js, sse.js
│   │   └── App.css
│   ├── tests_js/
│   └── package.json
├── docs/                SYSTEM_DESIGN.md and screenshots
├── .github/workflows/   CI
├── docker-compose.yml
├── render.yaml
└── README.md
```

## ⚙️ Backend Setup

**Prerequisites:** Python 3.13, Node.js, and PostgreSQL.

1. Create the database:

```
createdb finops
```

2. Create a virtual environment and install dependencies:

```
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

3. Configure your environment:

```
copy .env.example .env
```

Open `.env` and set `DATABASE_URL` to your PostgreSQL credentials.

4. Create the tables and load the synthetic data:

```
python -m app.db.init_db
python -m data.generate_data
```

5. (Optional, free AI) put one key in `.env`: `GROQ_API_KEY=...` from https://console.groq.com/keys. Without a key everything still works in rules mode.

6. Start the API:

```
uvicorn app.main:app --reload
```

- Backend: http://127.0.0.1:8000
- API docs: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

## 💻 Frontend Setup

Open a second terminal:

```
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:5173

## 🔌 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Checks database connectivity |
| GET | `/dashboard/summary` | Payment, settlement, exception and status statistics |
| GET | `/dashboard/exceptions` | Detected financial exceptions |
| GET | `/payments` | Processed payment records for the Payment Operations dashboard |
| POST | `/reconcile/{payment_id}` | Reconciles one payment against its settlement |
| POST | `/reconcile-all` | Runs reconciliation across all payments |
| GET | `/ml/anomalies` | Runs anomaly detection against payment data |
| POST | `/exceptions/{exception_id}/resolve` | Processes an exception through the Resolution Agent |
| POST | `/agent/exceptions/{id}/analyze` | AI analyst + guardrails for one exception (audited) |
| POST | `/agent/exceptions/{id}/review` | Human approves or rejects an `IN_REVIEW` exception |
| GET | `/agent/decisions`, `/agent/stats` | Audit trail and statistics (incl. human agreement rate) |
| POST | `/chat` | Copilot chat, streamed as Server-Sent Events |
| GET | `/events/stream` | Live events (decisions, reviews, jobs), Server-Sent Events |
| POST | `/jobs/reconcile-all`, `/jobs/agent-analyze-open` | Background jobs (poll `GET /jobs/{id}`) |
| GET | `/ready`, `/metrics` | Readiness (DB, analyst and chat mode) and Prometheus metrics |

## 📈 Dashboard

The React dashboard has four pages (Overview, Exceptions, Payments, AI agent), light and dark mode, and a phone layout.

![Overview in light mode](docs/dashboard-overview.png)

**Exception details.** Every exception opens a panel with the amounts, the payment, the AI's reasoning, the guardrail reason and the progress from detection to human review. Here the guardrail compares the amount in US-dollar equivalent, so a pound or rupee payment is judged fairly.

![Exception details](docs/exception-details.png)

**FinOps Copilot.** A live chat assistant that answers from the real data through read-only tools. Each answer shows which tool it used and is checked against the data before it is shown.

![FinOps Copilot](docs/copilot-chat.png)

**Dark mode.**

![Overview in dark mode](docs/dashboard-dark.png)

What the dashboard shows:

- Payments reconciled, with matched, resolved, in-review and open counts
- Payment volume per day, exceptions by severity, AI decisions by action
- Human agreement: how often reviewers approve the AI outcome
- Live activity feed (decisions, reviews and background jobs appear as they happen)
- Approve or reject each AI decision, run reconciliation, the ML scan and the AI agent

## 🧪 Example ML Output

```json
{
  "payment_id": "PAY_000019",
  "amount": 566.65,
  "settlement_difference": 0,
  "has_settlement": 0,
  "anomaly_score": 0.434,
  "prediction": -1
}
```

| Prediction | Meaning |
|---|---|
| -1 | Anomaly |
| 1 | Normal |

## 📌 Project Status

**Feature complete for a portfolio-grade MVP**

- [x] PostgreSQL database and SQLAlchemy models
- [x] Synthetic financial data
- [x] Payment reconciliation and settlement matching
- [x] Exception detection and severity classification
- [x] Bulk reconciliation
- [x] ML anomaly detection
- [x] Resolution Agent
- [x] FastAPI APIs
- [x] React dashboard with exception management and Payment Operations
- [x] Automated dashboard refresh
- [x] AI analyst with deterministic guardrails and audit trail
- [x] Copilot chat with tool calling, streaming and grounding check
- [x] Human review workflow and live activity feed
- [x] Metrics, rate limiting, CI, Docker, deployment config

## 🎯 Purpose

FinOps Autopilot is designed as an internal financial operations platform for teams that need to monitor payments, reconcile payment and settlement records, identify missing settlements and mismatches, detect anomalous activity, prioritize exceptions, and automate exception handling from a central dashboard.

## 🔐 Development Note

This project uses synthetic financial data and is intended for demonstration, development and portfolio purposes. It is not intended for processing real production financial transactions without additional security, compliance, authentication, authorization, monitoring and infrastructure controls.

## 📄 License

This project is intended for educational, demonstration and portfolio use.