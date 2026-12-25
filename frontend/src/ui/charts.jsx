import { useEffect, useRef, useState } from "react";
import { niceMax } from "./format";

// Hand-drawn SVG charts. No chart library, so the bundle stays small.
// Colours come from CSS variables (see App.css) so light and dark both work.

function useWidth(fallback = 640) {
  const ref = useRef(null);
  const [width, setWidth] = useState(fallback);

  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    setWidth(node.clientWidth || fallback);
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(([entry]) => {
      const next = Math.round(entry.contentRect.width);
      if (next > 0) setWidth(next);
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [fallback]);

  return [ref, width];
}

/* ---------- Area chart with hover crosshair ---------- */

export function AreaChart({ data, height = 232, unit = "payments", label }) {
  const [wrapRef, width] = useWidth();
  const [active, setActive] = useState(null);

  if (!data.length) return <div className="chart-empty">No data yet</div>;

  const pad = { left: 34, right: 10, top: 12, bottom: 26 };
  const plotW = Math.max(40, width - pad.left - pad.right);
  const plotH = height - pad.top - pad.bottom;
  const max = niceMax(Math.max(...data.map((d) => d.value), 1));
  const step = data.length > 1 ? plotW / (data.length - 1) : 0;
  const x = (i) => pad.left + i * step;
  const y = (v) => pad.top + plotH - (v / max) * plotH;

  const line = data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(d.value).toFixed(1)}`).join(" ");
  const area = `${line} L${x(data.length - 1).toFixed(1)} ${pad.top + plotH} L${x(0).toFixed(1)} ${pad.top + plotH} Z`;
  const ticks = [0, 1, 2, 3, 4].map((n) => (max / 4) * n);
  const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(plotW / 64))));

  const pick = (clientX) => {
    const box = wrapRef.current.getBoundingClientRect();
    const relative = clientX - box.left - pad.left;
    const index = step ? Math.round(relative / step) : 0;
    setActive(Math.min(data.length - 1, Math.max(0, index)));
  };

  const onKey = (event) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setActive((a) => Math.max(0, (a ?? data.length) - 1));
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      setActive((a) => Math.min(data.length - 1, (a ?? -1) + 1));
    } else if (event.key === "Escape") {
      setActive(null);
    }
  };

  const point = active === null ? null : data[active];
  const tipLeft = point ? Math.min(Math.max(x(active), 70), width - 70) : 0;

  return (
    <div
      className="chart-wrap"
      ref={wrapRef}
      tabIndex={0}
      role="group"
      aria-label={label || `${unit} per day. Use the left and right arrow keys to read each day.`}
      onPointerMove={(e) => pick(e.clientX)}
      onPointerDown={(e) => pick(e.clientX)}
      onPointerLeave={() => setActive(null)}
      onBlur={() => setActive(null)}
      onKeyDown={onKey}
    >
      <svg width={width} height={height} role="img" aria-hidden="true">
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} />
            <text className="axis" x={pad.left - 8} y={y(t) + 4} textAnchor="end">
              {Math.round(t)}
            </text>
          </g>
        ))}
        {data.map((d, i) =>
          (i % every === 0 && data.length - 1 - i >= Math.ceil(every * 0.8)) || i === data.length - 1 ? (
            <text
              key={d.key}
              className="axis"
              x={x(i)}
              y={height - 6}
              textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"}
            >
              {d.label}
            </text>
          ) : null
        )}
        <path d={area} className="area-fill" />
        <path d={line} className="area-line" />
        {point && (
          <g>
            <line className="crosshair" x1={x(active)} x2={x(active)} y1={pad.top} y2={pad.top + plotH} />
            <circle className="area-dot" cx={x(active)} cy={y(point.value)} r={4.5} />
          </g>
        )}
      </svg>

      {point && (
        <div className="tooltip" style={{ left: tipLeft, top: 4 }} role="status">
          <span className="tooltip-title">{point.title}</span>
          <span className="tooltip-value">
            {point.value} {unit}
          </span>
        </div>
      )}

      <table className="sr-only">
        <caption>{label || `${unit} per day`}</caption>
        <tbody>
          {data.map((d) => (
            <tr key={d.key}>
              <th scope="row">{d.title}</th>
              <td>{d.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------- Donut ---------- */

export function Donut({ segments, size = 176, thickness = 20, centerLabel = "total" }) {
  const [hover, setHover] = useState(null);
  const total = segments.reduce((sum, s) => sum + s.value, 0);
  const radius = (size - thickness) / 2;
  const circumference = 2 * Math.PI * radius;
  const gap = 3;
  let offset = 0;

  const shown = hover === null ? null : segments[hover];

  return (
    <div className="donut" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${total} ${centerLabel}`}>
        <circle className="donut-track" cx={size / 2} cy={size / 2} r={radius} strokeWidth={thickness} fill="none" />
        {total > 0 &&
          segments.map((segment, i) => {
            if (!segment.value) return null;
            const length = (segment.value / total) * circumference;
            const drawn = Math.max(1, length - (segments.filter((s) => s.value).length > 1 ? gap : 0));
            const dash = `${drawn} ${circumference - drawn}`;
            const rotation = (offset / circumference) * 360 - 90;
            offset += length;
            return (
              <circle
                key={segment.label}
                cx={size / 2}
                cy={size / 2}
                r={radius}
                fill="none"
                stroke={segment.color}
                strokeWidth={hover === i ? thickness + 3 : thickness}
                strokeDasharray={dash}
                transform={`rotate(${rotation} ${size / 2} ${size / 2})`}
                onPointerEnter={() => setHover(i)}
                onPointerLeave={() => setHover(null)}
              />
            );
          })}
      </svg>
      <div className="donut-center">
        <strong>{shown ? shown.value : total}</strong>
        <span>{shown ? shown.label : centerLabel}</span>
      </div>
    </div>
  );
}

