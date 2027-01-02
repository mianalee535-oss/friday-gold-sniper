import unittest
from datetime import datetime, timedelta, timezone

from friday2_regime_validation_cli import parse_archives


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


if __name__ == "__main__":
    unittest.main()
