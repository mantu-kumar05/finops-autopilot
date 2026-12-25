import Icon from "./icons";
import { ACTION_LABEL, pct } from "./format";

export function Card({ title, sub, right, children, className = "", pad = true }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <header className="card-head">
          <div>
            {title && <h2>{title}</h2>}
            {sub && <p>{sub}</p>}
          </div>
          {right}
        </header>
      )}
      <div className={pad ? "card-body" : "card-body flush"}>{children}</div>
    </section>
  );
}

const SEVERITY_ICON = { CRITICAL: "alert", HIGH: "alert", MEDIUM: "dot", LOW: "dot" };

export function SeverityPill({ severity }) {
  const key = String(severity || "").toLowerCase();
  return (
    <span className={`pill sev-${key}`}>
      <Icon name={SEVERITY_ICON[String(severity).toUpperCase()] || "dot"} size={13} strokeWidth={2} />
      {key.charAt(0).toUpperCase() + key.slice(1)}
    </span>
  );
}

const STATUS = {
  OPEN: { label: "Open", icon: "dot", cls: "st-open" },
  IN_REVIEW: { label: "In review", icon: "clock", cls: "st-review" },
  RESOLVED: { label: "Resolved", icon: "check", cls: "st-done" },
};

export function StatusPill({ status }) {
  const s = STATUS[status] || { label: status, icon: "dot", cls: "st-neutral" };
  return (
    <span className={`pill ${s.cls}`}>
      <Icon name={s.icon} size={13} strokeWidth={2} />
      {s.label}
    </span>
  );
}

const PAYMENT_STATUS = {
  SETTLED: "st-done",
  COMPLETED: "st-done",
  SUCCEEDED: "st-done",
  SUCCESS: "st-done",
  PENDING: "st-review",
  PROCESSING: "st-review",
  FAILED: "st-open",
  REFUNDED: "st-neutral",
};

export function PaymentStatusPill({ status }) {
  const cls = PAYMENT_STATUS[String(status).toUpperCase()] || "st-neutral";
  const label = String(status || "").toLowerCase().replace(/^./, (c) => c.toUpperCase());
  return <span className={`pill ${cls}`}>{label}</span>;
}

export function ActionPill({ action }) {
  return <span className={`pill act-${String(action).toLowerCase()}`}>{ACTION_LABEL[action] || action}</span>;
}

export function SourceTag({ source }) {
  return <span className={`tag ${source === "llm" ? "tag-ai" : ""}`}>{source === "llm" ? "AI model" : "Rules"}</span>;
}

export function ConfidenceBar({ value }) {
  const n = Math.max(0, Math.min(1, Number(value) || 0));
  return (
    <span className="conf" title={`Confidence ${pct(n)}`}>
      <span className="conf-track">
        <span style={{ width: `${n * 100}%` }} />
      </span>
      <span className="conf-num">{pct(n)}</span>
    </span>
  );
}

export function Empty({ title, children }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function Button({ variant = "secondary", icon, children, ...rest }) {
  return (
    <button type="button" className={`btn btn-${variant}`} {...rest}>
      {icon && <Icon name={icon} size={16} />}
      {children}
    </button>
  );
}
