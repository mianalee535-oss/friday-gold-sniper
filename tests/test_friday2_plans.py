import unittest
from datetime import datetime, timedelta, timezone
import random

from friday2_core import detect_order_blocks, detect_supply_demand_zones
from friday2_plans import _nearest_plan_a_opposing_zone

from friday2_core import Candle
from friday2_plans import detect_plan_a, detect_plan_b, detect_plan_c


class PlanAOpposingZoneOptimizationTests(unittest.TestCase):
    def test_suffix_index_matches_legacy_nearest_zone_selection(self):
        for seed in range(20):
            rng = random.Random(seed)
            rows = []
            price = 2000.0
            for index in range(180):
                opn = price
                close = opn + rng.uniform(-2.0, 2.0)
                high = max(opn, close) + rng.uniform(0.0, 1.5)
                low = min(opn, close) - rng.uniform(0.0, 1.5)
                stamp = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=15 * index)
                rows.append(Candle(stamp.isoformat(), opn, high, low, close))
                price = close

            atr_value = 2.0
            zones = (detect_supply_demand_zones(rows, "M15", atr_value)
                     + detect_order_blocks(rows, "M15", atr_value))
            for direction, entry in (("BUY", 2000.0), ("SELL", 2000.0)):
                if direction == "BUY":
                    eligible = [z for z in zones if z.kind in ("SUPPLY", "BEAR_OB")
                                and not z.invalidated and z.low > entry]
                    expected = min(eligible, key=lambda z: z.low) if eligible else None
                else:
                    eligible = [z for z in zones if z.kind in ("DEMAND", "BULL_OB")
                                and not z.invalidated and z.high < entry]
                    expected = max(eligible, key=lambda z: z.high) if eligible else None
                actual = _nearest_plan_a_opposing_zone(rows, "M15", atr_value,
                                                       direction, entry)
                if expected is None:
                    self.assertIsNone(actual, (seed, direction))
                else:
                    self.assertIsNotNone(actual, (seed, direction))
                    self.assertEqual(
                        (actual.kind, actual.low, actual.high, actual.formed_at,
                         actual.confirmed_at),
                        (expected.kind, expected.low, expected.high, expected.formed_at,
                         expected.confirmed_at),
                        (seed, direction),
                    )


