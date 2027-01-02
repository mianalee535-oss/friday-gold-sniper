import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_framework_intelligence import aggregate_framework_evidence
from friday2_regime_conditioned_framework_validation import validate_frameworks_by_regime


def candles(n=100):
    result, price = [], 2000.0
    for i in range(n):
        previous = price
        price += 0.2
        stamp = (datetime(2027, 1, 1, tzinfo=timezone.utc)
                 + timedelta(minutes=5 * i)).isoformat()
        result.append(Candle(stamp, previous, price + 0.1, previous - 0.1, price))
    return result


def snapshot(candle):
    observations = [{
        "framework": "AUCTION", "observation_id": "a-" + candle.time,
        "observed_at": candle.time, "direction": "BULLISH",
        "classification": "ACCEPTANCE", "source_id": "profile",
        "provenance": "VERIFIED_PROFILE", "timeframe": "M5",
    }, {
        "framework": "STRUCTURE", "observation_id": "s-" + candle.time,
        "observed_at": candle.time, "direction": "BULLISH",
        "classification": "BOS", "source_id": "ohlc",
        "provenance": "CLOSED_OHLC", "timeframe": "M5",
    }]
    return aggregate_framework_evidence(observations, candle.time)


class RegimeConditionedFrameworkTests(unittest.TestCase):
    def test_groups_framework_validation_by_decision_time_regime(self):
        rows = candles()
        snapshots = [snapshot(rows[index]) for index in (60, 65, 70, 75, 80, 85)]
        result = validate_frameworks_by_regime(rows, snapshots, "M5", horizon=5)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["summary"]["base_sample_count"], 6)
        self.assertEqual(result["summary"]["regime_conditioned_sample_count"], 6)
        self.assertTrue(all(group["regime"] for group in result["groups"]))
        self.assertFalse(result["probabilities_available"])
        self.assertTrue(result["research_only"])

    def test_future_mutation_does_not_change_decision_regime(self):
        original = candles()
        changed = list(original)
        for i in range(61, len(changed)):
            old = changed[i]
            changed[i] = Candle(old.time, old.open, old.high + 50,
                                max(1.0, old.low - 50), old.close - 20)
        a = validate_frameworks_by_regime(
            original, [snapshot(original[60])], "M5", horizon=5)
        b = validate_frameworks_by_regime(
            changed, [snapshot(changed[60])], "M5", horizon=5)
        self.assertEqual(a["groups"][0]["regime"], b["groups"][0]["regime"])

    def test_missing_regime_warmup_is_reported_not_scored(self):
        rows = candles()
        result = validate_frameworks_by_regime(
            rows, [snapshot(rows[20])], "M5", horizon=5)
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")

    def test_invalid_timeframe_fails_closed(self):
        rows = candles()
        result = validate_frameworks_by_regime(rows, [], "", horizon=5)
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_framework_validation_failure_is_propagated(self):
        rows = candles()
        result = validate_frameworks_by_regime(rows, [], "M5")
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(result["groups"], [])


if __name__ == "__main__":
    unittest.main()
