"""Strict CSV ingestion for AURA historical OHLC research archives.

No timezone, price side, instrument, interval, or volume provenance is inferred.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any

from aura_market_data import MarketDataReport, validate_market_data


_REQUIRED = {"open_time", "close_time", "open", "high", "low", "close"}
_ALLOWED = _REQUIRED | {"volume"}


@dataclass(frozen=True)
class CSVImportReport:
    state: str
    candles: tuple[dict, ...]
    market_data_report: MarketDataReport | None
    rows_read: int
    issues: tuple[str, ...]
    research_only: bool = True


def import_candle_csv(csv_text: str, *, instrument: str, interval: str,
                      price_side: str, as_of: str,
                      volume_provenance: str = "UNAVAILABLE") -> CSVImportReport:
    """Parse a strict OHLC CSV and pass every row through the integrity gate."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        return CSVImportReport("UNAVAILABLE", (), None, 0, ("CSV content is empty or invalid.",))
    try:
        reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
        headers = reader.fieldnames
        if (not headers or len(headers) != len(set(headers))
                or set(headers) - _ALLOWED or not _REQUIRED.issubset(set(headers))):
            return CSVImportReport(
                "UNAVAILABLE", (), None, 0,
                ("CSV headers must uniquely contain open_time, close_time, open, high, low and close; only volume is optional.",))
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if None in row or any(row.get(key) is None for key in headers):
                return CSVImportReport("UNAVAILABLE", tuple(rows), None, len(rows),
                                       (f"CSV row {line_number} has missing or extra columns.",))
            parsed = {
                "open_time": row["open_time"],
                "close_time": row["close_time"],
            }
            for key in ("open", "high", "low", "close"):
                try:
                    parsed[key] = float(row[key])
                except (TypeError, ValueError, OverflowError):
                    return CSVImportReport("UNAVAILABLE", tuple(rows), None, len(rows),
                                           (f"CSV row {line_number} has invalid {key}.",))
            if "volume" in headers:
                raw_volume = row.get("volume", "")
                if raw_volume.strip():
                    try:
                        parsed["volume"] = float(raw_volume)
                    except (TypeError, ValueError, OverflowError):
                        return CSVImportReport("UNAVAILABLE", tuple(rows), None, len(rows),
                                               (f"CSV row {line_number} has invalid volume.",))
                else:
                    parsed["volume"] = None
            rows.append(parsed)
    except (csv.Error, TypeError, ValueError, UnicodeError):
        return CSVImportReport("UNAVAILABLE", (), None, 0, ("CSV parsing failed.",))

    report = validate_market_data(
        rows, instrument=instrument, interval=interval, price_side=price_side,
        as_of=as_of, volume_provenance=volume_provenance)
    if report.state != "VERIFIED":
        return CSVImportReport("UNAVAILABLE", tuple(rows), report, len(rows), report.issues)
    return CSVImportReport(
        "VERIFIED", tuple(rows), report, len(rows),
        ("CSV parsed without inferring timezone, price side, interval or volume provenance.",))
