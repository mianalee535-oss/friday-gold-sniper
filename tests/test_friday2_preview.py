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


if __name__ == "__main__":
    unittest.main()
