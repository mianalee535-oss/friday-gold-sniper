import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_liquidity_replay import replay_liquidity_structure


def candles(count=60, offset=0.0):
    start = datetime(2026, 10, 1, tzinfo=timezone.utc)
    result = []
    for i in range(count):
        mid = 2000 + ((i % 9) - 4) * 1.35 + i * 0.03 + offset
        result.append(Candle(
            (start + timedelta(minutes=5 * i)).isoformat(),
            mid - 0.2, mid + 1.1, mid - 1.0, mid + (0.2 if i % 2 else -0.1),
        ))
    return result


class LiquidityReplayTests(unittest.TestCase):
    def test_replay_emits_research_only_prefix_snapshots(self):
        result = replay_liquidity_structure({"M5": candles()}, warmup=30, step=12)
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["research_only"])
        self.assertFalse(result["actionable"])
        self.assertEqual(result["method"], "PREFIX_ONLY_CAUSAL_SNAPSHOTS")
        self.assertTrue(all(x["snapshot"]["liquidity"] is not None
                            for x in result["snapshots"]))

    def test_future_candles_do_not_change_existing_decision_snapshot(self):
        base = candles(48)
        changed_future = base[:36] + [
            Candle(c.time, c.open + 50, c.high + 50, c.low + 50, c.close + 50)
            for c in base[36:]
        ]
        a = replay_liquidity_structure({"M5": base}, warmup=36, step=12)
        b = replay_liquidity_structure({"M5": changed_future}, warmup=36, step=12)
        self.assertEqual(a["snapshots"][0]["snapshot"], b["snapshots"][0]["snapshot"])
        self.assertNotEqual(a["snapshots"][0]["future_excursion_label"],
                            b["snapshots"][0]["future_excursion_label"])

    def test_replay_marks_unavailable_future_horizon_separately(self):
        result = replay_liquidity_structure({"M5": candles(30)}, warmup=30, step=1)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["snapshots"][0]["future_excursion_label"]["status"],
                         "HORIZON_UNAVAILABLE")
        self.assertTrue(result["snapshots"][0]["future_excursion_label"]
                        ["label_only_not_used_for_snapshot"])

    def test_invalid_parameters_and_archives_fail_closed(self):
        for kwargs in ({"step": 0}, {"warmup": True}, {"future_horizon": -1},
                       {"max_snapshots": 10001}):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(replay_liquidity_structure(
                    {"M5": candles()}, **kwargs)["status"], "UNAVAILABLE")
        self.assertEqual(replay_liquidity_structure({"M5": []})["status"],
                         "UNAVAILABLE")

    def test_snapshot_limit_is_bounded(self):
        result = replay_liquidity_structure({"M5": candles(100)}, warmup=12,
                                            step=1, max_snapshots=3)
        self.assertEqual(result["status"], "LIMIT_REACHED")
        self.assertEqual(result["snapshot_count"], 3)

    def test_replay_rejects_oversized_archives_before_analysis(self):
        result = replay_liquidity_structure({"M5": candles(501)})
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertIn("limit exceeded", result["reason"])


if __name__ == "__main__":
    unittest.main()
