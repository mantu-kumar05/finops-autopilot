import { useEffect, useRef } from "react";
import Icon from "../ui/icons";
import { TYPE_LABEL, formatDateTime, isTrue, money, pct } from "../ui/format";
import { ActionPill, ConfidenceBar, PaymentStatusPill, SeverityPill, SourceTag, StatusPill } from "../ui/parts";
import { RowActions } from "./Exceptions";

/** The steps an exception goes through, derived from what we know (no invented times). */
function buildTimeline(exception, decision) {
  const analysed = Boolean(decision);
  const overridden = analysed && isTrue(decision.overridden);
  const status = exception.status;

  return [
    { title: "Exception detected", detail: TYPE_LABEL(exception.exception_type), state: "done" },
    {
      title: "AI analysed",
      detail: analysed
        ? `${decision.source === "llm" ? "AI model" : "Rules"} · ${formatDateTime(decision.created_at)}`
        : "Not analysed yet",
      state: analysed ? "done" : status === "OPEN" ? "current" : "todo",
    },
    {
      title: "Guardrails checked",
      detail: !analysed ? "Waiting for the AI" : overridden ? "Changed the model's suggestion" : "Kept the model's suggestion",
      state: analysed ? "done" : "todo",
    },
    {
      title: "Human review",
      detail:
        status === "IN_REVIEW" ? "Waiting for your decision" : status === "RESOLVED" ? "Not needed or completed" : "After the AI step",
      state: status === "IN_REVIEW" ? "current" : status === "RESOLVED" ? "done" : "todo",
    },
    { title: "Closed", detail: status === "RESOLVED" ? "Resolved" : "Still open", state: status === "RESOLVED" ? "done" : "todo" },
  ];
}

export default function CaseDrawer({ exception, decision, payment, busy, actions, onClose }) {
  const closeRef = useRef(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!exception) return null;
  const timeline = buildTimeline(exception, decision);
  const diff = Number(exception.difference);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={`Exception ${exception.exception_id}`}>
        <header className="drawer-head">
          <div>
            <h2>{exception.exception_id}</h2>
            <div className="drawer-pills">
              <SeverityPill severity={exception.severity} />
              <StatusPill status={exception.status} />
            </div>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} ref={closeRef} aria-label="Close details">
            <Icon name="close" />
          </button>
        </header>

        <div className="drawer-body">
          <section>
            <h3>Amounts</h3>
            <div className="amounts">
              <div>
                <span>Expected</span>
                <strong>{money(exception.expected_amount, exception.currency)}</strong>
              </div>
              <div>
                <span>Received</span>
                <strong>{money(exception.actual_amount, exception.currency)}</strong>
              </div>
              <div className={Number.isFinite(diff) && diff !== 0 ? "gap" : ""}>
                <span>Difference</span>
                <strong>{money(exception.difference, exception.currency)}</strong>
              </div>
            </div>
          </section>

          <section>
            <h3>Payment</h3>
            {payment ? (
              <dl className="facts two">
                <div>
                  <dt>Payment</dt>
                  <dd className="mono">{payment.payment_id}</dd>
                </div>
                <div>
                  <dt>Status</dt>
                  <dd>
                    <PaymentStatusPill status={payment.status} />
                  </dd>
                </div>
                <div>
                  <dt>Customer</dt>
                  <dd>{payment.customer_id}</dd>
                </div>
                <div>
                  <dt>Merchant</dt>
                  <dd>{payment.merchant_id}</dd>
                </div>
                <div>
                  <dt>Processor</dt>
                  <dd>{payment.processor}</dd>
                </div>
                <div>
                  <dt>Created</dt>
                  <dd>{formatDateTime(payment.created_at)}</dd>
                </div>
              </dl>
            ) : (
              <p className="sub">Payment {exception.payment_id}</p>
            )}
          </section>

          <section>
            <h3>AI analysis</h3>
            {decision ? (
              <div className="analysis">
                <div className="analysis-row">
                  <div>
                    <span className="label">Model suggested</span>
                    <ActionPill action={decision.llm_action} />
                  </div>
                  <div>
                    <span className="label">Final decision</span>
                    <ActionPill action={decision.final_action} />
                  </div>
                  <div>
                    <span className="label">Confidence</span>
                    <ConfidenceBar value={decision.confidence} />
                  </div>
                  <div>
                    <span className="label">Source</span>
                    <SourceTag source={decision.source} />
                  </div>
                </div>
                <p className="analysis-cause">{decision.root_cause}</p>
                <p className="analysis-text">{decision.explanation}</p>
                {Array.isArray(decision.policy_reasons) && decision.policy_reasons.length > 0 && (
                  <ul className="reasons">
                    {decision.policy_reasons.map((reason, i) => (
                      <li key={i}>
                        <Icon name="shield" size={15} />
                        <span>{reason}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ) : (
              <p className="sub">The AI has not looked at this exception yet. Choose Analyse to run it.</p>
            )}
          </section>

          <section>
            <h3>Progress</h3>
            <ol className="timeline">
              {timeline.map((step) => (
                <li key={step.title} className={step.state}>
                  <span className="tl-dot">{step.state === "done" ? <Icon name="check" size={12} strokeWidth={2.6} /> : null}</span>
                  <div>
                    <strong>{step.title}</strong>
                    <span>{step.detail}</span>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </div>

        <footer className="drawer-foot">
          <RowActions exception={exception} busy={busy} actions={actions} stop={false} />
          {decision && <span className="sub">Decision confidence {pct(decision.confidence)}</span>}
        </footer>
      </aside>
    </>
  );
}
