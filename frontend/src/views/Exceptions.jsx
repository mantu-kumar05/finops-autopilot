import { useMemo, useState } from "react";
import Icon from "../ui/icons";
import { TYPE_LABEL, money, pct } from "../ui/format";
import { ActionPill, Button, Card, Empty, SeverityPill, StatusPill } from "../ui/parts";

const TABS = [
  { key: "ALL", label: "All" },
  { key: "OPEN", label: "Open" },
  { key: "IN_REVIEW", label: "In review" },
  { key: "RESOLVED", label: "Resolved" },
];

const PAGE = 20;

/** The buttons that fit an exception's state. Shared by the table and the case drawer. */
export function RowActions({ exception, busy, actions, stop = true }) {
  const guard = (fn) => (event) => {
    if (stop) event.stopPropagation();
    fn();
  };
  const id = exception.exception_id;
  const working = busy.loading || busy.agentBusyId !== null;

  if (exception.status === "OPEN") {
    return (
      <span className="row-actions">
        <Button variant="ai" icon="agent" disabled={working} onClick={guard(() => actions.analyze(id))}>
          {busy.agentBusyId === id ? "Analysing" : "Analyse"}
        </Button>
        <Button disabled={working} onClick={guard(() => actions.resolve(id))}>
          Resolve
        </Button>
      </span>
    );
  }

  if (exception.status === "IN_REVIEW") {
    return (
      <span className="row-actions">
        <Button
          variant="good"
          icon="check"
          disabled={busy.loading}
          title="Accept the AI outcome and close this exception"
          onClick={guard(() => actions.review(id, "approved"))}
        >
          Approve
        </Button>
        <Button
          variant="danger"
          icon="close"
          disabled={busy.loading}
          title="Disagree and send it back to Open"
          onClick={guard(() => actions.review(id, "rejected"))}
        >
          Reject
        </Button>
      </span>
    );
  }

  return <span className="sub">Closed</span>;
}

export default function Exceptions({ data, busy, actions, onOpenCase }) {
  const { exceptions } = data;
  const [tab, setTab] = useState("ALL");
  const [severity, setSeverity] = useState("ALL");
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(PAGE);

  const counts = useMemo(() => {
    const c = { ALL: exceptions.length, OPEN: 0, IN_REVIEW: 0, RESOLVED: 0 };
    exceptions.forEach((e) => {
      c[e.status] = (c[e.status] || 0) + 1;
    });
    return c;
  }, [exceptions]);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return exceptions.filter(
      (e) =>
        (tab === "ALL" || e.status === tab) &&
        (severity === "ALL" || e.severity === severity) &&
        (!q || e.exception_id.toLowerCase().includes(q) || e.payment_id.toLowerCase().includes(q))
    );
  }, [exceptions, tab, severity, query]);

  const visible = rows.slice(0, shown);

  return (
    <div className="view">
      <Card pad={false} className="table-card">
        <div className="toolbar">
          <div className="tabs" role="tablist" aria-label="Filter by status">
            {TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={tab === t.key}
                className={tab === t.key ? "tab active" : "tab"}
                onClick={() => {
                  setTab(t.key);
                  setShown(PAGE);
                }}
              >
                {t.label}
                <span>{counts[t.key] || 0}</span>
              </button>
            ))}
          </div>

          <div className="filters">
            <label className="field select">
              <span className="sr-only">Severity</span>
              <select
                value={severity}
                onChange={(e) => {
                  setSeverity(e.target.value);
                  setShown(PAGE);
                }}
              >
                <option value="ALL">All severities</option>
                <option value="CRITICAL">Critical</option>
                <option value="HIGH">High</option>
                <option value="MEDIUM">Medium</option>
              </select>
            </label>
            <label className="field search">
              <Icon name="search" size={16} />
              <span className="sr-only">Search exceptions</span>
              <input
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setShown(PAGE);
                }}
                placeholder="Search by exception or payment ID"
              />
            </label>
          </div>
        </div>

        {rows.length === 0 ? (
          <Empty title="No exceptions match">Change the status, severity or search to see more.</Empty>
        ) : (
          <div className="table-scroll">
            <table className="table clickable">
              <thead>
                <tr>
                  <th>Exception</th>
                  <th>Type</th>
                  <th>Severity</th>
                  <th className="num">Expected</th>
                  <th className="num">Received</th>
                  <th className="num">Difference</th>
                  <th>AI decision</th>
                  <th>Status</th>
                  <th className="actions-col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((e) => (
                  <tr key={e.exception_id} onClick={() => onOpenCase(e.exception_id)}>
                    <td>
                      <button type="button" className="id-btn" onClick={() => onOpenCase(e.exception_id)}>
                        {e.exception_id}
                      </button>
                      <span className="sub">{e.payment_id}</span>
                    </td>
                    <td>{TYPE_LABEL(e.exception_type)}</td>
                    <td>
                      <SeverityPill severity={e.severity} />
                    </td>
                    <td className="num">{money(e.expected_amount, e.currency)}</td>
                    <td className="num">{money(e.actual_amount, e.currency)}</td>
                    <td className="num strong">{money(e.difference, e.currency)}</td>
                    <td>
                      {e.decision ? (
                        <span className="cell-ai">
                          <ActionPill action={e.decision.final_action} />
                          <span className="sub">{pct(e.decision.confidence)}</span>
                        </span>
                      ) : (
                        <span className="sub">Not analysed</span>
                      )}
                    </td>
                    <td>
                      <StatusPill status={e.status} />
                    </td>
                    <td className="actions-col">
                      <RowActions exception={e} busy={busy} actions={actions} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <footer className="table-foot">
          <span>
            Showing {visible.length} of {rows.length}
          </span>
          {rows.length > visible.length && (
            <Button onClick={() => setShown((n) => n + PAGE)}>Show {Math.min(PAGE, rows.length - visible.length)} more</Button>
          )}
        </footer>
      </Card>
    </div>
  );
}

