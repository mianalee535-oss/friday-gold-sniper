"""Tests for AURA's read-only local API foundation."""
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

    def get_json(self, path):
        with urlopen(self.base + path, timeout=2) as response:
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

    def test_unknown_route_is_not_exposed(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/v1/admin", timeout=2)
        self.assertEqual(caught.exception.code, 404)

    def test_post_is_rejected(self):
        request = Request(self.base + "/api/v1/status", method="POST", data=b"{}")
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=2)
        self.assertEqual(caught.exception.code, 405)

    def test_status_payload_is_explicitly_non_actionable(self):
        payload = status_payload()
        self.assertEqual(payload["mode"], "RESEARCH_ONLY")
        self.assertIs(payload["actionable"], False)


if __name__ == "__main__":
    unittest.main()
