"""AURA read-only local API foundation.

This service exposes truthful process health and gate availability only. It does
not fetch market data, run scans, authenticate providers, or emit signals.
Bind to loopback unless a separately reviewed deployment layer is added.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


API_VERSION = "1"


def status_payload() -> dict[str, Any]:
    """Return conservative status until trusted providers are integrated."""
    return {
        "api_version": API_VERSION,
        "system": "A.U.R.A.",
        "mode": "RESEARCH_ONLY",
        "research_only": True,
        "actionable": False,
        "gates": {
            "market_data": "UNAVAILABLE",
            "session": "UNAVAILABLE",
            "news": "UNAVAILABLE",
            "execution": "UNAVAILABLE",
        },
        "capabilities": {
            "live_market_data": False,
            "continuous_scanning": False,
            "broker_connection": False,
            "notifications": False,
        },
    }


class AURARequestHandler(BaseHTTPRequestHandler):
    """Small read-only JSON API handler; unknown paths are not exposed."""

    server_version = "AURAReadOnlyAPI/1"

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler contract
        if self.path == "/api/v1/health":
            self._send_json(200, {"status": "ok", "api_version": API_VERSION})
        elif self.path == "/api/v1/status":
            self._send_json(200, status_payload())
        else:
            self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        self._send_json(405, {"error": "method_not_allowed"})

    def log_message(self, format: str, *args: Any) -> None:
        """Avoid writing request data to stdout by default."""
        return


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create the API server; loopback is the safe default."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must be a non-empty string")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("port must be an integer between 0 and 65535")
    return ThreadingHTTPServer((host, port), AURARequestHandler)


def main() -> None:
    server = create_server()
    print(f"AURA read-only API listening on http://127.0.0.1:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
