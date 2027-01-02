"""Tests for causal AURA price-event hypotheses."""
import unittest
from aura_structure import detect_price_events


def make_bars(n=25):
    out = []
    for i in range(n):
        out.append({"open":100.0,"high":101.0,"low":99.0,"close":100.0,
                    "close_time":f"2027-01-01T00:{i:02d}:00+00:00"})
    return out


class AURAStructureTests(unittest.TestCase):
    def test_up_sweep_reclaim(self):
        data=make_bars(); data[-1].update(high=102.0,close=100.5)
        self.assertEqual(detect_price_events(data,20).events[-1].event,"UPSWEEP_RECLAIM")
    def test_down_sweep_reclaim(self):
        data=make_bars(); data[-1].update(low=98.0,close=99.5)
        self.assertEqual(detect_price_events(data,20).events[-1].event,"DOWNSWEEP_RECLAIM")
    def test_close_confirmed_breakout(self):
        data=make_bars(); data[-1].update(high=103.0,close=102.0)
        self.assertEqual(detect_price_events(data,20).events[-1].event,"RANGE_BREAK_UP")
    def test_prior_range_excludes_current_bar(self):
        data=make_bars(); data[-1].update(high=110.0,close=105.0)
        self.assertEqual(detect_price_events(data,20).events[-1].reference_level,101.0)
    def test_future_append_does_not_change_prior_events(self):
        data=make_bars(); before=detect_price_events(data,20)
        future=make_bars(26)[-1]
        after=detect_price_events(data+[future],20)
        self.assertEqual(before.events,after.events[:len(before.events)])
    def test_short_history_unavailable(self):
        self.assertEqual(detect_price_events(make_bars(10),20).state,"UNAVAILABLE")
    def test_bad_lookback_unavailable(self):
        self.assertEqual(detect_price_events(make_bars(),2).state,"UNAVAILABLE")
    def test_extremely_large_integer_price_is_unavailable_without_crashing(self):
        data = make_bars()
        data[-1]["close"] = 10 ** 1000
        self.assertEqual(detect_price_events(data, 20).state, "UNAVAILABLE")

    def test_invalid_ohlc_unavailable(self):
        data=make_bars(); data[-1]["low"]=102.0
        self.assertEqual(detect_price_events(data,20).state,"UNAVAILABLE")
    def test_event_is_research_only_unrated(self):
        data=make_bars(); data[-1].update(high=102.0,close=100.5)
        event=detect_price_events(data,20).events[-1]
        self.assertTrue(event.research_only)
        self.assertEqual(event.confidence,"UNRATED")

    def test_timezone_offsets_are_compared_as_instants(self):
        data = make_bars()
        data[-2]["close_time"] = "2027-01-01T01:23:00+01:00"
        data[-1]["close_time"] = "2027-01-01T00:24:00+00:00"
        self.assertEqual(detect_price_events(data, 20).state, "VERIFIED")

    def test_naive_close_timestamp_is_rejected(self):
        data = make_bars()
        data[-1]["close_time"] = "2027-01-01T01:00:00"
        self.assertEqual(detect_price_events(data, 20).state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
