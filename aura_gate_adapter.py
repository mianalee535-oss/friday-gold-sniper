"""Conservative assembly of AURA's critical gate states."""
from __future__ import annotations

from typing import Any


def assemble_gate_statuses(market_data: Any, session: Any, news: Any,
                           execution_state: str = "UNAVAILABLE") -> dict[str, str]:
    """Map verified reports to gate labels without promoting missing evidence."""
    market_state = getattr(market_data, "state", None)
    market_gate = "VERIFIED" if market_state == "VERIFIED" else "UNAVAILABLE"

    session_state = getattr(session, "state", None)
    session_open = getattr(session, "is_open", None)
    if session_state != "VERIFIED" or not isinstance(session_open, bool):
        session_gate = "UNAVAILABLE"
    else:
        session_gate = "VERIFIED" if session_open else "BLOCKED"

    news_state = getattr(news, "state", None)
    news_blocked = getattr(news, "blocked", None)
    if news_state != "VERIFIED" or not isinstance(news_blocked, bool):
        news_gate = "UNAVAILABLE"
    else:
        news_gate = "BLOCKED" if news_blocked else "VERIFIED"

    if not isinstance(execution_state, str) or execution_state not in {"VERIFIED", "BLOCKED"}:
        execution_gate = "UNAVAILABLE"
    else:
        execution_gate = execution_state
    return {
        "market_data": market_gate,
        "session": session_gate,
        "news": news_gate,
        "execution": execution_gate,
    }
