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
  --ledger ./aura-ledger.jsonl \\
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
