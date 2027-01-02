"""Tests for the free economic-news calendar adapter."""
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock

from friday2_news import assess_news_payload, fetch_economic_news


class NewsCalendarTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
        self.ts = int(self.now.timestamp())
        self.payload = {
            "server_time": self.ts,
            "events": [{
                "ts": self.ts + 600, "currency": "USD", "impact": "high",
                "title": "US CPI", "status": "scheduled", "confidence": "official"
            }]
        }

    def test_high_impact_usd_inside_window_blocks(self):
        result = assess_news_payload(self.payload, self.now)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["event_count"], 1)

    def test_high_impact_usd_outside_window_is_clear(self):
        self.payload["events"][0]["ts"] = self.ts + 3600
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "CLEAR")

    def test_recent_release_inside_post_window_blocks(self):
        self.payload["events"][0]["ts"] = self.ts - 600
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "BLOCKED")

    def test_european_high_impact_does_not_block_gold_usd_filter(self):
        self.payload["events"][0]["currency"] = "EUR"
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "CLEAR")

    def test_medium_impact_usd_does_not_block(self):
        self.payload["events"][0]["impact"] = "medium"
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "CLEAR")

    def test_stale_provider_clock_fails_closed(self):
        self.payload["server_time"] -= 600
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "UNAVAILABLE")

    def test_missing_events_fails_closed(self):
        del self.payload["events"]
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "UNAVAILABLE")

    def test_malformed_event_fails_closed(self):
        self.payload["events"] = [{"currency": "USD"}]
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "UNAVAILABLE")

    def test_tentative_high_impact_event_blocks(self):
        self.payload["events"][0]["status"] = "tentative"
        self.assertEqual(assess_news_payload(self.payload, self.now)["status"], "BLOCKED")

    def test_naive_clock_fails_closed(self):
        naive = datetime(2026, 12, 31, 12, 0)
        self.assertEqual(assess_news_payload(self.payload, naive)["status"], "UNAVAILABLE")

    @patch("friday2_news.urllib.request.urlopen")
    def test_fetch_uses_public_endpoint_and_parses_json(self, urlopen):
        response = MagicMock()
        response.status = 200
        response.read.return_value = json.dumps(self.payload).encode()
        response.__enter__.return_value = response
        urlopen.return_value = response
        result = fetch_economic_news(self.now)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("currency=USD", urlopen.call_args.args[0].full_url)

    @patch("friday2_news.urllib.request.urlopen", side_effect=OSError("offline"))
    def test_network_error_fails_closed(self, urlopen):
        self.assertEqual(fetch_economic_news(self.now)["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
