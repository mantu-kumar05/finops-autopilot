"""Rules assistant: answers common questions with no LLM at all.

Used when no API key is set or the model is down, so the chat box always works.
Every sentence is built from tool results, so it cannot invent facts.
"""
import re

from app.chat.tools import execute_tool

EXC_ID = re.compile(r"\bEXC_[A-Z0-9_]*\d{3,}\b", re.I)
PAY_ID = re.compile(r"\bPAY_\d{3,}\b", re.I)

HELP = ("I can answer from your live data. Try:\n"
        "- Give me a summary\n- Show critical exceptions\n- What are the biggest open exceptions?\n"
        "- Explain the auto-resolve policy\n- How is the AI agent doing?\n"
        "- Break down payments by processor\n- Tell me about PAY_000016")


def route(message: str) -> list[tuple[str, dict]]:
    """Pick which tool(s) answer this message."""
    text = message.lower()
    if m := EXC_ID.search(message):
        return [("get_exception_details", {"exception_id": m.group(0).upper()})]
    if m := PAY_ID.search(message):
        return [("get_payment", {"payment_id": m.group(0).upper()})]
    if re.search(r"polic|guardrail|auto[- ]?resolve|threshold|why .*escalat", text):
        return [("explain_policy", {})]
    if re.search(r"stat|agent|decision|accura|agreement|overrid|human", text):
        return [("get_agent_stats", {})]
    if re.search(r"break ?down|group|per |by (processor|currency|status|merchant)", text):
        group = next((g for g in ("processor", "currency", "merchant") if g in text), "status")
        return [("payments_breakdown", {"group_by": "merchant_id" if group == "merchant" else group})]
    if re.search(r"exception|critical|high|medium|open|review|missing|mismatch|resolved", text):
        args: dict = {"sort_by": "difference" if re.search(r"big|large|top|worst|highest", text) else "newest"}
        for sev in ("critical", "high", "medium"):
            if sev in text:
                args["severity"] = sev.upper()
        if "in review" in text or "under review" in text:
            args["status"] = "IN_REVIEW"
        elif "resolved" in text:
            args["status"] = "RESOLVED"
        elif "open" in text:
            args["status"] = "OPEN"
        if "missing" in text:
            args["exception_type"] = "MISSING_SETTLEMENT"
        elif "mismatch" in text:
            args["exception_type"] = "SETTLEMENT_MISMATCH"
        return [("list_exceptions", args)]
    if re.search(r"summar|overview|how many|total|count|dashboard|status|health", text):
        return [("get_dashboard_summary", {})]
    return []


def _money(value) -> str:
    return "-" if value is None else f"{value:,.2f}"


def _exc_line(e: dict) -> str:
    cur = f" {e['currency']}" if e.get("currency") else ""
    return (f"- {e['exception_id']}: {e['severity']} {e['exception_type']}, status {e['status']}, "
            f"expected {_money(e['expected_amount'])}{cur}, difference {_money(e['difference'])}{cur}")


def render(name: str, result: dict) -> str:
    if "error" in result:
        return f"I could not find that: {result['error']}."
    if name == "get_dashboard_summary":
        sev = result["by_severity"]
        return (f"There are {result['total_payments']} payments and {result['settlements']} settlements. "
                f"{result['exceptions']} exceptions were found, {result['open_exceptions']} still open "
                f"(critical {sev.get('CRITICAL', 0)}, high {sev.get('HIGH', 0)}, medium {sev.get('MEDIUM', 0)}). "
                f"By status: {', '.join(f'{k} {v}' for k, v in sorted(result['by_status'].items())) or 'none'}.")
    if name == "list_exceptions":
        rows = result["exceptions"]
        if not rows:
            return "No exceptions match that filter."
        return f"Found {result['count']} exceptions:\n" + "\n".join(_exc_line(e) for e in rows)
    if name == "get_exception_details":
        e, p, s = result["exception"], result.get("payment"), result.get("settlement")
        lines = [f"{e['exception_id']} is a {e['severity']} {e['exception_type']} with status {e['status']}.",
                 f"Expected {_money(e['expected_amount'])}, received {_money(e['actual_amount'])}, "
                 f"difference {_money(e['difference'])}."]
        if p:
            lines.append(f"Payment {p['payment_id']}: {_money(p['amount'])} {p['currency']} via {p['processor']}.")
        lines.append("A settlement record exists." if s else "No settlement record exists yet.")
        for d in result["ai_decisions"][:1]:
            lines.append(f"Latest AI decision: {d['final_action']} ({d['source']}, confidence "
                         f"{d['confidence']:.0%}). {d['explanation']}")
        for r in result["human_reviews"][:1]:
            lines.append(f"A human {r['verdict']} it.")
        return "\n".join(lines)
    if name == "get_payment":
        p = result["payment"]
        lines = [f"Payment {p['payment_id']}: {_money(p['amount'])} {p['currency']}, status {p['status']}, "
                 f"processor {p['processor']}."]
        lines.append("It has a settlement." if result.get("settlement") else "It has no settlement yet.")
        for e in result["exceptions"]:
            lines.append(f"Exception {e['exception_id']} ({e['severity']}, {e['status']}).")
        return "\n".join(lines)
    if name == "get_agent_stats":
        h = result["human_review"]
        rate = f"{h['agreement_rate']:.0%}" if h["agreement_rate"] is not None else "not enough reviews yet"
        return (f"The agent made {result['total_decisions']} decisions "
                f"(by action: {result['by_action'] or 'none'}; by source: {result['by_source'] or 'none'}). "
                f"Guardrails overrode the model {result['policy_overrides']} times. "
                f"Humans reviewed {h['reviewed']} decisions; agreement with the AI: {rate}.")
    if name == "payments_breakdown":
        rows = result["groups"]
        body = "\n".join(f"- {r['key']}: {r['count']} payments, total {_money(r['total_amount'])}" for r in rows)
        return f"Payments by {result['group_by']}:\n{body}" + (f"\nNote: {result['note']}" if result.get("note") else "")
    if name == "explain_policy":
        return ("The AI only recommends; code decides. Auto-resolve needs ALL of: "
                f"confidence at least {result['min_confidence']}, amount at most {result['max_amount']:g} USD, "
                f"difference at most {result['max_difference']:g} USD (other currencies are converted first), "
                f"{result['severity']}, "
                "the anomaly detector calling it normal, and a settlement record. Otherwise it is escalated.")
    return "Done."


def answer(message: str, repo):
    """Returns (steps, text). steps = [(tool, args, result)]."""
    steps = []
    for name, args in route(message):
        steps.append((name, args, execute_tool(name, args, repo)))
    if not steps:
        return steps, HELP
    return steps, "\n".join(render(n, r) for n, _, r in steps)
