# A.U.R.A. Research Workspace

The dashboard is a static, responsive research-only interface. The optional
Python local service serves the dashboard and its read-only status API from the
same loopback origin, so the browser does not need cross-origin permissions.

## Local dashboard + API

From the repository root, run:

```bash
python aura_api.py
```

Then open **http://127.0.0.1:8765/**. The service serves only the dashboard's
`index.html`, `styles.css`, and `app.js` plus these read-only endpoints:

- `GET /api/v1/health` — process health only.
- `GET /api/v1/status` — truthful system state and gate availability.
- Other paths return 404; POST requests return 405.

The service binds to loopback only. Remote binding, market feeds, scanning,
broker connections, notifications, and signal emission are not implemented.
All four critical gates remain `UNAVAILABLE`; the mode remains
`RESEARCH_ONLY` and actionable output remains disabled.

## Current limitations

- The page does not run the Python research engine or start historical replay.
- It is not connected to a broker, market-data provider, or notification service.
- The status API confirms process status only; it does not verify trading gates.
- The ledger viewer checks JSON structure, allowed research states, sequence
  continuity and hash-field formatting. It does **not** recompute SHA-256 record
  hashes or verify chain links; use the Python ledger verifier for integrity.

## Free static hosting preparation

The `aura-dashboard` folder remains deployable as a static site with no build
step, paid dependency, CDN, external font, or API key. Cloudflare Pages
deployment has not been performed. A static Pages deployment has no Python API
attached, so the status panel will correctly remain offline unless a separately
reviewed same-origin backend/proxy is provided. Do not point the dashboard at an
untrusted or cross-origin API.

Suggested Cloudflare Pages settings (only when deployment is authorized):

- Framework preset: None
- Build command: leave empty
- Build output directory: `aura-dashboard`
- Root directory: repository root
- Free static Pages tier only; no paid add-ons.

## Local report viewer

Under **Replay & ledger viewer**, select the JSON report written by
`aura_cli.py --output report.json` and the JSONL ledger file. Imports remain
browser-local; files are not uploaded to the server. Replay reports must be
explicitly marked `research_only: true` and `actionable: false`.
