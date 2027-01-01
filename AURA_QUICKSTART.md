# A.U.R.A. research quick start

## Historical CSV observation replay

AURA can import a strict OHLC CSV and run a causal, research-only observation
replay. No API key or paid service is required.

Required CSV columns:

```csv
open_time,close_time,open,high,low,close
2027-01-01T00:00:00Z,2027-01-01T00:15:00Z,100.0,101.0,99.0,100.5
```

Optional column: `volume`. Timestamps must include an explicit timezone.
AURA does not infer timezone, price side, instrument, interval, or volume source.

Example:

```bash
python aura_cli.py \
  --csv ./history.csv \
  --instrument XAUUSD \
  --interval M15 \
  --price-side MID \
  --as-of 2027-11-30T23:45:00Z \
  --source-id my-broker-export-2027 \
  --volume-provenance BROKER \
  --ledger ./aura-ledger.jsonl \
  --output ./aura-replay.json
```

Use the exact close timestamp of the last candle for `--as-of`, with its
timezone offset. Set `--price-side` to the actual archive semantics (BID, ASK
or MID); do not guess. Set volume provenance to the true source, or leave the
default `UNAVAILABLE` if it is unknown.

Add `--include-observations` to include each per-candle observation in the
JSON report. The default output contains only the summary.

## Important limitations

- This is a historical **observation replay**, not a trading backtest.
- It does not calculate fills, PnL, spread, slippage, commissions, swap,
  probability, or strategy expectancy.
- The structure and momentum detectors share the same OHLC evidence origin;
  AURA will not count them as independent confirmation.
- Session and news validators require trusted provider snapshots. This replay
  does not invent those inputs, so those gates remain unavailable.
- All outputs remain research-only and non-actionable.
- The static dashboard is a preview and does not run this Python engine.

If `--ledger` is supplied, each replay observation is batch-written to the
hash-chained JSONL research ledger. The write is atomic and all records are
validated before commit. Replaying the same dataset with the same detector
version into the same ledger is rejected as a duplicate; use a fresh ledger
for a separate experiment. The file store is single-writer.

## Optional free public XAUUSD historical source

If the local archive is unavailable, the open-source `dukascopy-node` CLI
(version 1.52.0, MIT-licensed) can download XAUUSD M15 historical candles from
Dukascopy's publicly available API. Its CLI supports BID/ASK candle sides,
CSV output, caching and retries. The tool itself is not affiliated with,
endorsed or vetted by Dukascopy Bank SA, so treat the data as a candidate
research source and validate it independently before relying on it.

With Node.js/npm available, download Jan-Nov 2026 (the end date is exclusive):

```bash
npx --yes dukascopy-node@1.52.0 \
  -i xauusd -from 2026-01-01 -to 2026-12-01 \
  -t m15 -p bid -f csv --cache --retries 3 --batch-pause 2000 \
  --directory ./data --file-name xauusd-m15-bid-2026
```

Do not add `-v` unless the volume units and provenance are understood. The
default export has no volume column. Then import and replay it:

```bash
python aura_cli.py \
  --csv ./data/xauusd-m15-bid-2026.csv --input-format dukascopy \
  --instrument XAUUSD --interval M15 --price-side BID \
  --as-of 2026-12-01T00:00:00Z \
  --source-id dukascopy-public-xauusd-m15-bid \
  --volume-provenance UNAVAILABLE \
  --ledger ./aura-ledger.jsonl --output ./aura-replay.json
```

The Dukascopy importer converts Unix-millisecond UTC candle-open timestamps
into explicit open/close times and preserves the selected BID/ASK side. It
rejects a volume column unless a provenance label is explicitly supplied.


## Finite batch evaluation (Python API)

The caller may prepare a list of research-cycle mappings and pass it to
`aura_scanner.scan_research_batch(cycles, ledger_path=...)`. Each mapping
must include the same inputs accepted by `evaluate_research_cycle`:
findings, validated market/session/news reports, instrument, timezone-aware
occurred_at, detector_versions, and market_snapshot. This is a finite
caller-driven batch only; no background scheduler or live data connection is
provided. Duplicate instrument/timestamp identities are refused. All outputs
remain research-only and non-actionable.


### Optional archive gap guard

For instruments where the expected candle schedule is known, the replay CLI
accepts `--max-gap-seconds` to reject inter-candle gaps above a strict
threshold, for example `--max-gap-seconds 900` for a continuously traded
15-minute archive. Leave it unset where legitimate session, weekend or
holiday closures have not been modelled. A single universal threshold is not
safe across all instruments and trading calendars.


## Local dashboard and read-only API

From the repository root, run:

```bash
python aura_api.py
```

Open http://127.0.0.1:8765/ to load the dashboard and its same-origin API.
The service binds to loopback only and serves a small allowlist of dashboard
assets plus GET-only health/status endpoints. It does not connect to a market
feed, run scans, verify session/news gates, connect to a broker, or emit
actionable signals. All four critical gates remain UNAVAILABLE.
