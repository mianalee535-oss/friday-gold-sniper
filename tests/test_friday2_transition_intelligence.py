import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from friday2_transition_intelligence import analyze_transition_sequences


def c(i, o, h, l, close):
    t = datetime(2026, 10, 1, tzinfo=timezone.utc) + timedelta(minutes=5*i)
    return SimpleNamespace(time=t.isoformat(), open=o, high=h, low=l, close=close)


class TransitionTests(unittest.TestCase):
    def level(self, formed="2026-10-01T00:00:00+00:00"):
        return {"price": 110.0, "kind": "BUY_SIDE", "source": "TEST",
                "formed_at": formed, "provenance": "fixture-v1", "active": True}

    def test_sweep_without_structure_reference_stays_incomplete(self):
        rows = [c(i,100,102,98,100) for i in range(8)]
        rows.append(c(8,100,112,99,109))
        out = analyze_transition_sequences(rows, [self.level()])
        self.assertEqual(out["sequences"][0]["status"], "SWEEP_ONLY")

    def test_full_bearish_transition_sequence(self):
        rows = [
            c(0,104,106,102,105), c(1,105,107,103,106),
            c(2,106,108,104,107), c(3,105,106,102,103),
            c(4,103,105,101,104), c(5,104,105,95,100),
            c(6,100,104,99,102), c(7,102,106,101,105),
            c(8,106,111,104,108), # buy-side sweep
            c(9,108,109,92,94),  # bearish displacement and structure shift
            c(10,95,98,93,96),   # retest
            c(11,96,97,90,91),   # rejection
        ]
        out = analyze_transition_sequences(rows, [self.level()], displacement_ratio=1.0,
                                           retest_tolerance_fraction=0.5)
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["sequences"][0]["status"], "RETEST_REJECTION_CONFIRMED")

    def test_retest_touch_cannot_confirm_its_own_rejection(self):
        rows = [
            c(0,104,106,102,105), c(1,105,107,103,106),
            c(2,106,108,104,107), c(3,105,106,102,103),
            c(4,103,105,101,104), c(5,104,105,95,100),
            c(6,100,104,99,102), c(7,102,106,101,105),
            c(8,106,111,104,108), c(9,108,109,92,94),
            c(10,95,98,90,91),  # touch and close away: retest only
        ]
        out = analyze_transition_sequences(rows, [self.level()], displacement_ratio=1.0,
                                           retest_tolerance_fraction=0.5)
        sequence = out["sequences"][0]
        self.assertEqual(sequence["status"], "RETEST_PENDING")
        self.assertNotIn("rejection_at", sequence)

    def test_future_or_invalid_level_fails_closed(self):
        rows = [c(i,100,102,98,100) for i in range(8)]
        self.assertEqual(analyze_transition_sequences(
            rows, [self.level("2026-10-02T00:00:00+00:00")])["status"], "UNAVAILABLE")
        self.assertEqual(analyze_transition_sequences(rows, [None])["status"], "UNAVAILABLE")

    def test_non_chronological_data_fails_closed(self):
        rows = [c(i,100,102,98,100) for i in range(8)]
        rows[4], rows[5] = rows[5], rows[4]
        self.assertEqual(analyze_transition_sequences(rows, [self.level()])["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
