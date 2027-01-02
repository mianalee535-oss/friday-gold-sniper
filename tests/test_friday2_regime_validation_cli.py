import unittest
from datetime import datetime, timedelta, timezone

from friday2_regime_validation_cli import parse_archives, summarize_multitimeframe_alignment


def rows(n=65):
    result = []
    price = 2000.0
    for i in range(n):
        previous = price
        price += 0.1
        stamp = (datetime(2027, 1, 1, tzinfo=timezone.utc)
                 + timedelta(minutes=5 * i)).isoformat()
        result.append({
            "datetime": stamp, "open": previous,
            "high": max(previous, price) + 0.1,
            "low": min(previous, price) - 0.1, "close": price,
        })
    return result


class RegimeValidationCLITests(unittest.TestCase):
    def test_parse_supported_timeframes(self):
        parsed = parse_archives({"M5": rows(), "H1": rows()})
        self.assertEqual(set(parsed), {"M5", "H1"})
        self.assertEqual(len(parsed["M5"]), 65)

    def test_ignores_unrelated_dataset_keys(self):
        parsed = parse_archives({"M5": rows(), "metadata": {"source": "test"}})
        self.assertEqual(set(parsed), {"M5"})

    def test_rejects_missing_supported_timeframes(self):
        with self.assertRaises(ValueError):
            parse_archives({"metadata": {}})

    def test_rejects_naive_timestamp(self):
        payload = {"M5": rows()}
        payload["M5"][0]["datetime"] = "2027-01-01T00:00:00"
        with self.assertRaises(ValueError):
            parse_archives(payload)

    def test_rejects_boolean_ohlc(self):
        payload = {"M5": rows()}
        payload["M5"][0]["open"] = True
        with self.assertRaises(ValueError):
            parse_archives(payload)

    def test_multitimeframe_conflict_is_reported(self):
        stamp = "2027-01-01T00:00:00+00:00"
        result = summarize_multitimeframe_alignment({
            "M5": {"status": "READY", "samples": [
                {"decision_time": stamp, "predicted_direction": "BULLISH"}]},
            "H1": {"status": "READY", "samples": [
                {"decision_time": stamp, "predicted_direction": "BEARISH"}]},
        })
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["conflict_count"], 1)
        self.assertEqual(result["conflict_rate"], 1.0)

    def test_multitimeframe_missing_archive_fails_closed(self):
        result = summarize_multitimeframe_alignment({
            "M5": {"status": "READY", "samples": []},
            "H1": {"status": "UNAVAILABLE", "samples": []},
        })
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["unavailable_timeframes"], ["H1"])

    def test_multitimeframe_no_shared_timestamps_is_not_scored(self):
        result = summarize_multitimeframe_alignment({
            "M5": {"status": "READY", "samples": [
                {"decision_time": "2027-01-01T00:00:00+00:00",
                 "predicted_direction": "BULLISH"}]},
            "H1": {"status": "READY", "samples": [
                {"decision_time": "2027-01-01T01:00:00+00:00",
                 "predicted_direction": "BEARISH"}]},
        })
        self.assertEqual(result["status"], "INSUFFICIENT_OVERLAP")
        self.assertIsNone(result["conflict_rate"])


if __name__ == "__main__":
    unittest.main()