export function Legend({ items, total }) {
  return (
    <ul className="legend">
      {items.map((item) => (
        <li key={item.label}>
          <i style={{ background: item.color }} />
          <span className="legend-label">{item.label}</span>
          <span className="legend-value">{item.value}</span>
          {total ? <span className="legend-share">{Math.round((item.value / total) * 100)}%</span> : null}
        </li>
      ))}
    </ul>
  );
}

/* ---------- Ring gauge ---------- */

export function Ring({ value, size = 132, thickness = 12, color = "var(--c1)", caption }) {
  const radius = (size - thickness) / 2;
  const circumference = 2 * Math.PI * radius;
  const has = value !== null && value !== undefined;
  const filled = has ? Math.max(0, Math.min(1, value)) * circumference : 0;

  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={has ? `${Math.round(value * 100)} percent` : "No reviews yet"}>
        <circle className="donut-track" cx={size / 2} cy={size / 2} r={radius} strokeWidth={thickness} fill="none" />
        {has && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={color}
            strokeWidth={thickness}
            strokeLinecap="round"
            strokeDasharray={`${filled} ${circumference - filled}`}
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        )}
      </svg>
      <div className="donut-center">
        <strong>{has ? `${Math.round(value * 100)}%` : "-"}</strong>
        {caption && <span>{caption}</span>}
      </div>
    </div>
  );
}

/* ---------- Sparkline ---------- */

export function Spark({ values, width = 96, height = 30, color = "var(--c1)" }) {
  if (!values || values.length < 2) return <span className="spark-empty" />;
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const span = max - min || 1;
  const step = (width - 4) / (values.length - 1);
  const points = values.map((v, i) => [2 + i * step, 3 + (height - 6) * (1 - (v - min) / span)]);
  const path = points.map(([px, py], i) => `${i ? "L" : "M"}${px.toFixed(1)} ${py.toFixed(1)}`).join(" ");
  const last = points[points.length - 1];

  return (
    <svg className="spark" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <path d={path} fill="none" stroke={color} strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={last[0]} cy={last[1]} r="2.6" fill={color} />
    </svg>
  );
}

/* ---------- Segmented bar (the reconciliation ledger) ---------- */

export function SegBar({ segments, height = 16 }) {
  const total = segments.reduce((sum, s) => sum + s.value, 0);
  return (
    <div className="segbar" style={{ height }} role="img" aria-label={segments.map((s) => `${s.label} ${s.value}`).join(", ")}>
      {segments
        .filter((s) => s.value > 0)
        .map((s) => (
          <span
            key={s.label}
            title={`${s.label}: ${s.value}`}
            style={{ flexGrow: s.value / (total || 1), flexBasis: 0, minWidth: 6, background: s.color }}
          />
        ))}
    </div>
  );
}

/* ---------- Horizontal bars ---------- */

export function HBars({ rows }) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className="hbars">
      {rows.map((row) => (
        <li key={row.label}>
          <div className="hbar-head">
            <span>{row.label}</span>
            <strong>{row.value}</strong>
          </div>
          <div className="hbar-track">
            <span style={{ width: `${(row.value / max) * 100}%`, background: row.color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
