import { useEffect, useRef, useState } from "react";
import { streamChat } from "./sse";
import Icon from "./ui/icons";

const SUGGESTIONS = [
  "Give me a summary",
  "Show critical exceptions",
  "Why do exceptions get escalated?",
  "How is the AI agent doing?",
];

// Very small, safe formatter: **bold** and "- " bullet lists. No HTML is ever injected.
function Inline({ text }) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={index}>{part.slice(2, -2)}</strong>
    ) : (
      <span key={index}>{part}</span>
    )
  );
}

function Formatted({ text }) {
  const blocks = [];
  let list = [];

  const flush = () => {
    if (list.length) {
      blocks.push(
        <ul key={`ul${blocks.length}`}>
          {list.map((item, index) => (
            <li key={index}>
              <Inline text={item} />
            </li>
          ))}
        </ul>
      );
      list = [];
    }
  };

  text.split("\n").forEach((line, index) => {
    const bullet = line.match(/^\s*[-*]\s+(.*)$/);
    if (bullet) {
      list.push(bullet[1]);
    } else {
      flush();
      if (line.trim()) {
        blocks.push(
          <p key={`p${index}`}>
            <Inline text={line} />
          </p>
        );
      }
    }
  });
  flush();
  return <>{blocks}</>;
}

function ToolChip({ tool }) {
  const args = Object.entries(tool.args || {})
    .map(([key, value]) => `${key}: ${value}`)
    .join(", ");

  return (
    <span className={`tool-chip ${tool.summary ? "done" : "running"}`}>
      {tool.name}
      {args && <em> ({args})</em>}
      {tool.summary && <b> → {tool.summary}</b>}
    </span>
  );
}

export default function Chat({ api, onClose }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const abortRef = useRef(null);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    const onKey = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const patchLast = (change) =>
    setMessages((previous) => {
      const copy = previous.slice();
      copy[copy.length - 1] = change(copy[copy.length - 1]);
      return copy;
    });

  const handleEvent = (event) => {
    if (event.type === "token") {
      patchLast((m) => ({ ...m, content: m.content + event.text }));
    } else if (event.type === "reset") {
      patchLast((m) => ({ ...m, content: "" }));
    } else if (event.type === "tool_call") {
      patchLast((m) => ({
        ...m,
        tools: [...m.tools, { name: event.name, args: event.args, summary: null }],
      }));
    } else if (event.type === "tool_result") {
      patchLast((m) => {
        const tools = m.tools.slice();
        const index = tools.findIndex((t) => t.name === event.name && !t.summary);
        if (index >= 0) tools[index] = { ...tools[index], summary: event.summary };
        return { ...m, tools };
      });
    } else if (event.type === "notice") {
      patchLast((m) => ({ ...m, notice: event.text }));
    } else if (event.type === "done") {
      patchLast((m) => ({
        ...m,
        mode: event.mode,
        grounded: event.grounded,
        ungrounded: event.ungrounded,
        ms: event.ms,
      }));
    } else if (event.type === "error") {
      patchLast((m) => ({ ...m, content: event.text || "Something went wrong." }));
    }
  };

  const send = async (text) => {
    const message = (text ?? input).trim();
    if (!message || busy) return;

    const history = messages
      .filter((m) => m.content)
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.content }));

    setInput("");
    setBusy(true);
    setMessages((previous) => [
      ...previous,
      { role: "user", content: message },
      { role: "assistant", content: "", tools: [] },
    ]);

    abortRef.current = new AbortController();
    try {
      await streamChat(`${api}/chat`, { message, history }, handleEvent, abortRef.current.signal);
    } catch (error) {
      if (error.name !== "AbortError") {
        patchLast((m) => ({
          ...m,
          content:
            error.status === 429
              ? "You are sending messages too fast. Please wait a few seconds."
              : `Could not reach the assistant. ${error.message}`,
        }));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
    <div className="scrim chat-scrim" onClick={onClose} />
    <aside className="chat-panel" role="dialog" aria-label="FinOps Copilot">
      <div className="chat-head">
        <span className="chat-avatar" aria-hidden="true">
          <Icon name="agent" size={18} />
        </span>
        <div>
          <strong>FinOps Copilot</strong>
          <span>Answers from your live data. Read-only.</span>
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close chat">
          <Icon name="close" />
        </button>
      </div>

      <div className="chat-body">
        {messages.length === 0 && (
          <div className="chat-empty">
            <p>Ask about exceptions, payments, or why the AI decided something.</p>
            <div className="chat-suggestions">
              {SUGGESTIONS.map((suggestion) => (
                <button key={suggestion} onClick={() => send(suggestion)}>
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m, index) => (
          <div key={index} className={`chat-msg ${m.role}`}>
            {m.role === "assistant" && m.tools?.length > 0 && (
              <div className="tool-row">
                {m.tools.map((tool, i) => (
                  <ToolChip key={i} tool={tool} />
                ))}
              </div>
            )}

            {m.notice && <div className="chat-notice">{m.notice}</div>}

            {m.content ? (
              <Formatted text={m.content} />
            ) : (
              m.role === "assistant" && busy && index === messages.length - 1 && (
                <span className="chat-typing" aria-label="Thinking"><i /><i /><i /></span>
              )
            )}

            {m.grounded === false && (
              <div className="chat-warning">
                Some IDs in this answer were not found in the data ({m.ungrounded.join(", ")}). Please verify.
              </div>
            )}
            {m.mode && (
              <div className="chat-meta">
                {m.mode === "llm" ? "AI model" : "Rules"}, {m.ms} ms
                {m.grounded && ", checked against data"}
              </div>
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <form
        className="chat-input"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        <input
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder="Ask about your payments"
          maxLength={1000}
          disabled={busy}
        />
        <button type="submit" disabled={busy || !input.trim()}>
          Send
        </button>
      </form>
    </aside>
    </>
  );
}
