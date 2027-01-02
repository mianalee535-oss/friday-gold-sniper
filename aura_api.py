"""AURA local, read-only API and static dashboard host.

The service exposes process health and fail-closed gate availability only.
It does not fetch market data, run scans, authenticate providers, or emit
signals. It binds to loopback only and serves a small static-file allowlist.
"""
from __future__ import annotations

import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


API_VERSION = "1"
DASHBOARD_DIR = Path(__file__).resolve().parent / "aura-dashboard"
STATIC_ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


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


class IPv6ThreadingHTTPServer(ThreadingHTTPServer):
    """Threading server bound specifically to IPv6 loopback."""

    address_family = socket.AF_INET6


class AURARequestHandler(BaseHTTPRequestHandler):
    """Read-only JSON API and allowlisted dashboard assets."""

    server_version = "AURAReadOnlyAPI/1"

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler contract
        path = urlsplit(self.path).path
        if path == "/api/v1/health":
            self._send_json(200, {"status": "ok", "api_version": API_VERSION})
        elif path == "/api/v1/status":
            self._send_json(200, status_payload())
        elif path in STATIC_ASSETS:
            filename, content_type = STATIC_ASSETS[path]
            try:
                body = (DASHBOARD_DIR / filename).read_bytes()
            except OSError:
                self._send_json(503, {"error": "dashboard_asset_unavailable"})
            else:
                self._send_bytes(200, body, content_type)
        else:
            self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        self._send_json(405, {"error": "method_not_allowed"})

    def log_message(self, format: str, *args: Any) -> None:
        """Avoid writing request data to stdout by default."""
        return


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create a loopback-only API/dashboard server."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must be a non-empty loopback address")
    host = host.strip()
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("AURA API may only bind to loopback; remote binding is disabled")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("port must be an integer between 0 and 65535")
    server_class = IPv6ThreadingHTTPServer if host == "::1" else ThreadingHTTPServer
    return server_class((host, port), AURARequestHandler)


def main() -> None:
    server = create_server()
    print(f"AURA local dashboard/API listening on http://127.0.0.1:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
