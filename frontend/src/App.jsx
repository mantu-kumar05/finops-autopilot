import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import "./App.css";

// Set VITE_API_URL in Vercel (or frontend/.env) to point at the deployed API.
const API = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const pct = (value) => `${Math.round((Number(value) || 0) * 100)}%`;

const ACTION_LABEL = {
  AUTO_RESOLVE: "Auto-resolve",
  ESCALATE: "Escalate",
  REQUEST_INFO: "Request info",
};

function ActionBadge({ action }) {
  return (
    <span className={`badge action-${String(action).toLowerCase()}`}>
      {ACTION_LABEL[action] || action}
    </span>
  );
}

function SourceBadge({ source }) {
  return (
    <span className={`badge source-${source}`}>
      {source === "llm" ? "AI" : "rules"}
    </span>
  );
}

function AgentCard({ result }) {
  const rec = result.recommendation;

  return (
    <div className="agent-card">
      <div className="agent-card-head">
        <strong>AI analysis</strong>
        <SourceBadge source={rec.source} />
        <span className="muted">confidence {pct(rec.confidence)}</span>
      </div>

      <div className="agent-card-grid">
        <div>
          <span className="muted">Model suggested</span>
          <ActionBadge action={rec.action} />
        </div>
        <div>
          <span className="muted">Final decision (after guardrails)</span>
          <ActionBadge action={result.action} />
        </div>
        <div>
          <span className="muted">Root cause</span>
          <span>{rec.root_cause}</span>
        </div>
      </div>

      <p className="agent-explanation">{rec.explanation}</p>

      {result.overridden && (
        <p className="agent-override">
          Guardrails overrode the model's suggestion.
        </p>
      )}

      <ul className="agent-reasons">
        {(result.policy_reasons || []).map((reason, index) => (
          <li key={index}>{reason}</li>
        ))}
      </ul>
    </div>
  );
}

