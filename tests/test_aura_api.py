"""Tests for AURA's loopback-only API and local dashboard host."""
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from aura_api import create_server, status_payload


class AURAAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def get_response(self, path):
        return urlopen(self.base + path, timeout=2)

    def get_json(self, path):
        with self.get_response(path) as response:
            return response.status, response.headers, json.loads(response.read())

    def test_health_endpoint_reports_process_only(self):
        status, headers, payload = self.get_json("/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_status_fails_closed_for_all_unconnected_gates(self):
        status, _, payload = self.get_json("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertTrue(payload["research_only"])
        self.assertFalse(payload["actionable"])
        self.assertEqual(set(payload["gates"].values()), {"UNAVAILABLE"})
        self.assertFalse(any(payload["capabilities"].values()))

    def test_dashboard_root_and_assets_are_served_same_origin(self):
        for path, expected_type in (
            ("/", "text/html"),
            ("/styles.css", "text/css"),
            ("/app.js", "text/javascript"),
        ):
            with self.subTest(path=path):
                with self.get_response(path) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn(expected_type, response.headers["Content-Type"])
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                    self.assertEqual(response.headers["X-Frame-Options"], "DENY")
                    self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
                    self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])
                    self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
                    self.assertEqual(
                        response.headers["Permissions-Policy"],
                        "camera=(), microphone=(), geolocation=()",
                    )
                    self.assertGreater(len(response.read()), 0)

    def test_unknown_and_traversal_routes_are_not_exposed(self):
        for path in ("/api/v1/admin", "/../aura_api.py", "/%2e%2e/aura_api.py"):
            with self.subTest(path=path):
                with self.assertRaises(HTTPError) as caught:
                    self.get_response(path)
                self.assertEqual(caught.exception.code, 404)

    def test_post_is_rejected(self):
        request = Request(self.base + "/api/v1/status", method="POST", data=b"{}")
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=2)
        self.assertEqual(caught.exception.code, 405)

    def test_server_refuses_non_loopback_binding(self):
        with self.assertRaises(ValueError):
            create_server(host="0.0.0.0", port=0)
        with self.assertRaises(ValueError):
            create_server(host="192.0.2.1", port=0)

    def test_ipv6_loopback_binding_is_supported(self):
        server = create_server(host="::1", port=0)
        try:
            self.assertEqual(server.server_address[0], "::1")
            self.assertGreater(server.server_port, 0)
        finally:
            server.server_close()

    def test_status_payload_is_explicitly_non_actionable(self):
        payload = status_payload()
        self.assertEqual(payload["mode"], "RESEARCH_ONLY")
        self.assertIs(payload["actionable"], False)


if __name__ == "__main__":
    unittest.main()
