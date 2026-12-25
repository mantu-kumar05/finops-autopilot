"""Tiny in-process metrics, exposed in Prometheus text format at GET /metrics.

Counters and a latency sum/count are enough to graph request rate, error rate and
average latency, and to see how often the LLM fails over to the rules fallback.
Single-process by design (same as the job runner and event bus).
"""
import threading
from collections import defaultdict

_lock = threading.Lock()
_counters: dict[tuple, float] = defaultdict(float)


def inc(name: str, value: float = 1.0, **labels) -> None:
    key = (name, tuple(sorted((k, str(v)) for k, v in labels.items())))
    with _lock:
        _counters[key] += value


def snapshot() -> dict:
    with _lock:
        return dict(_counters)


def reset() -> None:
    with _lock:
        _counters.clear()


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def render_prometheus() -> str:
    lines = []
    for (name, labels), value in sorted(snapshot().items()):
        if labels:
            label_text = ",".join(f'{k}="{_escape(v)}"' for k, v in labels)
            lines.append(f"{name}{{{label_text}}} {value:g}")
        else:
            lines.append(f"{name} {value:g}")
    return "\n".join(lines) + "\n"
