import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios from "axios";
import Chat from "./Chat";
import { useLiveEvents } from "./live";
import { countByDay } from "./ui/format";
import Icon from "./ui/icons";
import { Button } from "./ui/parts";
import Agent from "./views/Agent";
import CaseDrawer from "./views/CaseDrawer";
import Exceptions from "./views/Exceptions";
import Overview from "./views/Overview";
import Payments from "./views/Payments";
import "./App.css";

// Set VITE_API_URL in Vercel (or frontend/.env) to point at the deployed API.
const API = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const VIEWS = {
  overview: { label: "Overview", icon: "overview", title: "Overview", sub: "How reconciliation and the AI agent are doing right now." },
  exceptions: { label: "Exceptions", icon: "exceptions", title: "Exceptions", sub: "Payments whose settlement does not match. Open one to see why." },
  payments: { label: "Payments", icon: "payments", title: "Payments", sub: "Every payment the platform has processed." },
  agent: { label: "AI agent", icon: "agent", title: "AI agent", sub: "What the agent decided, why, and whether people agreed." },
};

function readView() {
  const key = (window.location.hash || "").replace(/^#\/?/, "");
  return VIEWS[key] ? key : "overview";
}

function useTheme() {
  const [theme, setTheme] = useState(() => {
    try {
      const saved = window.localStorage.getItem("finops-theme");
      if (saved === "light" || saved === "dark") return saved;
    } catch {
      /* storage can be blocked; fall back to the system setting */
    }
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem("finops-theme", theme);
    } catch {
      /* ignore */
    }
  }, [theme]);

  return [theme, () => setTheme((t) => (t === "dark" ? "light" : "dark"))];
}

