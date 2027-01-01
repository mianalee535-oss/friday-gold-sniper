"""Strict importer for dukascopy-node historical OHLC CSV exports.

The upstream export uses Unix milliseconds (UTC) for candle-open timestamps.
Price side must be declared as BID or ASK; no MID price is inferred.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from aura_market_data import MarketDataReport, validate_market_data
from aura_csv import CSVImportReport


_INTERVALS = {
    "M1": timedelta(minutes=1), "M5": timedelta(minutes=5),
    "M15": timedelta(minutes=15), "M30": timedelta(minutes=30),
    "H1": timedelta(hours=1), "H4": timedelta(hours=4),
    "D1": timedelta(days=1),
}
_REQUIRED = {"timestamp", "open", "high", "low", "close"}
_ALLOWED = _REQUIRED | {"volume"}


def import_dukascopy_csv(csv_text: str, *, instrument: str, interval: str,
                         price_side: str, as_of: str,
                         volume_provenance: str = "UNAVAILABLE") -> CSVImportReport:
    """Convert provider CSV to AURA candles and validate every record."""
    if (not isinstance(interval, str) or interval not in _INTERVALS
            or not isinstance(price_side, str) or price_side not in {"BID", "ASK"}):
        return CSVImportReport("UNAVAILABLE", (), None, 0,
                               ("Dukascopy import requires a supported interval and explicit BID/ASK side.",))
    if not isinstance(csv_text, str) or not csv_text.strip():
        return CSVImportReport("UNAVAILABLE", (), None, 0, ("CSV content is empty or invalid.",))
    try:
        reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
        headers = reader.fieldnames
        if (not headers or len(headers) != len(set(headers))
                or set(headers) - _ALLOWED or not _REQUIRED.issubset(set(headers))):
            return CSVImportReport("UNAVAILABLE", (), None, 0,
                                   ("Dukascopy CSV headers are missing, duplicated or unknown.",))
        if (not isinstance(volume_provenance, str)
                or volume_provenance not in {"TICK", "REAL", "BROKER", "UNAVAILABLE"}):
            return CSVImportReport("UNAVAILABLE", (), None, 0,
                                   ("Volume provenance label is invalid.",))
        if "volume" in headers and volume_provenance == "UNAVAILABLE":
            return CSVImportReport("UNAVAILABLE", (), None, 0,
                                   ("Volume column exists but its provenance was not declared.",))
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if None in row or any(row.get(key) is None for key in headers):
                return CSVImportReport("UNAVAILABLE", tuple(rows), None, len(rows),
                                       (f"CSV row {line_number} has missing or extra columns.",))
            try:
                timestamp_ms = int(row["timestamp"])
                if timestamp_ms < 0:
                    raise ValueError("negative timestamp")
                opened = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
            except (TypeError, ValueError, OverflowError, OSError):
                return CSVImportReport("UNAVAILABLE", tuple(rows), None, len(rows),
                                       (f"CSV row {line_number} has invalid UTC millisecond timestamp.",))
            parsed = {
                "open_time": opened.isoformat(),
                "close_time": (opened + _INTERVALS[interval]).isoformat(),
            }
            for key in ("open", "high", "low", "close"):
                try:
                    parsed[key] = float(row[key])
                except (TypeError, ValueError, OverflowError):
                    return CSVImportReport("UNAVAILABLE", tuple(rows), None, len(rows),
                                           (f"CSV row {line_number} has invalid {key}.",))
            if "volume" in headers:
                try:
                    parsed["volume"] = float(row["volume"])
                except (TypeError, ValueError, OverflowError):
                    return CSVImportReport("UNAVAILABLE", tuple(rows), None, len(rows),
                                           (f"CSV row {line_number} has invalid volume.",))
            rows.append(parsed)
    except (csv.Error, TypeError, ValueError, UnicodeError):
        return CSVImportReport("UNAVAILABLE", (), None, 0, ("Dukascopy CSV parsing failed.",))

    report = validate_market_data(
        rows, instrument=instrument, interval=interval, price_side=price_side,
        as_of=as_of, volume_provenance=volume_provenance)
    if report.state != "VERIFIED":
        return CSVImportReport("UNAVAILABLE", tuple(rows), report, len(rows), report.issues)
    return CSVImportReport(
        "VERIFIED", tuple(rows), report, len(rows),
        ("UTC millisecond timestamps converted to explicit candle-open/close times.",
         f"Price side preserved as {price_side}; no MID conversion was inferred."))
