import json


def sse(event: dict) -> str:
    """One Server-Sent Event frame for the chat stream."""
    return f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"
