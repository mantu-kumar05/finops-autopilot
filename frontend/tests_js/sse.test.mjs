import assert from "node:assert/strict";
import { describeEvent, parseSSE, streamChat } from "../src/sse.js";

// --- parsing ---
let r = parseSSE('event: token\ndata: {"a":1}\n\nevent: done\ndata: {"b":2}\n\nevent: par');
assert.equal(r.events.length, 2);
assert.deepEqual(r.events[0], { event: "token", id: null, data: { a: 1 } });
assert.equal(r.rest, "event: par");

r = parseSSE(": keepalive\n\nid: 7\nevent: decision\r\ndata: {\"x\":1}\r\n\r\n");
assert.equal(r.events.length, 1);
assert.equal(r.events[0].id, "7");
assert.equal(r.events[0].event, "decision");

r = parseSSE("data: line1\ndata: line2\n\n");
assert.equal(r.events[0].data, "line1\nline2");           // multi-line data, not JSON
assert.equal(parseSSE("retry: 3000\n\n").events.length, 0);  // no data -> ignored

// --- describeEvent ---
assert.match(describeEvent({ type: "decision", data: { action: "ESCALATE", exception_id: "EXC_1", source: "llm", overridden: true } }), /overrode/);
assert.match(describeEvent({ type: "review", data: { verdict: "approved", exception_id: "EXC_1", status: "RESOLVED" } }), /approved EXC_1/);
assert.match(describeEvent({ type: "job", data: { name: "x", status: "failed", error: "boom" } }), /failed: boom/);

// --- streamChat against a live server (optional) ---
const url = process.env.CHAT_URL;
if (url) {
  const seen = [];
  const times = [];
  await streamChat(url, { message: "critical?", llm: true }, (e) => { seen.push(e.type); times.push(Date.now()); });
  assert.deepEqual(seen, ["tool_call", "tool_result", "token", "done"]);
  assert.ok(times.at(-1) - times[0] >= 400, "events must arrive incrementally, not in one burst");
  console.log("live stream ok", seen.join(","));
}
console.log("sse tests ok");
