"""Unit tests for the read-only Twelve Data preview runner."""
import os
import unittest
from unittest.mock import patch

import friday2_preview


class PreviewRunnerTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_missing_api_key_exits_with_configuration_error(self):
        self.assertEqual(friday2_preview.main(), 2)

    @patch.dict(os.environ, {"TWELVEDATA_API_KEY": "test-key"}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_timeframe", return_value=[])
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "WAIT", "reason": "No confirmed setup"})
    @patch("friday2_preview.record_signal")
    def test_wait_is_a_successful_scan_and_does_not_record_signal(
            self, record, analyze, fetch, load):
        self.assertEqual(friday2_preview.main(), 0)
        record.assert_not_called()
        self.assertEqual(fetch.call_count, 3)

    @patch.dict(os.environ, {"TWELVEDATA_API_KEY": "test-key"}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_timeframe", return_value=[])
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "WAIT",
                         "reason": "Only 0 closed M5 candles; 21 required"})
    def test_zero_closed_candles_are_data_failure(self, analyze, fetch, load):
        self.assertEqual(friday2_preview.main(), 1)
        self.assertEqual(fetch.call_count, 3)

    @patch.dict(os.environ, {"TWELVEDATA_API_KEY": "test-key"}, clear=True)
    @patch("friday2_preview.load_state", return_value={"seen_signals": []})
    @patch("friday2_preview.fetch_timeframe", return_value=[])
    @patch("friday2_preview.analyze_twelvedata_payloads",
           return_value={"status": "CANDIDATE", "signal_id": "0123456789abcdef"})
    @patch("friday2_preview.record_signal",
           return_value={"status": "RECORDED"})
    def test_candidate_is_persisted(self, record, analyze, fetch, load):
        self.assertEqual(friday2_preview.main(), 0)
        record.assert_called_once_with(
            ".friday2_signal_history.json", "0123456789abcdef"
        )

    @patch.dict(os.environ, {"TWELVEDATA_API_KEY": "test-key"}, clear=True)
    @patch("friday2_preview.load_state", side_effect=ValueError("corrupt state"))
    def test_corrupt_state_fails_closed(self, load):
        self.assertEqual(friday2_preview.main(), 1)


    @patch("friday2_preview.requests.get")
    def test_timeframe_rejects_twelve_data_api_error(self, get):
        response = get.return_value
        response.json.return_value = {
            "status": "error", "message": "Invalid API key"
        }
        with self.assertRaisesRegex(RuntimeError, "Invalid API key"):
            friday2_preview.fetch_timeframe("bad-key", "5min", 120)
        response.raise_for_status.assert_called_once()

    @patch("friday2_preview.requests.get")
    def test_timeframe_rejects_missing_values_list(self, get):
        get.return_value.json.return_value = {"status": "ok"}
        with self.assertRaisesRegex(RuntimeError, "missing values list"):
            friday2_preview.fetch_timeframe("test-key", "5min", 120)

    @patch("friday2_preview.requests.get")
    def test_timeframe_rejects_non_object_response(self, get):
        get.return_value.json.return_value = ["not", "an", "object"]
        with self.assertRaisesRegex(RuntimeError, "Invalid response"):
            friday2_preview.fetch_timeframe("test-key", "5min", 120)

    @patch("friday2_preview.requests.get")
    def test_timeframe_propagates_http_errors(self, get):
        import requests
        get.return_value.raise_for_status.side_effect = requests.HTTPError("429 rate limit")
        with self.assertRaises(requests.HTTPError):
            friday2_preview.fetch_timeframe("test-key", "5min", 120)


if __name__ == "__main__":
    unittest.main()
