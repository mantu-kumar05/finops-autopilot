import { useMemo, useState } from "react";
import Icon from "../ui/icons";
import { formatDateTime, money } from "../ui/format";
import { Button, Card, Empty, PaymentStatusPill } from "../ui/parts";

const PAGE = 25;

export default function Payments({ data }) {
  const { payments } = data;
  const [status, setStatus] = useState("ALL");
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(PAGE);

  const statuses = useMemo(() => ["ALL", ...Array.from(new Set(payments.map((p) => p.status))).sort()], [payments]);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return payments.filter(
      (p) =>
        (status === "ALL" || p.status === status) &&
        (!q ||
          p.payment_id.toLowerCase().includes(q) ||
          String(p.customer_id).toLowerCase().includes(q) ||
          String(p.merchant_id).toLowerCase().includes(q))
    );
  }, [payments, status, query]);

  const visible = rows.slice(0, shown);

  return (
    <div className="view">
      <Card pad={false} className="table-card">
        <div className="toolbar">
          <div className="tabs" role="tablist" aria-label="Filter by status">
            {statuses.map((s) => (
              <button
                key={s}
                type="button"
                role="tab"
                aria-selected={status === s}
                className={status === s ? "tab active" : "tab"}
                onClick={() => {
                  setStatus(s);
                  setShown(PAGE);
                }}
              >
                {s === "ALL" ? "All" : s.charAt(0) + s.slice(1).toLowerCase()}
                <span>{s === "ALL" ? payments.length : payments.filter((p) => p.status === s).length}</span>
              </button>
            ))}
          </div>
          <div className="filters">
            <label className="field search">
              <Icon name="search" size={16} />
              <span className="sr-only">Search payments</span>
              <input
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setShown(PAGE);
                }}
                placeholder="Search by payment, customer or merchant"
              />
            </label>
          </div>
        </div>

        {rows.length === 0 ? (
          <Empty title="No payments match">Change the filter or search to see more.</Empty>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Payment</th>
                  <th>Customer</th>
                  <th>Merchant</th>
                  <th className="num">Amount</th>
                  <th>Status</th>
                  <th>Processor</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((p) => (
                  <tr key={p.payment_id}>
                    <td className="mono">{p.payment_id}</td>
                    <td>{p.customer_id}</td>
                    <td>{p.merchant_id}</td>
                    <td className="num strong">{money(p.amount, p.currency)}</td>
                    <td>
                      <PaymentStatusPill status={p.status} />
                    </td>
                    <td>{p.processor}</td>
                    <td className="sub-inline">{formatDateTime(p.created_at)}</td>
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
