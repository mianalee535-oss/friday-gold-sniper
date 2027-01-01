"""Tests for exact Muscat Asian-window completeness diagnostics."""
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from friday2_core import Candle
from friday2_asian_windows import compare_asian_windows

TZ = ZoneInfo("Asia/Muscat")


def bars(start, count):
    rows = []
    for i in range(count):
        p = 2000 + i * 0.01
        rows.append(Candle((start + timedelta(minutes=5*i)).isoformat(),
                           p, p + 0.5, p - 0.5, p + 0.1))
    return rows


class AsianWindowTests(unittest.TestCase):
    def test_compares_both_windows_with_exact_expected_bar_counts(self):
        rows = bars(datetime(2027, 1, 1, 0, 0, tzinfo=TZ), 144)
        out = compare_asian_windows(rows)
        provisional = out["windows"]["PROVISIONAL_00_08"]
        user_window = out["windows"]["USER_08_12"]
        self.assertEqual(provisional["expected_m5_bars"], 96)
        self.assertEqual(user_window["expected_m5_bars"], 48)
        self.assertTrue(provisional["complete"])
        self.assertTrue(user_window["complete"])
        self.assertEqual(provisional["observed_m5_bars"], 96)
        self.assertEqual(user_window["observed_m5_bars"], 48)

    def test_missing_bar_blocks_only_affected_window(self):
        rows = bars(datetime(2027, 1, 1, 0, 0, tzinfo=TZ), 144)
        del rows[96 + 12]
        out = compare_asian_windows(rows)
        self.assertTrue(out["windows"]["PROVISIONAL_00_08"]["complete"])
        self.assertFalse(out["windows"]["USER_08_12"]["complete"])
        self.assertEqual(out["windows"]["USER_08_12"]["missing_m5_bars"], 1)

    def test_window_is_not_complete_before_last_candle_closes(self):
        rows = bars(datetime(2027, 1, 1, 8, 0, tzinfo=TZ), 47)
        out = compare_asian_windows(rows)
        report = out["windows"]["USER_08_12"]
        self.assertFalse(report["complete"])
        self.assertEqual(report["observed_m5_bars"], 47)
        self.assertFalse(report["last_expected_candle_closed"])

    def test_rejects_naive_timestamp_and_out_of_order_data(self):
        naive = [Candle("2027-01-01T08:00:00", 2000, 2001, 1999, 2000)]
        with self.assertRaises(ValueError):
            compare_asian_windows(naive)
        rows = bars(datetime(2027, 1, 1, 8, 0, tzinfo=TZ), 3)
        with self.assertRaises(ValueError):
            compare_asian_windows([rows[1], rows[0], rows[2]])

    def test_reports_ranges_separately_and_never_attests_session(self):
        rows = bars(datetime(2027, 1, 1, 0, 0, tzinfo=TZ), 144)
        out = compare_asian_windows(rows)
        a = out["windows"]["PROVISIONAL_00_08"]
        b = out["windows"]["USER_08_12"]
        self.assertIsNotNone(a["range_points"])
        self.assertIsNotNone(b["range_points"])
        self.assertNotEqual(a["high"], b["high"])
        self.assertIn("NOT_ATTESTED", a["attestation"])
        self.assertFalse(out["live_trading_approved"])


if __name__ == "__main__":
    unittest.main()
