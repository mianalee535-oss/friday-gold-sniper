"""Unit tests for the read-only Dukascopy preview runner."""
import contextlib
import io
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

import friday2_preview



def fresh_payload():
    now = datetime.now(timezone.utc)
    latest_ages = {"M5": 15, "M15": 30, "H1": 120, "H4": 360}
    intervals = {"M5": 5, "M15": 15, "H1": 60, "H4": 240}
    payload = {}
    for timeframe, latest_age in latest_ages.items():
        older_stamp = (now - timedelta(minutes=latest_age + intervals[timeframe] * 2)).isoformat()
        latest_stamp = (now - timedelta(minutes=latest_age)).isoformat()
        older = {"datetime": older_stamp, "open": 1998, "high": 2000,
                 "low": 1997, "close": 1999}
        latest = {"datetime": latest_stamp, "open": 2000, "high": 2002,
                  "low": 1999, "close": 2001}
        payload[timeframe] = [older, latest]
    return payload


class PreviewRunnerTests(unittest.TestCase):
    def setUp(self):
        # Keep preview unit tests deterministic and never hit the public API.
        from unittest.mock import patch
        self.news_patcher = patch(
            "friday2_preview.fetch_economic_news",
            return_value={
                "status": "CLEAR",
                "news_checked_at": datetime.now(timezone.utc).isoformat(),
                "event_count": 0,
            },
        )
        self.news_patcher.start()
        self.addCleanup(self.news_patcher.stop)
        self.ledger_patcher = patch(
            "friday2_preview.append_scan_record",
            return_value={"status": "APPENDED"},
        )
        self.ledger_patcher.start()
        self.addCleanup(self.ledger_patcher.stop)

    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", side_effect=fresh_payload)
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "WAIT", "reason": "No confirmed setup"})
    @patch("friday2_preview.record_signal")
    def test_wait_is_successful_and_requires_no_api_key(
            self, record, analyze, fetch, load):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 0)
        record.assert_not_called()
        fetch.assert_called_once_with()
        result = json.loads(output.getvalue())
        self.assertIn("H4", result["market_data"])
        self.assertEqual(result["higher_timeframe_context"]["H4"]["status"], "UNAVAILABLE")
        self.assertEqual(result["market_data"]["M5"]["raw_candles"], 2)
        self.assertEqual(result["market_data"]["M5"]["closed_candles"], 2)
        self.assertLessEqual(result["market_data"]["M5"]["latest_age_minutes"], 20)

    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", return_value={
        "M5": [], "M15": [], "H1": [], "H4": []
    })
    @patch("friday2_preview.analyze_twelvedata_payloads")
    def test_empty_data_is_rejected_before_strategy_analysis(self, analyze, fetch, load):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "DATA_UNAVAILABLE")
        analyze.assert_not_called()
        fetch.assert_called_once_with()


    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.analyze_twelvedata_payloads")
    def test_valid_but_old_market_data_is_safe_success_not_runtime_failure(
            self, analyze, load):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(days=2)).isoformat()
        older = (now - timedelta(days=2, minutes=15)).isoformat()
        candle_a = {"datetime": older, "open": 1998, "high": 2000,
                    "low": 1997, "close": 1999}
        candle_b = {"datetime": old, "open": 2000, "high": 2002,
                    "low": 1999, "close": 2001}
        payload = {tf: [dict(candle_a), dict(candle_b)]
                   for tf in ("M5", "M15", "H1", "H4")}
        output = io.StringIO()
        with patch("friday2_preview.fetch_dukascopy_payloads", return_value=payload):
            with contextlib.redirect_stdout(output):
                self.assertEqual(friday2_preview.main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "DATA_STALE")
        self.assertTrue(result["research_classification"]["actionable"] is False)
        self.assertTrue(result["entry_blocked"])
        analyze.assert_not_called()


    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.analyze_twelvedata_payloads")
    def test_forming_h4_candle_cannot_hide_stale_latest_closed_h4(
            self, analyze, load):
        now = datetime.now(timezone.utc)
        payload = fresh_payload()
        payload["H4"] = [
            {"datetime": (now - timedelta(hours=16)).isoformat(),
             "open": 1998, "high": 2000, "low": 1997, "close": 1999},
            {"datetime": (now - timedelta(minutes=15)).isoformat(),
             "open": 2000, "high": 2002, "low": 1999, "close": 2001},
        ]
        output = io.StringIO()
        with patch("friday2_preview.fetch_dukascopy_payloads", return_value=payload):
            with contextlib.redirect_stdout(output):
                self.assertEqual(friday2_preview.main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "DATA_STALE")
        self.assertIn("H4", result["reason"])
        self.assertEqual(
            result["market_data"]["H4"]["latest_closed_candle"],
            (now - timedelta(hours=16)).isoformat()
        )
        analyze.assert_not_called()

    @patch("friday2_preview.assess_market_chaos", return_value={"status": "CLEAR"})
    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", side_effect=fresh_payload)
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "CANDIDATE", "signal_id": "0123456789abcdef",
                         "signal": {"direction": "BUY", "entry": 2000, "stop": 1995,
                                    "target1": 2007.5, "target2": 2010}})
    @patch("friday2_preview.record_signal", return_value={"status": "RECORDED"})
    def test_candidate_blocked_when_global_news_session_context_missing(
            self, record, analyze, fetch, load, chaos):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 0)
        record.assert_not_called()
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["global_risk"]["status"], "UNAVAILABLE")
        self.assertFalse(result["global_risk"]["allow_new_entries"])
        self.assertIn("session", result["global_risk"]["reason"])


    @patch("friday2_preview.assess_market_chaos", return_value={"status": "CLEAR"})
    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", side_effect=fresh_payload)
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "WAIT", "reason": "No baseline setup"})
    @patch("friday2_preview.analyze_plan_a_setup",
           return_value={"status": "CANDIDATE", "signal_id": "aaaaaaaaaaaaaaaa",
                         "signal": {"direction": "BUY", "entry": 2000, "stop": 1995,
                                    "target1": 2007.5, "target2": 2010}})
    @patch("friday2_preview.analyze_plan_b_setup",
           return_value={"status": "CANDIDATE", "signal_id": "bbbbbbbbbbbbbbbb",
                         "signal": {"direction": "BUY", "entry": 2001, "stop": 1996,
                                    "target1": 2008.5, "target2": 2011}})
    @patch("friday2_preview.record_signal",
           side_effect=lambda path, signal_id: {
               "status": "RECORDED", "signal_id": signal_id
           })
    def test_plan_a_and_b_candidates_are_persisted(
            self, record, plan_b, plan_a, analyze, fetch, load, chaos):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 0)
        record.assert_not_called()
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["cross_plan_arbitration"]["status"], "NO_TRADE")
        self.assertEqual(result["plan_a_analysis"]["status"], "NO_TRADE")
        self.assertEqual(result["plan_b_analysis"]["status"], "NO_TRADE")

    @patch("friday2_preview.assess_market_chaos", return_value={"status": "CLEAR"})
    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", side_effect=fresh_payload)
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "WAIT", "reason": "No baseline setup"})
    @patch("friday2_preview.analyze_plan_a_setup",
           return_value={"status": "CANDIDATE", "signal_id": "cccccccccccccccc",
                         "signal": {"direction": "BUY", "entry": 2000, "stop": 1995,
                                    "target1": 2007.5, "target2": 2010}})
    @patch("friday2_preview.analyze_plan_b_setup",
           return_value={"status": "CANDIDATE", "signal_id": "cccccccccccccccc"})
    @patch("friday2_preview.record_signal",
           side_effect=[{"status": "RECORDED"}, {"status": "DUPLICATE"}])
    def test_same_signal_from_plan_a_and_b_is_emitted_once(
            self, record, plan_b, plan_a, analyze, fetch, load, chaos):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["cross_plan_arbitration"]["status"], "NO_TRADE")
        self.assertEqual(result["plan_a_analysis"]["status"], "NO_TRADE")
        self.assertEqual(result["plan_b_analysis"]["status"], "NO_TRADE")
        record.assert_not_called()


    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", side_effect=ValueError("corrupt state"))
    def test_corrupt_state_fails_closed(self, load):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 1)
        self.assertEqual(json.loads(output.getvalue())["status"], "ERROR")
        friday2_preview.append_scan_record.assert_called_once()
        recorded = friday2_preview.append_scan_record.call_args.args[1]
        self.assertEqual(recorded["status"], "ERROR")

    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads",
           side_effect=subprocess.CalledProcessError(
               1, ["node", "friday2_duka_live.mjs"],
               stderr="simulated provider failure",
           ))
    def test_provider_download_failure_fails_closed(self, fetch, load):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["error_type"], "CalledProcessError")
        self.assertIn("simulated provider failure", result["reason"])
        fetch.assert_called_once()


    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", side_effect=fresh_payload)
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "CANDIDATE", "signal_id": "dddddddddddddddd"})
    @patch("friday2_preview.analyze_plan_a_setup",
           return_value={"status": "CANDIDATE", "signal_id": "eeeeeeeeeeeeeeee"})
    @patch("friday2_preview.record_signal")
    @patch("friday2_preview.assess_market_chaos",
           return_value={"status": "CHAOS", "reason": "abnormal volatility"})
    def test_chaos_shield_blocks_new_candidates_but_keeps_scan_successful(
            self, chaos, record, plan_a, analyze, fetch, load):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(friday2_preview.main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["plan_a_analysis"]["status"], "NO_TRADE")
        self.assertEqual(result["chaos_shield"]["status"], "CHAOS")
        record.assert_not_called()

if __name__ == "__main__":
    unittest.main()
