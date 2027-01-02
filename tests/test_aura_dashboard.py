"""Static safety and completeness checks for the AURA dashboard shell."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "aura-dashboard"


class AURADashboardTests(unittest.TestCase):
    def test_dashboard_assets_exist(self):
        for name in ("index.html", "styles.css", "app.js", "README.md", "_headers"):
            self.assertTrue((DASH / name).is_file(), name)

    def test_dashboard_explicitly_displays_research_only(self):
        html = (DASH / "index.html").read_text(encoding="utf-8")
        self.assertIn("RESEARCH ONLY", html)
        self.assertIn("No actionable trade signals", html)

    def test_all_critical_gates_default_unavailable(self):
        html = (DASH / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('class="pill unavailable">UNAVAILABLE</b>'), 4)

    def test_no_external_runtime_dependencies(self):
        html = (DASH / "index.html").read_text(encoding="utf-8")
        css = (DASH / "styles.css").read_text(encoding="utf-8")
        js = (DASH / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("https://", html + css + js)
        self.assertNotIn("http://", html + css + js)
        self.assertIn('fetch("./api/v1/status"', js)
        self.assertIn('credentials:"same-origin"', js)
        self.assertIn('cache:"no-store"', js)
        self.assertNotIn("WebSocket", js)

    def test_mobile_layout_breakpoints_exist(self):
        css = (DASH / "styles.css").read_text(encoding="utf-8")
        self.assertIn("@media (max-width: 850px)", css)
        self.assertIn("@media (max-width: 600px)", css)

    def test_static_hosting_security_headers_are_restrictive(self):
        headers = (DASH / "_headers").read_text(encoding="utf-8")
        self.assertIn("X-Content-Type-Options: nosniff", headers)
        self.assertIn("X-Frame-Options: DENY", headers)
        self.assertIn("connect-src 'self'", headers)
        self.assertNotIn("https://", headers)
        self.assertIn("frame-ancestors 'none'", headers)

    def test_dashboard_does_not_claim_to_run_backend(self):
        readme = (DASH / "README.md").read_text(encoding="utf-8")
        self.assertIn("does not run the Python research engine", readme)
        self.assertIn("has not been performed", readme)


if __name__ == "__main__":
    unittest.main()