function App() {
  const [summary, setSummary] = useState(null);
  const [exceptions, setExceptions] = useState([]);
  const [payments, setPayments] = useState([]);
  const [decisions, setDecisions] = useState([]);
  const [stats, setStats] = useState(null);
  const [ready, setReady] = useState(null);
  const [agentResults, setAgentResults] = useState({});
  const [agentBusyId, setAgentBusyId] = useState(null);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const alive = useRef(true);

  const loadAgentData = useCallback(async () => {
    // Optional panels: if the AI endpoints are missing the page still works.
    const [decisionsRes, statsRes, readyRes] = await Promise.allSettled([
      axios.get(`${API}/agent/decisions`, { params: { limit: 20 } }),
      axios.get(`${API}/agent/stats`),
      axios.get(`${API}/ready`),
    ]);

    if (!alive.current) return;
    if (decisionsRes.status === "fulfilled") setDecisions(decisionsRes.value.data);
    if (statsRes.status === "fulfilled") setStats(statsRes.value.data);
    if (readyRes.status === "fulfilled") setReady(readyRes.value.data);
  }, []);

  const loadDashboard = useCallback(async () => {
    try {
      const [summaryRes, exceptionsRes, paymentsRes] = await Promise.all([
        axios.get(`${API}/dashboard/summary`),
        axios.get(`${API}/dashboard/exceptions`),
        axios.get(`${API}/payments`),
      ]);

      if (!alive.current) return;
      setSummary(summaryRes.data);
      setExceptions(exceptionsRes.data);
      setPayments(paymentsRes.data);
      await loadAgentData();
    } catch (error) {
      console.error(error);
      setMessage(`Unable to load dashboard. Is the API running at ${API}?`);
    }
  }, [loadAgentData]);

  useEffect(() => {
    alive.current = true;
    loadDashboard();
    return () => {
      alive.current = false;
    };
  }, [loadDashboard]);

  const resolveException = async (exceptionId) => {
    setLoading(true);
    setMessage("");

    try {
      await axios.post(`${API}/exceptions/${exceptionId}/resolve`);
      setMessage(`${exceptionId} sent for resolution.`);
      await loadDashboard();
    } catch (error) {
      console.error(error);
      setMessage(`Failed to resolve ${exceptionId}.`);
    } finally {
      setLoading(false);
    }
  };

  const analyzeWithAgent = async (exceptionId) => {
    setAgentBusyId(exceptionId);
    setMessage("");

    try {
      const response = await axios.post(
        `${API}/agent/exceptions/${exceptionId}/analyze`,
        null,
        { timeout: 60000 }
      );

      setAgentResults((previous) => ({
        ...previous,
        [exceptionId]: response.data,
      }));
      await loadDashboard();
    } catch (error) {
      console.error(error);
      setMessage(`AI analysis failed for ${exceptionId}.`);
    } finally {
      setAgentBusyId(null);
    }
  };

  const waitForJob = async (jobId) => {
    for (let attempt = 0; attempt < 120; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      if (!alive.current) return null;

      const { data } = await axios.get(`${API}/jobs/${jobId}`);
      if (data.status === "done" || data.status === "failed") return data;
    }
    return null;
  };

  const runAgentOnAllOpen = async () => {
    setLoading(true);
    setMessage("");

    try {
      const { data } = await axios.post(`${API}/jobs/agent-analyze-open`);
      setMessage("AI agent is working through the open exceptions...");
      const job = await waitForJob(data.job_id);

      if (job && job.status === "done") {
        const result = job.result || {};
        setMessage(
          `AI agent finished: ${result.processed ?? 0} exceptions analysed, ${result.failed ?? 0} failed.`
        );
      } else if (job) {
        setMessage(`AI agent job failed: ${job.error}`);
      } else {
        setMessage("AI agent is still running. Refresh in a moment.");
      }

      await loadDashboard();
    } catch (error) {
      console.error(error);
      setMessage("Could not start the AI agent.");
    } finally {
      setLoading(false);
    }
  };

  const reconcileAll = async () => {
    setLoading(true);
    setMessage("");

    try {
      await axios.post(`${API}/reconcile-all`, null, { timeout: 120000 });
      setMessage("All payments reconciled successfully.");
      await loadDashboard();
    } catch (error) {
      console.error(error);
      setMessage("Bulk reconciliation failed.");
    } finally {
      setLoading(false);
    }
  };

  const runAnomalyDetection = async () => {
    setLoading(true);
    setMessage("");

    try {
      const response = await axios.get(`${API}/ml/anomalies`);
      const anomalies = response.data.results || [];
      const count = anomalies.filter((item) => item.prediction === -1).length;

      setMessage(`ML scan completed. ${count} anomalies detected.`);
    } catch (error) {
      console.error(error);
      setMessage("ML anomaly detection failed.");
    } finally {
      setLoading(false);
    }
  };

  if (!summary) {
    return (
      <div className="app">
        <h1>FinOps Autopilot</h1>
        {message ? (
          <p className="error">{message}</p>
        ) : (
          <p>
            Loading dashboard... (a free-tier server can take up to a minute
            to wake up)
          </p>
        )}
      </div>
    );
  }

  const aiOn = ready && ready.analyst_mode === "llm";

  return (
    <div className="app">
      <header>
        <h1>FinOps Autopilot</h1>
        <p>Agentic Financial Reconciliation Platform</p>
        <span className="system-status">● System Operational</span>
        {ready && (
          <span className={`ai-chip ${aiOn ? "on" : "off"}`}>
            {aiOn
              ? `AI analyst: ${ready.llm_provider}`
              : "Rules mode (no AI key set)"}
          </span>
        )}
      </header>

      {message && <div className="message">{message}</div>}

      {/* SUMMARY */}

      <section className="cards">
        <div className="card">
          <h3>Total Payments</h3>
          <strong>{summary.total_payments}</strong>
        </div>

        <div className="card">
          <h3>Settlements</h3>
          <strong>{summary.settlements}</strong>
        </div>

        <div className="card">
          <h3>Exceptions</h3>
          <strong>{summary.exceptions}</strong>
        </div>

        <div className="card danger">
          <h3>Open Exceptions</h3>
          <strong>{summary.open_exceptions}</strong>
        </div>
      </section>

      {/* EXCEPTION OVERVIEW */}

      <section className="overview">
        <h2>Exception Overview</h2>

        <div className="overview-grid">
          <div>
            <span>Critical</span>
            <strong>{summary.critical}</strong>
          </div>

          <div>
            <span>High</span>
            <strong>{summary.high}</strong>
          </div>

          <div>
            <span>Medium</span>
            <strong>{summary.medium}</strong>
          </div>

          <div>
            <span>In Review</span>
            <strong>{summary.in_review}</strong>
          </div>
        </div>
      </section>

      {/* AUTOMATION */}

      <section className="actions">
        <h2>Automation Controls</h2>

        <button onClick={reconcileAll} disabled={loading}>
          {loading ? "Processing..." : "Run Reconciliation"}
        </button>

        <button onClick={runAnomalyDetection} disabled={loading}>
          Run ML Anomaly Detection
        </button>

        <button onClick={runAgentOnAllOpen} disabled={loading}>
          Run AI Agent on All Open
        </button>

        <button onClick={loadDashboard} disabled={loading}>
          Refresh Dashboard
        </button>
      </section>

      {/* EXCEPTIONS */}

      <section className="exceptions">
        <div className="section-header">
          <div>
            <h2>Exception Management</h2>
            <p>Review and resolve detected financial exceptions.</p>
          </div>

          <span className="live">LIVE</span>
        </div>

        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Exception ID</th>
                <th>Payment</th>
                <th>Type</th>
                <th>Severity</th>
                <th>Difference</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>

            <tbody>
              {exceptions.map((exception) => {
                const result = agentResults[exception.exception_id];
                const busy = agentBusyId === exception.exception_id;

                return (
                  <Fragment key={exception.exception_id}>
                    <tr>
                      <td>{exception.exception_id}</td>
                      <td>{exception.payment_id}</td>
                      <td>{exception.exception_type}</td>

                      <td>
                        <span
                          className={`severity ${exception.severity.toLowerCase()}`}
                        >
                          {exception.severity}
                        </span>
                      </td>

                      <td>
                        {exception.difference !== null
                          ? exception.difference
                          : "-"}
                      </td>

                      <td>{exception.status}</td>

                      <td className="row-actions">
                        {exception.status === "OPEN" ? (
                          <>
                            <button
                              className="agent-btn"
                              onClick={() =>
                                analyzeWithAgent(exception.exception_id)
                              }
                              disabled={loading || agentBusyId !== null}
                            >
                              {busy ? "Analysing..." : "AI Agent"}
                            </button>

                            <button
                              className="resolve-btn"
                              onClick={() =>
                                resolveException(exception.exception_id)
                              }
                              disabled={loading || agentBusyId !== null}
                            >
                              Resolve
                            </button>
                          </>
                        ) : exception.status === "RESOLVED" ? (
                          <span className="resolved">✓ Resolved</span>
                        ) : (
                          <span className="in-review">In review</span>
                        )}
                      </td>
                    </tr>

                    {result && (
                      <tr className="agent-row">
                        <td colSpan={7}>
                          <AgentCard result={result} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* AI DECISION HISTORY */}

      <section className="history">
        <div className="section-header">
          <div>
            <h2>AI Decision History</h2>
            <p>
              Every decision is stored with the reason it was made, and whether
              the guardrails changed it.
            </p>
          </div>
        </div>

        {stats && (
          <div className="stats-row">
            <div>
              <span>Decisions</span>
              <strong>{stats.total_decisions}</strong>
            </div>
            <div>
              <span>By AI</span>
              <strong>{(stats.by_source && stats.by_source.llm) || 0}</strong>
            </div>
            <div>
              <span>By rules</span>
              <strong>{(stats.by_source && stats.by_source.rules) || 0}</strong>
            </div>
            <div>
              <span>Guardrail overrides</span>
              <strong>{stats.policy_overrides}</strong>
            </div>
          </div>
        )}

        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Exception</th>
                <th>Model suggested</th>
                <th>Final</th>
                <th>Confidence</th>
                <th>Source</th>
                <th>Why</th>
              </tr>
            </thead>

            <tbody>
              {decisions.length === 0 && (
                <tr>
                  <td colSpan={7} className="muted">
                    No AI decisions yet. Click "AI Agent" on an open exception.
                  </td>
                </tr>
              )}

              {decisions.map((decision) => (
                <tr key={decision.id}>
                  <td>
                    {decision.created_at
                      ? new Date(decision.created_at).toLocaleString()
                      : "-"}
                  </td>
                  <td>{decision.exception_id}</td>
                  <td>
                    <ActionBadge action={decision.llm_action} />
                  </td>
                  <td>
                    <ActionBadge action={decision.final_action} />
                    {decision.overridden === "true" && (
                      <span className="override-mark" title="Changed by guardrails">
                        {" "}overridden
                      </span>
                    )}
                  </td>
                  <td>{pct(decision.confidence)}</td>
                  <td>
                    <SourceBadge source={decision.source} />
                  </td>
                  <td>
                    <div>{decision.root_cause}</div>
                    <div className="muted">{decision.explanation}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* PAYMENTS */}

      <section className="payments">
        <div className="section-header">
          <div>
            <h2>Payment Operations</h2>
            <p>Monitor processed financial transactions.</p>
          </div>
        </div>

        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Payment ID</th>
                <th>Customer</th>
                <th>Merchant</th>
                <th>Amount</th>
                <th>Currency</th>
                <th>Status</th>
                <th>Processor</th>
              </tr>
            </thead>

            <tbody>
              {payments.map((payment) => (
                <tr key={payment.payment_id}>
                  <td>{payment.payment_id}</td>
                  <td>{payment.customer_id}</td>
                  <td>{payment.merchant_id}</td>
                  <td>{payment.amount.toFixed(2)}</td>
                  <td>{payment.currency}</td>
                  <td>{payment.status}</td>
                  <td>{payment.processor}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <footer>FinOps Autopilot · Automated Financial Operations</footer>
    </div>
  );
}

export default App;