class PlanCTests(unittest.TestCase):
    @staticmethod
    def candle(hour, minute, opn, high, low, close):
        # Muscat 08:00 is 04:00 UTC.
        stamp = datetime(2026, 1, 5, hour, minute, tzinfo=timezone.utc).isoformat()
        return Candle(stamp, opn, high, low, close)

    def range_rows(self):
        return [
            self.candle(4, 0, 2004, 2008, 2002, 2006),
            self.candle(5, 0, 2006, 2010, 2004, 2008),
            self.candle(6, 0, 2008, 2009, 2001, 2003),
            self.candle(7, 0, 2003, 2007, 2000, 2005),
        ]

    def test_plan_c_ignores_older_local_days_when_building_latest_session(self):
        old_day = Candle(
            datetime(2026, 1, 4, 4, 0, tzinfo=timezone.utc).isoformat(),
            2100, 2200, 1900, 2150
        )
        rows = [old_day] + self.range_rows()
        rows.append(self.candle(8, 0, 2002, 2004, 1999.8, 2003))
        result = detect_plan_c(rows)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["range_high"], 2010)
        self.assertEqual(result["range_low"], 2000)

    def test_buy_lower_edge_rejection_targets_midpoint(self):
        rows = self.range_rows()
        rows.append(self.candle(8, 0, 2002, 2004, 1999.8, 2003))
        result = detect_plan_c(rows)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["range_high"], 2010)
        self.assertEqual(result["range_low"], 2000)
        self.assertEqual(result["range_midpoint"], 2005)
        self.assertEqual(result["target1"], 2005)
        self.assertEqual(result["session_timezone"], "Asia/Muscat")

    def test_sell_upper_edge_rejection_targets_midpoint(self):
        rows = self.range_rows()
        rows.append(self.candle(8, 0, 2008, 2010.2, 2006, 2007))
        result = detect_plan_c(rows)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "SELL")
        self.assertEqual(result["target1"], 2005)

    def test_range_not_complete_before_noon_muscat(self):
        result = detect_plan_c(self.range_rows())
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("not completed", result["reason"])

    def test_touch_without_rejection_does_not_qualify(self):
        rows = self.range_rows()
        rows.append(self.candle(8, 0, 2002, 2008, 1999.8, 2007))
        result = detect_plan_c(rows)
        self.assertEqual(result["status"], "WAIT")

    def test_confirmed_range_breakout_deactivates_plan_c_and_marks_plan_b_eligible(self):
        rows = self.range_rows()
        rows.append(self.candle(8, 0, 2010, 2013, 2009, 2012))
        result = detect_plan_c(rows)
        self.assertEqual(result["status"], "INACTIVE")
        self.assertEqual(result["next_plan_eligible"], "B")

    def test_range_width_outside_limits_rejected(self):
        rows = [
            self.candle(4, 0, 2000, 2025, 1999, 2010),
            self.candle(5, 0, 2010, 2011, 2000, 2005),
            self.candle(6, 0, 2005, 2010, 2001, 2006),
            self.candle(7, 0, 2006, 2010, 2000, 2005),
            self.candle(8, 0, 2002, 2004, 1999, 2003),
        ]
        result = detect_plan_c(rows)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("width", result["reason"])

    def test_invalid_session_configuration_fails_closed(self):
        result = detect_plan_c(self.range_rows() + [self.candle(8, 0, 2002, 2004, 1999, 2003)],
                               range_start="12:00", range_end="08:00")
        self.assertEqual(result["status"], "WAIT")



    def test_scanner_mode_rejects_incomplete_five_minute_range(self):
        rows = self.range_rows()
        rows.append(self.candle(8, 0, 2002, 2004, 1999.8, 2003))
        result = detect_plan_c(rows, expected_interval_minutes=5)
        self.assertEqual(result["status"], "WAIT")
        self.assertTrue("incomplete" in result["reason"] or "Gap" in result["reason"])

    def test_scanner_mode_rejects_gapped_five_minute_range(self):
        rows = []
        start = datetime(2026, 1, 5, 4, 0, tzinfo=timezone.utc)
        for i in range(48):
            stamp = start + timedelta(minutes=5*i + (1 if i == 12 else 0))
            rows.append(Candle(stamp.isoformat(), 2004, 2008, 2002, 2006))
        rows.append(self.candle(8, 0, 2002, 2004, 1999.8, 2003))
        result = detect_plan_c(rows, expected_interval_minutes=5)
        self.assertEqual(result["status"], "WAIT")
        self.assertTrue("incomplete" in result["reason"] or "Gap" in result["reason"])



class PlanATests(unittest.TestCase):
    @staticmethod
    def stamp(i):
        return (datetime(2026, 1, 1, tzinfo=timezone.utc)
                + timedelta(minutes=15*i)).isoformat()

    def test_buy_requires_sweep_then_strong_displacement(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 100.5, 98.5, 99.5),
            Candle(self.stamp(3), 99.5, 102, 99.4, 101.8),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "SELL_SIDE", "price": 99, "source": "EQL"}])
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "BUY")
        self.assertFalse(result["requires_retest"])

    def test_sweep_alone_does_not_qualify(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 100.5, 98.5, 99.5),
            Candle(self.stamp(3), 99.5, 100.2, 99.2, 99.8),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "SELL_SIDE", "price": 99}])
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("displacement", result["reason"].lower())

    def test_sell_requires_buy_side_sweep_then_bearish_displacement(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 102, 99.5, 100.5),
            Candle(self.stamp(3), 100.5, 100.6, 98, 98.2),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "BUY_SIDE", "price": 101}])
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "SELL")

    def test_non_finite_min_body_atr_fails_closed(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 100.5, 98.5, 99.5),
            Candle(self.stamp(3), 99.5, 102, 99.4, 101.8),
        ]
        result = detect_plan_a(
            candles, 1.0, [{"kind": "SELL_SIDE", "price": 99}],
            min_body_atr=float("nan"))
        self.assertEqual(result["status"], "WAIT")

    def test_weak_body_rejected_even_when_sweep_exists(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 100.5, 98.5, 99.5),
            Candle(self.stamp(3), 99.5, 102, 99.4, 100.0),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "SELL_SIDE", "price": 99}])
        self.assertEqual(result["status"], "WAIT")

    def test_rejects_naive_duplicate_or_bad_ohlc(self):
        bad = [
            Candle("2026-01-01T00:00:00", 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 101, 99, 100),
            Candle(self.stamp(3), 100, 101, 99, 100),
        ]
        self.assertEqual(detect_plan_a(bad, 1)["status"], "WAIT")
        duplicate = [Candle(self.stamp(0),100,101,99,100),
                     Candle(self.stamp(1),100,101,99,100),
                     Candle(self.stamp(1),100,101,99,100),
                     Candle(self.stamp(3),100,101,99,100)]
        self.assertEqual(detect_plan_a(duplicate, 1)["status"], "WAIT")