function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M4 7h10M4 12h16M4 17h10" />
          <path d="m17 5 3 2-3 2" />
        </svg>
      </span>
      <span className="brand-text">
        <strong>FinOps Autopilot</strong>
        <small>Reconciliation</small>
      </span>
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
  const [agentBusyId, setAgentBusyId] = useState(null);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [caseId, setCaseId] = useState(null);
  const [view, setView] = useState(readView);
  const [theme, toggleTheme] = useTheme();
  const alive = useRef(true);
  const refreshTimer = useRef(null);

  useEffect(() => {
    const onHash = () => setView(readView());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const goto = useCallback((key) => {
    window.location.hash = `/${key}`;
    setView(key);
    setCaseId(null);
    window.scrollTo?.({ top: 0 });
  }, []);

  const loadAgentData = useCallback(async () => {
    // Optional panels: if the AI endpoints are missing the page still works.
    const [decisionsRes, statsRes, readyRes] = await Promise.allSettled([
      axios.get(`${API}/agent/decisions`, { params: { limit: 200 } }),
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
      setMessage(`Unable to load the dashboard. Is the API running at ${API}?`);
    }
  }, [loadAgentData]);

  useEffect(() => {
    alive.current = true;
    loadDashboard();
    return () => {
      alive.current = false;
      clearTimeout(refreshTimer.current);
    };
  }, [loadDashboard]);

  // Live updates: when the server pushes an event, refresh shortly after
  // (debounced, so a batch of 20 decisions causes one refresh, not 20).
  const handleLive = useCallback(() => {
    clearTimeout(refreshTimer.current);
    refreshTimer.current = setTimeout(() => {
      if (alive.current) loadDashboard();
    }, 800);
  }, [loadDashboard]);

  const { items: liveItems, connected: liveConnected } = useLiveEvents(`${API}/events/stream`, handleLive);

  const reviewException = async (exceptionId, verdict) => {
    setLoading(true);
    setMessage("");

    try {
      await axios.post(`${API}/agent/exceptions/${exceptionId}/review`, { verdict });
      setMessage(
        verdict === "approved"
          ? `${exceptionId} approved and closed.`
          : `${exceptionId} rejected and sent back to Open.`
      );
      await loadDashboard();
    } catch (error) {
      console.error(error);
      const detail = error.response?.data?.detail;
      setMessage(typeof detail === "string" ? detail : `Could not review ${exceptionId}.`);
    } finally {
      setLoading(false);
    }
  };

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
      await axios.post(`${API}/agent/exceptions/${exceptionId}/analyze`, null, { timeout: 60000 });
      await loadDashboard();
      setCaseId(exceptionId); // show the result straight away
    } catch (error) {
      console.error(error);
      setMessage(`AI analysis failed for ${exceptionId}.`);
    } finally {
      setAgentBusyId(null);
    }
  };

  const waitForJob = async (jobId) => {
    // Free-tier AI calls are paced (about 2 to 7 seconds each), so a full batch can take
    // several minutes. Poll for up to 15 minutes and show how long it has been running.
    for (let attempt = 0; attempt < 450; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      if (!alive.current) return null;

      const { data } = await axios.get(`${API}/jobs/${jobId}`);
      if (data.status === "done" || data.status === "failed") return data;
      if (attempt % 5 === 4) {
        setMessage(`AI agent is working through the open exceptions... ${(attempt + 1) * 2}s (watch Live activity)`);
      }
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
        setMessage(`AI agent finished: ${result.processed ?? 0} exceptions analysed, ${result.failed ?? 0} failed.`);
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

  // Join the three lists once, so every view can show currency and the latest AI decision.
  const paymentById = useMemo(() => new Map(payments.map((p) => [p.payment_id, p])), [payments]);
  const latestDecision = useMemo(() => {
    const map = new Map();
    decisions.forEach((d) => {
      if (!map.has(d.exception_id)) map.set(d.exception_id, d); // list is newest first
    });
    return map;
  }, [decisions]);
  const enriched = useMemo(
    () =>
      exceptions.map((e) => ({
        ...e,
        currency: paymentById.get(e.payment_id)?.currency,
        decision: latestDecision.get(e.exception_id) || null,
      })),
    [exceptions, paymentById, latestDecision]
  );
  const daily = useMemo(() => countByDay(payments, "created_at", 14), [payments]);

  if (!summary) {
    return (
      <div className="boot">
        <Brand />
        {message ? (
          <p className="boot-error">{message}</p>
        ) : (
          <p>Loading the dashboard. A free-tier server can take up to a minute to wake up.</p>
        )}
      </div>
    );
  }

  const aiOn = ready && ready.analyst_mode === "llm";
  const attention = (summary.open_exceptions || 0) + (summary.in_review || 0);
  const meta = VIEWS[view];
  const busy = { loading, agentBusyId };
  const actions = { analyze: analyzeWithAgent, resolve: resolveException, review: reviewException };
  const data = { summary, exceptions: enriched, payments, decisions, stats, ready, liveItems, liveConnected, daily };
  const openCase = enriched.find((e) => e.exception_id === caseId) || null;

  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <nav aria-label="Main">
          {Object.entries(VIEWS).map(([key, item]) => (
            <button
              key={key}
              type="button"
              className={view === key ? "nav-item active" : "nav-item"}
              aria-current={view === key ? "page" : undefined}
              onClick={() => goto(key)}
            >
              <Icon name={item.icon} size={18} />
              <span>{item.label}</span>
              {key === "exceptions" && attention > 0 && <b className="nav-badge">{attention}</b>}
            </button>
          ))}
        </nav>

        <div className="side-foot">
          <div className="side-status">
            <i className="dot ok" />
            <span>System operational</span>
          </div>
          <div className="side-status">
            <i className={aiOn ? "dot ai" : "dot off"} />
            <span>{aiOn ? `AI analyst: ${ready.llm_provider}` : "Rules mode, no AI key set"}</span>
          </div>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-brand">
            <Brand />
          </div>
          <div className="topbar-right">
            <span className={`live-chip ${liveConnected ? "on" : ""}`} title="Live updates from the server">
              <i />
              {liveConnected ? "Live" : "Connecting"}
            </span>
            <button type="button" className="icon-btn" onClick={toggleTheme} aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
              <Icon name={theme === "dark" ? "sun" : "moon"} />
            </button>
            <Button variant="ai" icon="chat" onClick={() => setChatOpen(true)}>
              Ask Copilot
            </Button>
          </div>
        </header>

        <main className="page" id="main">
          <div className="page-head">
            <div>
              <h1>{meta.title}</h1>
              <p>{meta.sub}</p>
            </div>
            {(view === "overview" || view === "exceptions") && (
              <div className="page-actions">
                <button type="button" className="icon-btn" onClick={loadDashboard} disabled={loading} aria-label="Refresh data" title="Refresh data">
                  <Icon name="refresh" />
                </button>
                <Button icon="scale" onClick={reconcileAll} disabled={loading}>
                  Reconcile
                </Button>
                <Button icon="scan" onClick={runAnomalyDetection} disabled={loading}>
                  ML scan
                </Button>
                <Button variant="primary" icon="play" onClick={runAgentOnAllOpen} disabled={loading}>
                  {loading ? "Working" : "Run AI agent"}
                </Button>
              </div>
            )}
          </div>

          {message && (
            <div className="banner" role="status">
              <span>{message}</span>
              <button type="button" className="icon-btn small" onClick={() => setMessage("")} aria-label="Dismiss message">
                <Icon name="close" size={15} />
              </button>
            </div>
          )}

          {view === "overview" && <Overview data={data} onOpenCase={setCaseId} goto={goto} />}
          {view === "exceptions" && <Exceptions data={data} busy={busy} actions={actions} onOpenCase={setCaseId} />}
          {view === "payments" && <Payments data={data} />}
          {view === "agent" && <Agent data={data} onOpenCase={setCaseId} />}

          <footer className="page-foot">FinOps Autopilot. The AI recommends, guardrails decide, people stay in control.</footer>
        </main>
      </div>

      <nav className="tabbar" aria-label="Main">
        {Object.entries(VIEWS).map(([key, item]) => (
          <button key={key} type="button" className={view === key ? "active" : ""} aria-current={view === key ? "page" : undefined} onClick={() => goto(key)}>
            <Icon name={item.icon} size={20} />
            <span>{item.label}</span>
          </button>
        ))}
      </nav>

      {openCase && (
        <CaseDrawer
          exception={openCase}
          decision={openCase.decision}
          payment={paymentById.get(openCase.payment_id)}
          busy={busy}
          actions={actions}
          onClose={() => setCaseId(null)}
        />
      )}

      {chatOpen && <Chat api={API} onClose={() => setChatOpen(false)} />}
    </div>
  );
}

export default App;
