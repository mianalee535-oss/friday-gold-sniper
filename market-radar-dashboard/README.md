# F.R.I.D.A.Y. MARKET RADAR — Dashboard workspace

This directory contains the responsive, research-only dashboard shell. It is not a live trading product and does not generate or execute signals.

## Local research imports

The Evidence section accepts two JSON export types. Files are parsed and rendered in the browser only; they are not uploaded or persisted by this page. Imports are limited to 10 MB.

### Radar scan

Export the object returned by `scan_market_events(...)` or `scan_market_events_with_mapped_levels(...)`.

Required top-level fields:

- `status`: `SCANNED` or `SCANNED_LEVELS_UNAVAILABLE`
- `research_only`: `true`
- `actionable`: `false`
- `events`: array, at most 5,000 entries

Each event must include `event_id`, `event_type`, `time`, `evidence` (object), `interpretation`, `research_only: true`, and `actionable: false`.

### Prediction audit

Export the object returned by `audit_prediction_outcomes(...)`.

Required top-level fields:

- `status: "AUDITED"`
- `research_only: true`, `actionable: false`
- `summary` with non-negative integer counts for `HIT_TARGET`, `HIT_STOP`, `EXPIRED`, `AMBIGUOUS`, and `INCOMPLETE`
- `outcomes` array with unique prediction IDs, valid outcome labels, and observed/horizon bar counts

The dashboard cross-checks summary counts against the outcome records. It rejects malformed or actionable payloads. The displayed target rate is only the target share among resolved target/stop outcomes; it is not a complete performance measure and does not account for costs, slippage, exposure, or portfolio drawdown.

## Security and integrity

- Rendering uses text nodes, not imported HTML.
- Invalid payloads are rejected; imported values never become executable signals.
- No quote, price, event, or accuracy is fabricated.
- No live provider, account, broker, or notification integration is present.
- Browser import is for inspection only; it is not a replacement for server-side validation or a tamper-evident prediction ledger.

## Development checks

```sh
node --check market-radar-dashboard/app.js
node --test tests/test_market_radar_dashboard.cjs
python -m unittest tests.test_market_radar_dashboard -v
```
