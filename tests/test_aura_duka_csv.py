"""Tests for Dukascopy historical CSV conversion and integrity validation."""
import unittest
from datetime import datetime, timedelta, timezone

from aura_duka_csv import import_dukascopy_csv


def raw_csv(n=2, volume=False):
    headers = "timestamp,open,high,low,close" + (",volume" if volume else "")
    rows = [headers]
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    for i in range(n):
        ms = int((start + timedelta(minutes=15 * i)).timestamp() * 1000)
        row = f"{ms},100,101,99,100.5" + (",12" if volume else "")
        rows.append(row)
    return "\n".join(rows) + "\n"


def load(text, **overrides):
    args = {
        "instrument": "XAUUSD", "interval": "M15", "price_side": "BID",
        "as_of": "2027-01-01T00:30:00Z", "volume_provenance": "UNAVAILABLE",
    }
    args.update(overrides)
    return import_dukascopy_csv(text, **args)


class AURADukascopyCSVTests(unittest.TestCase):
    def test_valid_utc_millisecond_export_imports(self):
        result = load(raw_csv())
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.candles[0]["open_time"], "2027-01-01T00:00:00+00:00")
        self.assertEqual(result.candles[0]["close_time"], "2027-01-01T00:15:00+00:00")

    def test_ask_side_is_preserved(self):
        result = load(raw_csv(), price_side="ASK")
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.market_data_report.price_side, "ASK")

    def test_mid_side_is_not_inferred(self):
        self.assertEqual(load(raw_csv(), price_side="MID").state, "UNAVAILABLE")

    def test_invalid_interval_fails_closed(self):
        self.assertEqual(load(raw_csv(), interval="M2").state, "UNAVAILABLE")

    def test_invalid_timestamp_fails_closed(self):
        self.assertEqual(load("timestamp,open,high,low,close\nbad,100,101,99,100\n").state,
                         "UNAVAILABLE")

    def test_negative_timestamp_fails_closed(self):
        self.assertEqual(load("timestamp,open,high,low,close\n-1,100,101,99,100\n").state,
                         "UNAVAILABLE")

    def test_invalid_ohlc_fails_closed(self):
        self.assertEqual(load(raw_csv().replace(",101,99,", ",98,99,")).state,
                         "UNAVAILABLE")

    def test_duplicate_timestamp_fails_closed(self):
        source = raw_csv(2)
        first = source.splitlines()[1]
        second = source.splitlines()[2]
        parts = second.split(",")
        parts[0] = first.split(",")[0]
        self.assertEqual(load(source.splitlines()[0] + "\n" + first + "\n" +
                              ",".join(parts) + "\n").state, "UNAVAILABLE")

    def test_volume_requires_explicit_provenance(self):
        self.assertEqual(load(raw_csv(volume=True)).state, "UNAVAILABLE")

    def test_volume_imports_when_provenance_is_declared(self):
        result = load(raw_csv(volume=True), volume_provenance="BROKER")
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.candles[0]["volume"], 12.0)

    def test_future_candle_fails_closed(self):
        self.assertEqual(load(raw_csv(), as_of="2026-12-31T23:59:00Z").state,
                         "UNAVAILABLE")

    def test_unhashable_interval_fails_closed(self):
        self.assertEqual(load(raw_csv(), interval=[]).state, "UNAVAILABLE")

    def test_unhashable_price_side_fails_closed(self):
        self.assertEqual(load(raw_csv(), price_side=[]).state, "UNAVAILABLE")

    def test_unhashable_volume_provenance_fails_closed(self):
        self.assertEqual(load(raw_csv(), volume_provenance=[]).state, "UNAVAILABLE")

    def test_unknown_header_fails_closed(self):
        self.assertEqual(load(raw_csv().replace("close", "close,spread")).state,
                         "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
