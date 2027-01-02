"""Tests for AURA's two-sided conditional scenario map."""
import unittest
from types import SimpleNamespace
from aura_scenarios import build_scenarios

class AURAScenarioTests(unittest.TestCase):
    def context(self):
        return SimpleNamespace(close=100.0, atr=2.0, range_high=105.0,
                               range_low=95.0, bars_used=40)
    def test_both_directions_are_present(self):
        result=build_scenarios(self.context())
        self.assertEqual(result.state,"VERIFIED")
        self.assertEqual(result.bullish.direction,"BULLISH")
        self.assertEqual(result.bearish.direction,"BEARISH")
    def test_scenarios_wait_for_close_confirmed_break(self):
        result=build_scenarios(self.context())
        self.assertIn("fully closed candle",result.bullish.trigger_condition)
        self.assertEqual(result.bullish.status,"WAITING_FOR_TRIGGER")
    def test_invalidation_levels_are_opposite_range_edges(self):
        result=build_scenarios(self.context())
        self.assertEqual(result.bullish.invalidation_level,95.0)
        self.assertEqual(result.bearish.invalidation_level,105.0)
    def test_targets_are_atr_reference_zones(self):
        result=build_scenarios(self.context())
        self.assertEqual(result.bullish.reference_target_zone,(107.0,108.0))
        self.assertEqual(result.bearish.reference_target_zone,(92.0,93.0))
    def test_extremely_large_integer_context_fails_closed(self):
        context = SimpleNamespace(close=100, atr=10 ** 1000, range_high=105,
                                  range_low=95, bars_used=40)
        self.assertEqual(build_scenarios(context).state, "UNAVAILABLE")

    def test_finite_inputs_that_overflow_target_levels_fail_closed(self):
        context = SimpleNamespace(close=0.0, atr=1e308, range_high=1e308,
                                  range_low=-1e308, bars_used=40)
        self.assertEqual(build_scenarios(context).state, "UNAVAILABLE")

    def test_invalid_context_fails_closed(self):
        result=build_scenarios(SimpleNamespace(close=100,atr=0,range_high=105,
                                               range_low=95,bars_used=40))
        self.assertEqual(result.state,"UNAVAILABLE")
    def test_close_outside_range_fails_closed(self):
        result=build_scenarios(SimpleNamespace(close=110,atr=2,range_high=105,
                                               range_low=95,bars_used=40))
        self.assertEqual(result.state,"UNAVAILABLE")
    def test_scenarios_are_research_only(self):
        result=build_scenarios(self.context())
        self.assertTrue(result.bullish.research_only)
        self.assertTrue(result.bearish.research_only)

if __name__ == "__main__":
    unittest.main()
