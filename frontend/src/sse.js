// Minimal Server-Sent Events helpers. Plain JS (no React) so they are easy to test.

/** Split a text buffer into complete SSE events. Returns the unfinished tail as `rest`. */
export function parseSSE(buffer) {
  const frames = buffer.replace(/\r\n/g, "\n").split("\n\n");
  const rest = frames.pop();
  const events = [];

  for (const frame of frames) {
    let event = "message";
    let id = null;
    const data = [];

    for (const line of frame.split("\n")) {
      if (!line || line.startsWith(":")) continue;
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);

      if (field === "event") event = value;
      else if (field === "data") data.push(value);
      else if (field === "id") id = value;
    }

    if (!data.length) continue;
    const raw = data.join("\n");
    let parsed = raw;
    try {
      parsed = JSON.parse(raw);
    } catch {
      /* keep the raw text */
    }
    events.push({ event, id, data: parsed });
  }

  return { events, rest };
}

/** POST a chat message and call onEvent(data) for every streamed event. */
export async function streamChat(url, body, onEvent, signal) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    let detail = "";
    try {
      const json = await response.json();
      detail = typeof json.detail === "string" ? json.detail : "Invalid message";
    } catch {
      /* no JSON body */
    }
    const error = new Error(detail || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parsed = parseSSE(buffer);
    buffer = parsed.rest;
    parsed.events.forEach((item) => onEvent(item.data));
  }
}

/** One readable line for a live event. */
export function describeEvent(event) {
  const d = event.data || {};
  if (event.type === "decision") {
    const flag = d.overridden ? " (guardrails overrode the model)" : "";
    return `AI decided ${d.action} for ${d.exception_id} via ${d.source}${flag}`;
  }
  if (event.type === "review") {
    return `A human ${d.verdict} ${d.exception_id}, now ${d.status}`;
  }
  if (event.type === "job") {
    const err = d.error ? `: ${d.error}` : "";
    return `Background job ${d.name} is ${d.status}${err}`;
  }
  return event.type;
}