class PlanAIntegrationTests(unittest.TestCase):
    def make_data(self):
        from datetime import timezone
        m5 = []
        for i in range(25):
            close = 2000 + i * 0.1
            m5.append(Candle(
                (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=5*i)).isoformat(),
                close - 0.05, close + 0.2, close - 0.2, close
            ))
        m5.extend([
            Candle((datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=125)).isoformat(),
                   2002.4, 2003.2, 1999.0, 2002.7),
            Candle((datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=130)).isoformat(),
                   2002.7, 2010.0, 2002.5, 2009.5),
        ])
        def trend(tf_minutes, start, direction=1):
            rows = []
            for i in range(30):
                close = 2000 + direction * i * 0.5
                stamp = start + timedelta(minutes=tf_minutes*i)
                rows.append(Candle(stamp.isoformat(), close - direction * 0.1,
                                   close + 0.2, close - 0.2, close))
            return rows
        return {
            "M5": m5,
            "M15": trend(15, datetime(2025, 12, 31, 18, 45, tzinfo=timezone.utc)),
            "H1": trend(60, datetime(2025, 12, 30, 21, 0, tzinfo=timezone.utc)),
        }

    def test_plan_a_runs_through_bias_risk_and_lifecycle_gates(self):
        from friday2_plans import analyze_plan_a_setup
        now = datetime(2026, 1, 1, 2, 20, tzinfo=timezone.utc)
        result = analyze_plan_a_setup(self.make_data(), now)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["plan"], "A")
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["risk_gate"]["status"], "READY")
        self.assertLessEqual(result["risk_gate"]["risk_points"], 11.0)
        self.assertEqual(result["signal"]["timeframe"], "M5")
        self.assertIn("signal_id", result)

    def test_plan_a_integration_rejects_unaligned_higher_timeframes(self):
        from friday2_plans import analyze_plan_a_setup
        data = self.make_data()
        data["H1"] = [
            Candle(row.time, 2015 - i * 0.5 + 0.1, 2015 - i * 0.5 + 0.2,
                   2015 - i * 0.5 - 0.2, 2015 - i * 0.5)
            for i, row in enumerate(data["H1"])
        ]
        now = datetime(2026, 1, 1, 2, 20, tzinfo=timezone.utc)
        result = analyze_plan_a_setup(data, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("aligned", result["reason"])

    def test_plan_a_integration_rejects_naive_now(self):
        from friday2_plans import analyze_plan_a_setup
        result = analyze_plan_a_setup(self.make_data(), datetime(2026, 1, 1, 2, 20))
        self.assertEqual(result["status"], "WAIT")


class PlanBTests(unittest.TestCase):
    @staticmethod
    def make_buy(delay=1, weak_breakout=False):
        rows = []
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        for i in range(9):
            high = 102.0 if i == 5 else 100.8
            low = 99.0 if i == 5 else 99.5
            rows.append(Candle((start + timedelta(minutes=5*i)).isoformat(),
                               100.0, high, low, 100.2 if i % 2 == 0 else 100.0))
        if weak_breakout:
            rows.append(Candle((start + timedelta(minutes=45)).isoformat(),
                               101.9, 102.4, 101.7, 102.2))
        else:
            rows.append(Candle((start + timedelta(minutes=45)).isoformat(),
                               101.5, 103.7, 101.4, 103.5))
        for k in range(delay - 1):
            rows.append(Candle((start + timedelta(minutes=50+5*k)).isoformat(),
                               101.0, 101.5, 100.5, 101.1))
        rows.append(Candle((start + timedelta(minutes=(9+delay)*5)).isoformat(),
                           102.1, 103.1, 101.8, 103.0))
        return rows

    def test_buy_breakout_and_held_retest(self):
        result = detect_plan_b(self.make_buy(), 1.0)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["candles_to_retest"], 1)
        self.assertEqual(result["level_source"], "CONFIRMED_PRE_BREAKOUT_SWING")

    def test_non_finite_breakout_thresholds_fail_closed(self):
        for field, value in (("breakout_body_atr", float("nan")),
                             ("breakout_body_atr", float("inf")),
                             ("retest_body_atr", float("nan")),
                             ("retest_body_atr", float("inf"))):
            with self.subTest(field=field, value=value):
                result = detect_plan_b(self.make_buy(), 1.0, **{field: value})
                self.assertEqual(result["status"], "WAIT")
                self.assertIn("threshold", result["reason"])

    def test_weak_breakout_rejected(self):
        result = detect_plan_b(self.make_buy(weak_breakout=True), 1.0)
        self.assertEqual(result["status"], "WAIT")

    def test_retest_after_twenty_candles_rejected(self):
        rows = self.make_buy(delay=21)
        result = detect_plan_b(rows, 1.0)
        self.assertEqual(result["status"], "WAIT")

    def test_retest_exactly_at_twenty_candle_limit_is_included(self):
        rows = self.make_buy(delay=20)
        result = detect_plan_b(rows, 1.0)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["candles_to_retest"], 20)

    def test_sell_breakout_and_held_retest(self):
        start = datetime(2026, 2, 1, tzinfo=timezone.utc)
        rows = []
        for i in range(9):
            low = 98.0 if i == 5 else 99.2
            high = 101.0 if i == 5 else 100.5
            rows.append(Candle((start + timedelta(minutes=5*i)).isoformat(),
                               100.0, high, low, 99.8 if i % 2 == 0 else 100.0))
        rows.append(Candle((start + timedelta(minutes=45)).isoformat(),
                           100.5, 100.6, 96.3, 96.5))
        rows.append(Candle((start + timedelta(minutes=50)).isoformat(),
                           97.9, 98.2, 96.8, 97.0))
        result = detect_plan_b(rows, 1.0)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "SELL")

    def test_requires_latest_candle_to_be_the_retest(self):
        rows = self.make_buy()
        last = rows[-1]
        rows.append(Candle((datetime.fromisoformat(last.time) + timedelta(minutes=5)).isoformat(),
                           103.0, 103.2, 102.7, 103.1))
        result = detect_plan_b(rows, 1.0)
        self.assertEqual(result["status"], "WAIT")


    def test_plan_b_integration_fails_closed_without_mtf_history(self):
        from friday2_plans import analyze_plan_b_setup
        now = datetime(2026, 2, 1, 1, 0, tzinfo=timezone.utc)
        result = analyze_plan_b_setup(
            {"M5": self.make_buy(), "M15": [], "H1": []}, now
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("21 closed candles", result["reason"])

    def test_plan_b_integration_passes_bias_risk_and_lifecycle_gates(self):
        from friday2_plans import analyze_plan_b_setup

        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        m5 = []
        for i in range(25):
            close = 2000 + i * 0.5
            m5.append(Candle((start + timedelta(minutes=5*i)).isoformat(),
                             close - 0.1, close + 0.2, close - 0.2, close))
        levels = [
            (2012.0, 2012.4, 2011.8, 2012.2),
            (2012.1, 2012.5, 2011.9, 2012.3),
            (2012.5, 2013.0, 2012.2, 2012.8),
            (2012.4, 2012.6, 2012.0, 2012.2),
            (2012.2, 2012.5, 2011.9, 2012.1),
            (2012.7, 2014.0, 2012.6, 2013.8),
            (2013.0, 2013.7, 2012.5, 2013.4),
        ]
        for j, (opn, high, low, close) in enumerate(levels, start=25):
            m5.append(Candle((start + timedelta(minutes=5*j)).isoformat(),
                             opn, high, low, close))

        def rising_trend(minutes, first):
            rows = []
            for i in range(30):
                close = 2020 + i * 0.5
                stamp = first + timedelta(minutes=minutes*i)
                rows.append(Candle(stamp.isoformat(), close - 0.1,
                                   close + 0.2, close - 0.2, close))
            return rows

        data = {
            "M5": m5,
            "M15": rising_trend(15, datetime(2025, 12, 31, 18, 45, tzinfo=timezone.utc)),
            "H1": rising_trend(60, datetime(2025, 12, 30, 21, 0, tzinfo=timezone.utc)),
        }
        now = datetime(2026, 1, 1, 2, 45, tzinfo=timezone.utc)
        result = analyze_plan_b_setup(data, now)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["risk_gate"]["status"], "READY")
        self.assertLessEqual(result["risk_gate"]["risk_points"], 11.0)
        self.assertEqual(result["signal"]["timeframe"], "M5")
        self.assertIn("signal_id", result)

    def test_swing_points_are_computed_once_for_all_causal_breakout_prefixes(self):
        from unittest.mock import patch
        import friday2_plans

        rows = self.make_buy(delay=20)
        original = friday2_plans.swing_points
        with patch("friday2_plans.swing_points", wraps=original) as counted:
            result = detect_plan_b(rows, 1.0)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(counted.call_count, 1)

    def test_precomputed_full_archive_swings_match_each_causal_prefix(self):
        from friday2_plans import (
            _REPLAY_VALIDATION_TOKEN, _build_plan_b_swing_cache,
        )

        rows = self.make_buy(delay=20)
        # Add future bars that can confirm later swings. They must not alter
        # any earlier prefix result because breakout cutoffs remain causal.
        for i in range(8):
            stamp = datetime.fromisoformat(rows[-1].time) + timedelta(minutes=5)
            rows.append(Candle(stamp.isoformat(), 103.0 + i * 0.1,
                               103.5 + i * 0.1, 102.5 + i * 0.1,
                               103.1 + i * 0.1))
        cache = _build_plan_b_swing_cache(rows)
        for length in range(10, len(rows) + 1):
            prefix = rows[:length]
            expected = detect_plan_b(prefix, 1.0)
            actual = detect_plan_b(
                prefix, 1.0, _validation_token=_REPLAY_VALIDATION_TOKEN,
                _precomputed_swings=cache,
            )
            self.assertEqual(actual, expected, f"causal prefix length {length}")

    def test_invalid_retest_window_fails_closed(self):
        self.assertEqual(detect_plan_b(self.make_buy(), 1.0, retest_window=21)["status"], "WAIT")


