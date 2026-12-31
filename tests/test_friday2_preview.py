"""Unit tests for the read-only Dukascopy preview runner."""
import contextlib
import io
import json
import os
import subprocess
import unittest
from unittest.mock import patch

import friday2_preview


class PreviewRunnerTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", return_value={
        "M5": [{"datetime": "2026-12-31T00:00:00+00:00",
                "open": 2000, "high": 2002, "low": 1999, "close": 2001}],
        "M15": [{"datetime": "2026-12-31T00:00:00+00:00",
                 "open": 2000, "high": 2002, "low": 1999, "close": 2001}],
        "H1": [{"datetime": "2026-12-31T00:00:00+00:00",
                "open": 2000, "high": 2002, "low": 1999, "close": 2001}],
    })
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
        self.assertEqual(result["market_data"]["M5"]["raw_candles"], 1)
        self.assertEqual(result["market_data"]["M5"]["closed_candles"], 1)

    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", return_value={
        "M5": [], "M15": [], "H1": []
    })
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "WAIT",
                         "reason": "Only 0 closed M5 candles; 21 required"})
    def test_zero_closed_candles_are_data_failure(self, analyze, fetch, load):
        self.assertEqual(friday2_preview.main(), 1)
        fetch.assert_called_once_with()

    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads", return_value={
        "M5": [], "M15": [], "H1": []
    })
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "CANDIDATE", "signal_id": "0123456789abcdef"})
    @patch("friday2_preview.record_signal", return_value={"status": "RECORDED"})
    def test_candidate_is_persisted(self, record, analyze, fetch, load):
        self.assertEqual(friday2_preview.main(), 0)
        record.assert_called_once_with(
            ".friday2_signal_history.json", "0123456789abcdef"
        )

    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", side_effect=ValueError("corrupt state"))
    def test_corrupt_state_fails_closed(self, load):
        self.assertEqual(friday2_preview.main(), 1)

    @patch.dict(os.environ, {}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_dukascopy_payloads",
           side_effect=subprocess.CalledProcessError(1, ["npx"]))
    def test_provider_download_failure_fails_closed(self, fetch, load):
        self.assertEqual(friday2_preview.main(), 1)


if __name__ == "__main__":
    unittest.main()
