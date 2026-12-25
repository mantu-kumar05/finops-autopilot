import { useEffect, useRef, useState } from "react";

const TYPES = ["decision", "review", "job"];

/**
 * Subscribe to the server's live event stream. EventSource reconnects by itself
 * and resumes from the last event id, so a sleeping free-tier server is fine.
 */
export function useLiveEvents(url, onEvent) {
  const [items, setItems] = useState([]);
  const [connected, setConnected] = useState(false);
  const handler = useRef(onEvent);

  useEffect(() => {
    handler.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    if (typeof EventSource === "undefined") return undefined;
    const source = new EventSource(url);

    source.onopen = () => setConnected(true);
    source.onerror = () => setConnected(false);

    const listeners = TYPES.map((type) => {
      const fn = (message) => {
        let event;
        try {
          event = JSON.parse(message.data);
        } catch {
          return;
        }
        setItems((previous) => [event, ...previous].slice(0, 30));
        if (handler.current) handler.current(event);
      };
      source.addEventListener(type, fn);
      return [type, fn];
    });

    return () => {
      listeners.forEach(([type, fn]) => source.removeEventListener(type, fn));
      source.close();
    };
  }, [url]);

  return { items, connected };
}
