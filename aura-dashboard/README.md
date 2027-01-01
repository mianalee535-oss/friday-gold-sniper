# A.U.R.A. Static Research Workspace

This is a static, responsive preview of the independent AURA research interface.

## Current truth
- All four critical gates display UNAVAILABLE because live providers are not connected.
- No market price, trade setup, probability, or live signal is fabricated.
- The page does not run the Python research engine.
- It is not connected to a broker or notification service.

## Free static hosting preparation
The folder `aura-dashboard` is the static output directory. It has no build step,
no paid dependency, no CDN, no external font, and no API key requirement.
Cloudflare Pages deployment has not been performed; account authorization and
the final backend/API connection remain separate steps.

## Cloudflare Pages settings (when deployment is authorized)

- Framework preset: None
- Build command: leave empty
- Build output directory: `aura-dashboard`
- Root directory: repository root
- Use the free static Pages tier; do not enable paid add-ons for this preview.

Deployment has not been performed. The Python research engine still needs a
separate, trusted API/backend connection before this page can show real replay
or market data.

## Local report viewer

Open `index.html` in a modern browser. Under **Replay & ledger viewer**:

- Select the JSON report written by `aura_cli.py --output report.json`.
- Select the JSONL file passed to the CLI's `--ledger` option to view its latest records.
- Imports are read locally in the browser; the page does not upload files to a server.
- The replay viewer rejects reports not explicitly marked `research_only: true` and `actionable: false`.
- The ledger viewer checks basic JSON structure, allowed research states, sequence continuity and hash-field formatting. It does **not** recompute SHA-256 record hashes or verify chain links; use the Python ledger verifier for integrity verification.
- Both views are informational only and do not connect to live market data, a broker or signal delivery.
