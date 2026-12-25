"""Hallucination check: every record ID the assistant mentions must exist in the data
the tools returned in this conversation turn (or in the user's own message)."""
import re

ID_PATTERN = re.compile(r"\b(?:EXC|PAY|CUS|MER|SET)_[A-Z0-9_]*\d{3,}\b")


def find_ungrounded_ids(answer: str, evidence: list[str], user_text: str = "") -> list[str]:
    haystack = "\n".join(evidence) + "\n" + user_text
    seen, bad = set(), []
    for match in ID_PATTERN.findall(answer or ""):
        if match in seen:
            continue
        seen.add(match)
        if match not in haystack:
            bad.append(match)
    return bad
