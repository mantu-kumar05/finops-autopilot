// Small formatting helpers. Plain JS (no React) so they are easy to test.

export const pct = (value, digits = 0) => {
  const n = Number(value);
  return Number.isFinite(n) ? `${(n * 100).toFixed(digits)}%` : "-";
};

export function money(amount, currency) {
  if (amount === null || amount === undefined || amount === "") return "-";
  const n = Number(amount);
  if (!Number.isFinite(n)) return "-";
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: currency || "USD",
    }).format(n);
  } catch {
    return `${currency || ""} ${n.toFixed(2)}`.trim();
  }
}

/** The API sends naive UTC timestamps ("2026-12-13T11:36:00"). Treat them as UTC. */
export function parseDate(value) {
  if (!value) return null;
  const text = String(value);
  const hasZone = /[zZ]$|[+-]\d\d:?\d\d$/.test(text);
  const date = new Date(hasZone ? text : `${text}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDateTime(value) {
  const date = parseDate(value);
  if (!date) return "-";
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function timeAgo(value, now = Date.now()) {
  const date = value instanceof Date ? value : parseDate(value);
  if (!date) return "-";
  const seconds = Math.max(0, Math.round((now - date.getTime()) / 1000));
  if (seconds < 45) return "just now";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} d ago`;
}

const dayKey = (date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

/**
 * Count items per day for the `days` days ending at the newest item.
 * Returns [{key, label, title, value}] oldest first.
 */
export function countByDay(items, field, days = 14) {
  const dates = items.map((item) => parseDate(item[field])).filter(Boolean);
  if (!dates.length) return [];

  const newest = new Date(Math.max(...dates.map((d) => d.getTime())));
  const buckets = [];
  for (let offset = days - 1; offset >= 0; offset -= 1) {
    const day = new Date(newest.getFullYear(), newest.getMonth(), newest.getDate() - offset);
    buckets.push({
      key: dayKey(day),
      label: day.toLocaleDateString("en-US", { month: "short", day: "numeric" }),
      title: day.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" }),
      value: 0,
    });
  }

  const index = new Map(buckets.map((bucket, i) => [bucket.key, i]));
  dates.forEach((date) => {
    const i = index.get(dayKey(date));
    if (i !== undefined) buckets[i].value += 1;
  });
  return buckets;
}

/** Round a maximum up so four equal axis steps are whole, tidy numbers (4, 8, 20, 40, 100 ...). */
export function niceMax(value) {
  const raw = Math.max(value, 1) / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  for (const step of [1, 2, 5, 10]) {
    if (step * power >= raw) return Math.max(4, 4 * step * power);
  }
  return 4 * 10 * power;
}

export const ACTION_LABEL = {
  AUTO_RESOLVE: "Auto-resolve",
  ESCALATE: "Escalate",
  REQUEST_INFO: "Request info",
};

export const TYPE_LABEL = (type) =>
  String(type || "")
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/^./, (c) => c.toUpperCase());

export const isTrue = (value) => value === true || value === "true";
