import { formatDateTime, isTrue } from "../ui/format";
import { Donut, Legend, Ring } from "../ui/charts";
import { ActionPill, Card, ConfidenceBar, Empty, SourceTag } from "../ui/parts";

export default function Agent({ data, onOpenCase }) {
  const { decisions, stats, ready } = data;

  const bySource = (stats && stats.by_source) || {};
  const sourceRows = [
    { label: "AI model", value: bySource.llm || 0, color: "var(--c3)" },
    { label: "Rules fallback", value: bySource.rules || 0, color: "var(--c1)" },
  ];
  const sourceTotal = sourceRows.reduce((s, r) => s + r.value, 0);
  const human = stats && stats.human_review;
  const aiOn = ready && ready.analyst_mode === "llm";

  return (
    <div className="view">
      <div className="grid-3">
        <Card title="Analyst" sub="Who makes the recommendation">
          <dl className="facts">
            <div>
              <dt>Mode</dt>
              <dd>{aiOn ? "AI model" : "Rules only"}</dd>
            </div>
            <div>
              <dt>Provider</dt>
              <dd>{aiOn ? ready.llm_provider : "None configured"}</dd>
            </div>
            <div>
              <dt>Model</dt>
              <dd className="mono">{aiOn ? ready.llm_model : "-"}</dd>
            </div>
            <div>
              <dt>Policy</dt>
              <dd>The model recommends, guardrails decide</dd>
            </div>
          </dl>
        </Card>

        <Card title="Decision source" sub={`${sourceTotal} decisions recorded`}>
          <div className="donut-row compact">
            <Donut segments={sourceRows} size={132} thickness={16} centerLabel="decisions" />
            <Legend items={sourceRows} total={sourceTotal} />
          </div>
        </Card>

        <Card title="Human agreement" sub="Reviewers approving the AI outcome">
          <div className="ring-row">
            <Ring value={human ? human.agreement_rate : null} size={116} caption="agree" />
            <dl className="ring-facts">
              <div>
                <dt>Reviewed</dt>
                <dd>{human ? human.reviewed : 0}</dd>
              </div>
              <div>
                <dt>Overrides</dt>
                <dd>{stats ? stats.policy_overrides : 0}</dd>
              </div>
            </dl>
          </div>
        </Card>
      </div>

      <Card
        title="Decision history"
        sub="Every decision is stored with its reason and whether the guardrails changed it"
        pad={false}
      >
        {decisions.length === 0 ? (
          <Empty title="No AI decisions yet">Open the Exceptions page and choose Analyse on an open exception.</Empty>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Exception</th>
                  <th>Model suggested</th>
                  <th>Final decision</th>
                  <th>Confidence</th>
                  <th>Source</th>
                  <th className="why-col">Reason</th>
                </tr>
              </thead>
              <tbody>
                {decisions.slice(0, 60).map((d) => (
                  <tr key={d.id}>
                    <td className="sub-inline">{formatDateTime(d.created_at)}</td>
                    <td>
                      <button type="button" className="id-btn" onClick={() => onOpenCase(d.exception_id)}>
                        {d.exception_id}
                      </button>
                    </td>
                    <td>
                      <ActionPill action={d.llm_action} />
                    </td>
                    <td>
                      <span className="cell-ai">
                        <ActionPill action={d.final_action} />
                        {isTrue(d.overridden) && <span className="tag tag-warn">Changed by guardrails</span>}
                      </span>
                    </td>
                    <td>
                      <ConfidenceBar value={d.confidence} />
                    </td>
                    <td>
                      <SourceTag source={d.source} />
                    </td>
                    <td className="why-col">
                      <strong className="why-title">{d.root_cause}</strong>
                      <span className="sub block">{d.explanation}</span>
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

