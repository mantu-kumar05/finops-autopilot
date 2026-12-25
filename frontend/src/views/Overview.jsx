import { AreaChart, Donut, HBars, Legend, Ring, SegBar, Spark } from "../ui/charts";
import Icon from "../ui/icons";
import { ACTION_LABEL, TYPE_LABEL, money, pct, timeAgo } from "../ui/format";
import { ActionPill, Card, Empty, SeverityPill, StatusPill } from "../ui/parts";
import { describeEvent } from "../sse";

const SEVERITY_COLOR = {
  Critical: "var(--crit)",
  High: "var(--high)",
  Medium: "var(--warn)",
};

const EVENT_ICON = { decision: "agent", review: "user", job: "bolt" };

function Kpi({ label, value, note, spark, tone }) {
  return (
    <div className={`kpi ${tone || ""}`}>
      <span className="kpi-label">{label}</span>
      <strong className="kpi-value">{value}</strong>
      <div className="kpi-foot">
        <span className="kpi-note">{note}</span>
        {spark && <Spark values={spark} />}
      </div>
    </div>
  );
}

export default function Overview({ data, onOpenCase, goto }) {
  const { summary, exceptions, stats, liveItems, liveConnected, daily } = data;

  const total = summary.total_payments || 0;
  const count = (status) => exceptions.filter((e) => e.status === status).length;
  const open = count("OPEN");
  const inReview = count("IN_REVIEW");
  const resolved = count("RESOLVED");
  const needAttention = open + inReview;
  const matched = Math.max(0, total - summary.exceptions);
  const reconciled = total ? (total - needAttention) / total : null;

  const segments = [
    { label: "Matched", value: matched, color: "var(--good)" },
    { label: "Resolved", value: resolved, color: "var(--c1)" },
    { label: "In review", value: inReview, color: "var(--warn)" },
    { label: "Open", value: open, color: "var(--crit)" },
  ];

  const severity = [
    { label: "Critical", value: summary.critical || 0, color: SEVERITY_COLOR.Critical },
    { label: "High", value: summary.high || 0, color: SEVERITY_COLOR.High },
    { label: "Medium", value: summary.medium || 0, color: SEVERITY_COLOR.Medium },
  ];
  const severityTotal = severity.reduce((sum, s) => sum + s.value, 0);

  const byAction = (stats && stats.by_action) || {};
  const actionRows = [
    { label: ACTION_LABEL.AUTO_RESOLVE, value: byAction.AUTO_RESOLVE || 0, color: "var(--c2)" },
    { label: ACTION_LABEL.ESCALATE, value: byAction.ESCALATE || 0, color: "var(--c3)" },
    { label: ACTION_LABEL.REQUEST_INFO, value: byAction.REQUEST_INFO || 0, color: "var(--c1)" },
  ];

  const human = stats && stats.human_review;
  const bySource = (stats && stats.by_source) || {};
  const attention = exceptions
    .filter((e) => e.status !== "RESOLVED")
    .sort((a, b) => {
      const rank = { CRITICAL: 0, HIGH: 1, MEDIUM: 2 };
      return (rank[a.severity] ?? 3) - (rank[b.severity] ?? 3) || (a.status === "OPEN" ? -1 : 1);
    })
    .slice(0, 6);

  const dailyValues = daily.map((d) => d.value);
  const lastDay = daily.length ? daily[daily.length - 1].value : 0;

  return (
    <div className="view">
      <Card className="hero" pad={false}>
        <div className="hero-body">
          <div className="hero-main">
            <span className="hero-kicker">Payments reconciled</span>
            <div className="hero-number">
              {reconciled === null ? "-" : (reconciled * 100).toFixed(1)}
              <small>%</small>
            </div>
            <p className="hero-sub">
              {needAttention === 0
                ? `All ${total} payments are reconciled.`
                : `${total - needAttention} of ${total} payments are reconciled. ${needAttention} still need a decision.`}
            </p>
          </div>

          <div className="hero-ledger">
            <SegBar segments={segments} height={22} />
            <ul className="ledger-key">
              {segments.map((s) => (
                <li key={s.label}>
                  <i style={{ background: s.color }} />
                  <span>{s.label}</span>
                  <strong>{s.value}</strong>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Card>

      <div className="kpis">
        <Kpi label="Payments" value={total} note={`${lastDay} on the latest day`} spark={dailyValues} />
        <Kpi
          label="Need attention"
          value={needAttention}
          note={`${summary.critical} critical`}
          tone={summary.critical ? "kpi-alert" : ""}
        />
        <Kpi
          label="AI decisions"
          value={stats ? stats.total_decisions : "-"}
          note={stats ? `${bySource.llm || 0} by AI model, ${bySource.rules || 0} by rules` : "Waiting for data"}
        />
        <Kpi
          label="Guardrail overrides"
          value={stats ? stats.policy_overrides : "-"}
          note="Model suggestion changed by policy"
        />
      </div>

      <div className="grid-2-1">
        <Card title="Payment volume" sub="Payments created per day, last 14 days of activity">
          <AreaChart data={daily} height={286} label="Payments created per day" />
        </Card>

        <Card title="Exceptions by severity" sub={`${summary.exceptions} exceptions in total`}>
          <div className="donut-row stack">
            <Donut segments={severity} centerLabel="exceptions" />
            <Legend items={severity} total={severityTotal} />
          </div>
        </Card>
      </div>

      <div className="grid-3">
        <Card title="AI decisions" sub="What the agent decided, after guardrails">
          {stats && stats.total_decisions ? (
            <HBars rows={actionRows} />
          ) : (
            <Empty title="No decisions yet">Run the AI agent to analyse the open exceptions.</Empty>
          )}
        </Card>

        <Card title="Human agreement" sub="How often reviewers approve the AI outcome">
          <div className="ring-row">
            <Ring value={human ? human.agreement_rate : null} caption="agree" />
            <dl className="ring-facts">
              <div>
                <dt>Reviewed</dt>
                <dd>{human ? human.reviewed : 0}</dd>
              </div>
              <div>
                <dt>Approved</dt>
                <dd>{human ? human.approved : 0}</dd>
              </div>
              <div>
                <dt>Rejected</dt>
                <dd>{human ? human.rejected : 0}</dd>
              </div>
            </dl>
          </div>
        </Card>

        <Card
          title="Live activity"
          sub="Appears the moment it happens"
          right={
            <span className={`live-chip ${liveConnected ? "on" : ""}`}>
              <i />
              {liveConnected ? "Live" : "Connecting"}
            </span>
          }
        >
          {liveItems.length === 0 ? (
            <Empty title="Quiet right now">Run the AI agent and watch decisions arrive here.</Empty>
          ) : (
            <ul className="feed">
              {liveItems.slice(0, 5).map((item) => (
                <li key={item.id}>
                  <span className={`feed-icon ${item.type}`}>
                    <Icon name={EVENT_ICON[item.type] || "dot"} size={14} />
                  </span>
                  <span className="feed-text">{describeEvent(item)}</span>
                  <time>{timeAgo(item.ts)}</time>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card
        title="Needs attention"
        sub="Highest severity first"
        pad={false}
        right={
          <button type="button" className="link-btn" onClick={() => goto("exceptions")}>
            View all exceptions
          </button>
        }
      >
        {attention.length === 0 ? (
          <Empty title="Nothing waiting">Every exception is resolved.</Empty>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Exception</th>
                  <th>Type</th>
                  <th>Severity</th>
                  <th className="num">Difference</th>
                  <th>AI decision</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {attention.map((e) => (
                  <tr key={e.exception_id}>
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
                    <td className="num">{money(e.difference, e.currency)}</td>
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
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
