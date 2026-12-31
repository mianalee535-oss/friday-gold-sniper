import unittest
from datetime import date, datetime, timezone

from friday2_tick_spread_study import analyze_tick_spreads


class TickSpreadStudyTests(unittest.TestCase):
    @staticmethod
    def tick(minute, bid=2000.0, ask=2000.2):
        stamp = datetime(2026, 1, 1, 0, minute, tzinfo=timezone.utc)
        return {"timestamp": int(stamp.timestamp() * 1000),
                "bidPrice": bid, "askPrice": ask}

    def test_reports_paired_feed_spread_distribution_and_fail_closed_flags(self):
        report = analyze_tick_spreads(
            [self.tick(0, ask=2000.1), self.tick(1, ask=2000.2),
             self.tick(2, ask=2000.3)],
            date(2026, 1, 1), date(2026, 1, 2)
        )
        self.assertEqual(report["tick_count"], 3)
        self.assertEqual(report["observed_span_seconds"], 120.0)
        self.assertEqual(report["observed_utc_dates"], ["2026-01-01"])
        self.assertEqual(report["time_window_coverage"],
                         "OBSERVED_SPAN_ONLY_NOT_SESSION_ATTESTED")
        self.assertAlmostEqual(report["spread_price_points"]["median"], 0.2)
        self.assertAlmostEqual(report["spread_price_points"]["maximum"], 0.3)
        self.assertEqual(
            report["daily_spread_price_points"]["2026-01-01"]["tick_count"], 3
        )
        self.assertAlmostEqual(
            report["daily_spread_price_points"]["2026-01-01"]["p95"], 0.29
        )
        self.assertFalse(report["scope"]["broker_equivalence_attested"])
        self.assertFalse(report["scope"]["live_trading_approved"])

    def test_rejects_empty_or_non_array_payload(self):
        for payload in ([], {}, None):
            with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, "non-empty"):
                analyze_tick_spreads(payload)

    def test_rejects_ask_below_bid(self):
        with self.assertRaisesRegex(ValueError, "below bidPrice"):
            analyze_tick_spreads([self.tick(0, bid=2000.2, ask=2000.1)])

    def test_rejects_duplicate_or_out_of_order_ticks(self):
        row = self.tick(0)
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            analyze_tick_spreads([row, row])

    def test_rejects_invalid_prices_and_boolean_values(self):
        for row in (
            {**self.tick(0), "bidPrice": True},
            {**self.tick(0), "askPrice": float("nan")},
            {**self.tick(0), "bidPrice": 0},
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                analyze_tick_spreads([row])

    def test_enforces_requested_date_window(self):
        with self.assertRaisesRegex(ValueError, "precedes requested"):
            analyze_tick_spreads([self.tick(0)], date(2026, 1, 2), date(2026, 1, 3))
        with self.assertRaisesRegex(ValueError, "exclusive end"):
            analyze_tick_spreads([self.tick(0)], date(2026, 1, 1), date(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