class PlanCIntegrationTests(unittest.TestCase):
    def make_data(self):
        start = datetime(2026, 1, 5, 4, 0, tzinfo=timezone.utc)
        m5 = []
        for i in range(48):
            stamp = start + timedelta(minutes=5*i)
            if i >= 34:
                m5.append(Candle(stamp.isoformat(), 2000.4, 2001.0, 2000.0, 2000.5))
            else:
                m5.append(Candle(stamp.isoformat(), 2004.0, 2010.0 if i == 1 else 2008.0,
                                 2000.0 if i == 2 else 2002.0, 2005.0))
        m5.append(Candle((start + timedelta(hours=4)).isoformat(),
                         2000.4, 2000.6, 1999.8, 2000.5))

        def rising_trend(minutes, first):
            rows = []
            for i in range(30):
                close = 2050 + i * 0.5
                stamp = first + timedelta(minutes=minutes*i)
                rows.append(Candle(stamp.isoformat(), close - 0.1,
                                   close + 0.2, close - 0.2, close))
            return rows

        return {
            "M5": m5,
            "M15": rising_trend(15, datetime(2026, 1, 5, 0, 30, tzinfo=timezone.utc)),
            "H1": rising_trend(60, datetime(2026, 1, 4, 2, 0, tzinfo=timezone.utc)),
        }

    def test_plan_c_passes_mtf_midpoint_risk_and_lifecycle_gates(self):
        from friday2_plans import analyze_plan_c_setup
        now = datetime(2026, 1, 5, 8, 5, tzinfo=timezone.utc)
        result = analyze_plan_c_setup(self.make_data(), now)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["plan"], "C")
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["signal"]["target1"], result["range_midpoint"])
        self.assertEqual(result["risk_gate"]["status"], "READY")
        self.assertLessEqual(result["risk_gate"]["risk_points"], 11.0)
        self.assertEqual(result["signal"]["timeframe"], "M5")
        self.assertIn("signal_id", result)

    def test_plan_c_fails_closed_without_mtf_history(self):
        from friday2_plans import analyze_plan_c_setup
        data = self.make_data()
        data["H1"] = []
        result = analyze_plan_c_setup(
            data, datetime(2026, 1, 5, 8, 5, tzinfo=timezone.utc)
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("21 closed candles", result["reason"])

    def test_plan_c_rejects_duplicate_signal(self):
        from friday2_plans import analyze_plan_c_setup
        now = datetime(2026, 1, 5, 8, 5, tzinfo=timezone.utc)
        first = analyze_plan_c_setup(self.make_data(), now)
        self.assertEqual(first["status"], "CANDIDATE", first)
        duplicate = analyze_plan_c_setup(
            self.make_data(), now, seen_signal_ids=[first["signal_id"]]
        )
        self.assertEqual(duplicate["status"], "DUPLICATE", duplicate)


if __name__ == "__main__":
    unittest.main()
