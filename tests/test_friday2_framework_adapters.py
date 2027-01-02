"""Tests for verified framework report adapters."""
import unittest
from types import SimpleNamespace
from friday2_framework_adapters import adapt_framework_reports


def metadata(source="src"):
    return {"source_status": "VERIFIED", "source_id": source,
            "provenance": "ATTESTED_V1", "timeframe": "M15",
            "observed_at": "2027-01-01T00:20:00Z"}


class FrameworkAdapterTests(unittest.TestCase):
    def test_adapts_auction_and_regime_snapshots(self):
        reports = {
            "AUCTION": SimpleNamespace(state="VERIFIED", direction="BULLISH",
                classification="ACCEPTED_ABOVE_VALUE", source_id="auction-src"),
            "VOLATILITY": SimpleNamespace(state="VERIFIED", direction="BEARISH",
                regime="TRENDING_DOWN"),
        }
        meta = {"AUCTION": metadata("auction-src"), "VOLATILITY": metadata("regime-src")}
        result = adapt_framework_reports(reports, meta)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(len(result["observations"]), 2)
        self.assertFalse(result["actionable"])

    def test_adapts_wyckoff_and_structure_events_from_indexed_closed_bars(self):
        bars = [{"close_time": "2027-01-01T00:10:00Z"},
                {"close_time": "2027-01-01T00:15:00Z"}]
        reports = {
            "WYCKOFF": {"state": "VERIFIED", "events": [
                {"index": 0, "event": "SPRING_HYPOTHESIS"}]},
            "STRUCTURE": {"state": "VERIFIED", "events": [
                {"index": 1, "event": "UPSWEEP_RECLAIM"}]},
        }
        result = adapt_framework_reports(reports,
            {"WYCKOFF": metadata("wyckoff-src"), "STRUCTURE": metadata("structure-src")},
            {"WYCKOFF": bars, "STRUCTURE": bars})
        self.assertEqual([x["direction"] for x in result["observations"]],
                         ["BULLISH", "BEARISH"])
        self.assertEqual(result["observations"][1]["observed_at"], bars[1]["close_time"])

    def test_adapts_liquidity_events_without_guessing_direction(self):
        reports = {"LIQUIDITY": {"status": "SCANNED", "events": [
            {"event_type": "LEVEL_PROXIMITY", "time": "2027-01-01T00:10:00Z"}]}}
        result = adapt_framework_reports(reports, {"LIQUIDITY": metadata("liq-src")})
        self.assertEqual(result["observations"][0]["direction"], "UNRESOLVED")

    def test_unverified_metadata_and_source_mismatch_fail_closed(self):
        report = SimpleNamespace(state="VERIFIED", direction="BULLISH",
            classification="ABOVE_VALUE", source_id="other")
        self.assertEqual(adapt_framework_reports({"AUCTION": report},
            {"AUCTION": metadata("attested")})["status"], "UNAVAILABLE")
        bad = metadata("other"); bad["source_status"] = "UNVERIFIED"
        self.assertEqual(adapt_framework_reports({"AUCTION": report},
            {"AUCTION": bad})["status"], "UNAVAILABLE")

    def test_unsupported_event_or_bad_index_fails_closed(self):
        report = {"state": "VERIFIED", "events": [{"index": 8, "event": "SPRING_HYPOTHESIS"}]}
        bars = [{"close_time": "2027-01-01T00:10:00Z"}]
        result = adapt_framework_reports({"WYCKOFF": report},
            {"WYCKOFF": metadata()}, {"WYCKOFF": bars})
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_unavailable_report_is_skipped_not_promoted(self):
        report = {"state": "UNAVAILABLE", "events": []}
        result = adapt_framework_reports({"WYCKOFF": report},
            {"WYCKOFF": metadata()})
        self.assertEqual(result["frameworks_skipped_unavailable"], ["WYCKOFF"])
        self.assertEqual(result["observations"], [])


if __name__ == "__main__":
    unittest.main()
