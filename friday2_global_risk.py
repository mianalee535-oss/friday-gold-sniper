"""Fail-closed global session/news risk gate for fresh F.R.I.D.A.Y. entries.

No calendar or session provider is assumed. Callers must supply verified,
timezone-aware context; missing or stale context blocks new entries.
"""
from datetime import datetime, timezone
from typing import Optional


def assess_global_risk(
    now: datetime,
    session_status: str = "UNAVAILABLE",
    news_status: str = "UNAVAILABLE",
    news_checked_at: Optional[str] = None,
    max_news_age_minutes: float = 30.0,
    news_coverage_attested: bool = False,
) -> dict:
    """Return CLEAR only when session is OPEN and fresh news status is CLEAR."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "Timezone-aware scan time required"}
    if not isinstance(news_coverage_attested, bool):
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "News coverage attestation flag must be boolean"}
    if session_status not in ("OPEN", "CLOSED", "UNAVAILABLE"):
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "Invalid session status"}
    if news_status not in ("CLEAR", "BLOCKED", "UNAVAILABLE"):
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "Invalid news status"}
    if (not isinstance(max_news_age_minutes, (int, float))
            or isinstance(max_news_age_minutes, bool)
            or max_news_age_minutes <= 0
            or max_news_age_minutes != max_news_age_minutes
            or abs(max_news_age_minutes) == float("inf")):
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "Invalid news freshness limit"}
    if session_status != "OPEN":
        return {"status": "BLOCKED" if session_status == "CLOSED" else "UNAVAILABLE",
                "allow_new_entries": False,
                "reason": "Trading session is closed" if session_status == "CLOSED"
                else "Verified trading-session status is unavailable"}
    if news_status == "BLOCKED":
        return {"status": "BLOCKED", "allow_new_entries": False,
                "reason": "High-impact news risk is active"}
    if news_status != "CLEAR":
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "Verified high-impact news status is unavailable"}
    if not news_coverage_attested:
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "Economic-news source coverage is not independently attested"}
    if not isinstance(news_checked_at, str):
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "News status has no verification timestamp"}
    try:
        checked = datetime.fromisoformat(news_checked_at.replace("Z", "+00:00"))
        if checked.tzinfo is None or checked.utcoffset() is None:
            raise ValueError("timezone missing")
    except (TypeError, ValueError):
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "News verification timestamp is invalid"}
    age = (now.astimezone(timezone.utc) - checked.astimezone(timezone.utc)).total_seconds() / 60
    if age < 0:
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "News verification timestamp is in the future"}
    if age > max_news_age_minutes:
        return {"status": "UNAVAILABLE", "allow_new_entries": False,
                "reason": "News verification is stale",
                "news_age_minutes": round(age, 1)}
    return {"status": "CLEAR", "allow_new_entries": True,
            "reason": "Session is open and high-impact news status is fresh and clear",
            "news_age_minutes": round(age, 1)}
