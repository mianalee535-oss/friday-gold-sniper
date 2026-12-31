"""Free, fail-closed USD high-impact economic-news calendar adapter.

Provider: ShowMyTrades public economic calendar (no key; 15-minute cache).
This module only classifies the news window. It never authorizes a trade.
"""
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_URL = "https://showmytrades.com/api/public/calendar/v1"
PRE_EVENT_MINUTES = 30
POST_EVENT_MINUTES = 30
MAX_RESPONSE_BYTES = 1_000_000
MAX_CLOCK_SKEW_SECONDS = 300


def assess_news_payload(payload, now, pre_minutes=PRE_EVENT_MINUTES,
                        post_minutes=POST_EVENT_MINUTES):
    """Validate provider data and return CLEAR/BLOCKED/UNAVAILABLE."""
    unavailable = lambda reason: {
        "status": "UNAVAILABLE", "news_checked_at": None,
        "event_count": 0, "reason": reason,
    }
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return unavailable("Timezone-aware local scan time required")
    if (not isinstance(pre_minutes, int) or isinstance(pre_minutes, bool)
            or not isinstance(post_minutes, int) or isinstance(post_minutes, bool)
            or pre_minutes < 0 or post_minutes < 0
            or pre_minutes > 240 or post_minutes > 240):
        return unavailable("Invalid news protection window")
    if not isinstance(payload, dict):
        return unavailable("Calendar response is not an object")
    server_time = payload.get("server_time")
    events = payload.get("events")
    if (not isinstance(server_time, int) or isinstance(server_time, bool)
            or server_time <= 0 or not isinstance(events, list)):
        return unavailable("Calendar response is missing server clock or events")
    checked = datetime.fromtimestamp(server_time, timezone.utc)
    skew = abs((now.astimezone(timezone.utc) - checked).total_seconds())
    if skew > MAX_CLOCK_SKEW_SECONDS:
        return unavailable("Calendar server clock is stale or out of sync")
    now_ts = server_time
    relevant = []
    for event in events:
        if not isinstance(event, dict):
            return unavailable("Calendar contains a malformed event")
        currency = event.get("currency")
        impact = event.get("impact")
        ts = event.get("ts")
        title = event.get("title")
        status = event.get("status", "scheduled")
        if currency not in {"USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "CNY"}:
            return unavailable("Calendar contains an invalid currency")
        if impact not in {"high", "medium", "low", "holiday"}:
            return unavailable("Calendar contains an invalid impact level")
        if not isinstance(ts, int) or isinstance(ts, bool) or ts <= 0:
            return unavailable("Calendar contains an invalid event timestamp")
        if not isinstance(title, str) or not title.strip():
            return unavailable("Calendar contains an event without a title")
        if status not in {"scheduled", "moved", "tentative"}:
            return unavailable("Calendar contains an unknown event status")
        if currency == "USD" and impact == "high":
            delta = ts - now_ts
            if -post_minutes * 60 <= delta <= pre_minutes * 60:
                relevant.append({
                    "title": title.strip(), "currency": currency,
                    "impact": impact, "status": status, "ts": ts,
                    "minutes_until": round(delta / 60, 1),
                    "confidence": event.get("confidence", "unknown"),
                })
    return {
        "status": "BLOCKED" if relevant else "CLEAR",
        "news_checked_at": checked.isoformat(),
        "event_count": len(relevant),
        "events": relevant,
        "reason": ("USD high-impact event is within the protection window"
                   if relevant else "No USD high-impact event in the protection window"),
        "provider": "ShowMyTrades",
        "provider_cache_minutes": 15,
        "pre_event_minutes": pre_minutes,
        "post_event_minutes": post_minutes,
    }


def fetch_economic_news(now, timeout_seconds=10):
    """Fetch current/two-day USD calendar; any network/schema issue fails closed."""
    try:
        if not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
            raise ValueError("Invalid HTTP timeout")
        query = urllib.parse.urlencode({
            "currency": "USD", "impact": "high", "days": 2, "format": "json"
        })
        request = urllib.request.Request(
            API_URL + "?" + query,
            headers={"Accept": "application/json", "User-Agent": "FRIDAY2-read-only/1.0"},
        )
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise ValueError("Calendar HTTP status is not 200")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Calendar response exceeds size limit")
        payload = json.loads(raw.decode("utf-8"))
        return assess_news_payload(payload, now)
    except Exception as exc:
        return {
            "status": "UNAVAILABLE", "news_checked_at": None,
            "event_count": 0,
            "reason": "Economic calendar fetch/validation failed: " + str(exc)[:240],
            "provider": "ShowMyTrades",
        }
