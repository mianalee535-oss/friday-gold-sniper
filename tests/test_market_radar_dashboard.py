"""Static safety and structure checks for the Market Radar workspace shell."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1] / "market-radar-dashboard"


class MarketRadarDashboardTests(unittest.TestCase):
    def test_dashboard_assets_exist_and_are_linked(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('./styles.css', html)
        self.assertIn('./app.js', html)
        self.assertIn('id="main"', html)

    def test_workspace_discloses_research_only_status(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("RESEARCH MODE", html)
        self.assertIn("No live or actionable signals", html)
        self.assertIn("Live market connection is not active.", html)

    def test_empty_states_do_not_claim_market_results(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("Waiting for verified market data", html)
        self.assertIn("No verified events yet", html)
        self.assertIn("Not established yet", html)
        self.assertNotIn("99.9%", html)

    def test_javascript_forbids_demo_market_data(self):
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("Local-only evidence viewer", script)
        self.assertIn("research-only", script)
        self.assertIn("validateScanPayload", script)
        self.assertIn("validateAuditPayload", script)
        self.assertIn("textContent", script)
        self.assertNotIn("innerHTML", script)

    def test_layout_has_mobile_breakpoints(self):
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("@media(max-width:680px)", css)
        self.assertIn("@media(max-width:380px)", css)


if __name__ == "__main__":
    unittest.main()
