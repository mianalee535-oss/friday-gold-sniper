"""A.U.R.A. volume-profile auction interaction observer.

Requires an independently provenance-tagged volume profile and two closed
candles. It describes value-area interaction only; it does not infer hidden
orders, institutional intent, or trade instructions.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping


@dataclass(frozen=True)
class AuctionReport:
    state: str
    classification: str | None
    direction: str
    value_area_low: float | None
    value_area_high: float | None
    point_of_control: float | None
    source_id: str | None
    reason: str
    research_only: bool = True


def _aware(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None
    try:
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def observe_auction_value(*, as_of: str, instrument: str, price_side: str,
                          previous_bar: Mapping, latest_bar: Mapping,
                          profile: Mapping) -> AuctionReport:
    """Classify latest closed price relative to a validated value-area profile."""
    if not isinstance(profile, Mapping):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None, None,
                             "Volume profile is missing or malformed.")
    source_id = profile.get("source_id")
    if (profile.get("source_status") != "VERIFIED"
            or not isinstance(source_id, str) or not source_id.strip()
            or not isinstance(profile.get("version"), str) or not profile["version"].strip()):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None,
                             source_id if isinstance(source_id, str) else None,
                             "Volume-profile provenance or version is not verified.")
    if (not isinstance(instrument, str) or not instrument.strip()
            or profile.get("instrument") != instrument
            or not isinstance(price_side, str) or price_side not in {"BID", "ASK", "MID"}
            or profile.get("price_side") != price_side):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None, source_id,
                             "Instrument or price-side metadata does not match.")
    if (not isinstance(profile.get("volume_provenance"), str)
            or profile.get("volume_provenance") not in {"TICK", "REAL", "BROKER"}):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None, source_id,
                             "Volume provenance is not supported.")
    now = _aware(as_of)
    published = _aware(profile.get("published_at"))
    period_start = _aware(profile.get("period_start"))
    period_end = _aware(profile.get("period_end"))
    if (now is None or published is None or period_start is None or period_end is None
            or period_start >= period_end or period_end > published or published > now):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None, source_id,
                             "Profile period or publication timestamps are invalid.")
    max_age = profile.get("max_age_seconds", 86400)
    if isinstance(max_age, bool) or not isinstance(max_age, int) or max_age <= 0:
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None, source_id,
                             "Profile freshness limit is invalid.")
    if (now - published).total_seconds() > max_age:
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None, source_id,
                             "Volume profile is stale.")
    low = profile.get("value_area_low")
    high = profile.get("value_area_high")
    poc = profile.get("point_of_control")
    total_volume = profile.get("total_volume")
    if (any(not _finite_number(x) for x in (low, high, poc, total_volume))
            or low >= high or not low <= poc <= high or total_volume <= 0):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", None, None, None, source_id,
                             "Value-area levels or volume are invalid.")
    if not isinstance(previous_bar, Mapping) or not isinstance(latest_bar, Mapping):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", low, high, poc, source_id,
                             "Two closed candle records are required.")
    previous_time = _aware(previous_bar.get("close_time"))
    latest_time = _aware(latest_bar.get("close_time"))
    if (previous_time is None or latest_time is None or previous_time >= latest_time
            or latest_time > now):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", low, high, poc, source_id,
                             "Candle chronology or close status is invalid.")
    previous_close = previous_bar.get("close")
    latest_close = latest_bar.get("close")
    latest_high = latest_bar.get("high")
    latest_low = latest_bar.get("low")
    if any(not _finite_number(x) for x in
           (previous_close, latest_close, latest_high, latest_low)):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", low, high, poc, source_id,
                             "Candle prices are malformed.")
    if latest_low > min(latest_close, latest_high) or latest_high < max(latest_close, latest_low):
        return AuctionReport("UNAVAILABLE", None, "NEUTRAL", low, high, poc, source_id,
                             "Latest candle OHLC is inconsistent.")

    if latest_close > high:
        classification = ("ACCEPTED_ABOVE_VALUE" if previous_close > high
                          else "TESTING_ABOVE_VALUE")
        direction = "BULLISH"
    elif latest_close < low:
        classification = ("ACCEPTED_BELOW_VALUE" if previous_close < low
                          else "TESTING_BELOW_VALUE")
        direction = "BEARISH"
    elif latest_high > high:
        classification, direction = "REJECTED_ABOVE_VALUE", "BEARISH"
    elif latest_low < low:
        classification, direction = "REJECTED_BELOW_VALUE", "BULLISH"
    else:
        classification, direction = "INSIDE_VALUE", "NEUTRAL"
    return AuctionReport(
        "VERIFIED", classification, direction, float(low), float(high), float(poc),
        source_id, "Classification uses supplied value-area levels and closed-candle prices only.")
