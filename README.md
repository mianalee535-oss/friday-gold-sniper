# F.R.I.D.A.Y. Gold Sniper

## F.R.I.D.A.Y. 2.0 development core

**Strict attestation policy:** No integration, provider, threshold, schedule, or setting is trusted for trading until independently evidenced and recorded. Unverified items remain unavailable and fail closed. See [FRIDAY2_ATTESTATION.md](FRIDAY2_ATTESTATION.md) for the current evidence register. See [NEWS_SOURCE_ATTESTATION.md](NEWS_SOURCE_ATTESTATION.md) for the dedicated economic-news source coverage audit.

The deterministic analysis core lives in `friday2_core.py`. It is being developed separately from the existing `sniper.py` automation so new logic can be tested before any production integration.

### Current analysis features

- Closed-candle OHLC parsing (forming candles are excluded).
- EMA20 and ATR14 calculations.
- Confirmed swing highs/lows and equal highs/lows.
- Fair value gap candidates.
- Rule-based supply/demand and order-block candidates.
- Liquidity sweep and breakout/retest detection.
- Risk gate with an 11-point default stop cap, minimum 1.4R TP1 reward/risk, and default 2R TP2.
- TP2 clipping before a known opposing zone when a safe target remains.
- Position monitoring for stop/TP touches, partial-profit alerts, and reversal warnings.
- Conservative OHLC trade-path evaluator: stop-first when stop and target overlap within one candle; partial exits are accounted for in R multiples.
- Walk-forward backtest runner (`friday2_backtest.py`) that only uses higher-timeframe candles after they have closed, prevents overlapping simulated trades, and reports win rate, expectancy, total R and drawdown.
- Signal validation, 15-minute expiry, and deterministic duplicate IDs.
- `friday2_regime.py`: causal market-regime intelligence for trend, range, volatility, compression, transition and multi-timeframe disagreement. The read-only preview reports its structured output across M5/M15/H1/H4. Informational only; never a standalone trade signal or hard filter. Requires 60 validated closed candles per supplied timeframe and does not resample or fill gaps.
- Multi-timeframe XAUUSD setup candidate engine:
  - H1 and M15 EMA20 bias must agree.
  - M5 needs a fresh liquidity sweep or breakout/retest confirmation.
  - Stop uses a confirmed M5 swing and must remain within the hard risk cap.
  - TP1 is set at 1.5R; TP2 is calculated at 2R by the risk gate.
- Provider-neutral M5/M15/H1 OHLC analysis adapter; it parses completed candles only.
- Free Dukascopy latest-candle adapter for XAUUSD BID prices using the documented `getRealTimeRates` API; the core independently rejects still-forming candles and malformed prices.

### Liquidity & market-structure intelligence (research-only)\n\n`friday2_liquidity_intelligence.py` integrates confirmed swing liquidity, EQH/EQL clusters, previous UTC calendar-day extremes (not broker-session PDH/PDL until a session calendar is attested), level lifecycle (active / swept-reclaimed / accepted break), BOS/CHoCH hypotheses, explicit multi-timeframe alignment/disagreement, supply/demand, order-block and FVG lifecycle, and wick-sweep trap hypotheses across supplied M5/M15/H1/H4 archives. It accepts only validated chronological timezone-aware closed candles and fails closed on malformed or insufficient inputs. Outputs are research-only and never authorize entries or execution. The OHLC-derived labels are technical hypotheses, not proof of institutional order flow. See [MARKET_RADAR_JARVIS_DESIGN.md](MARKET_RADAR_JARVIS_DESIGN.md) for the command-centre visual and UX specification.\n\nThe strict CLI accepts a canonical JSON object with `M5`, `M15`, `H1`, and/or `H4` arrays; each candle must contain exactly `time`, `open`, `high`, `low`, and `close`. Run `python friday2_liquidity_cli.py --input closed-candles.json --output liquidity-intelligence.json`. Input size is capped at 20 MB and each timeframe at 100,000 candles. Invalid schemas or data return `UNAVAILABLE` and a non-zero exit code. The intelligence layer also verifies that timestamp spacing matches the declared timeframe (allowing whole-interval market-data gaps without fabricating candles).\n\n`friday2_liquidity_replay.py` provides bounded prefix-only replay snapshots. Each snapshot sees only candles available at its decision time; future candles are isolated into a separate maximum-up / maximum-down excursion label and cannot alter the snapshot. The replay is descriptive research, not a trade backtest or a predictive-performance claim. It is bounded to 500 candles per timeframe and 200 snapshots per run to keep compute predictable; oversized inputs fail closed.\n\n### Safety boundaries

- This branch produces analysis candidates and alerts only. It does not place broker orders.
- Partial-profit and reversal monitoring never executes trades or silently moves stops/targets.
- The new core remains isolated from the existing live `sniper.py` workflow; this is intentional until a reviewed production cutover.
- Do not run the existing live/manual workflow as a test.
- The pull request must remain unmerged until the new core is reviewed and validated.
- No paid APIs or new paid dependencies are required.

### Persistent signal history foundation

friday2_state.py provides a dependency-free JSON state store for deterministic signal IDs. It atomically writes validated state, detects duplicate IDs across process restarts, keeps the latest 500 IDs, and fails closed on corrupt or unsupported state rather than silently clearing history. The read-only preview runner now loads this history and records each new candidate. The default file is `.friday2_signal_history.json`; set `FRIDAY2_STATE_PATH` to choose another path. The store is single-writer only: callers must prevent concurrent read/modify/write runs with a shared lock.

### Read-only market preview

The optional `friday2_preview.py` runner obtains recent XAUUSD BID candles for M5, M15, H1, and H4 from Dukascopy via the free open-source `dukascopy-node` package. The Node dependency is installed by the development scanner workflow; no Twelve Data API key or paid service is required for this data path. The provider's latest candle may still be forming, so the Python core independently filters each candle by its close time before analysis. The runner prints the candidate/WAIT result and persists candidate IDs to the signal-history file. It does not send WhatsApp messages or place orders.

Install Node.js 22 and the pinned free package before running the preview locally:

```bash
npm install --no-save --no-package-lock dukascopy-node@1.52.0
python friday2_preview.py
```

Dukascopy's real-time method is documented as experimental and may change in future package releases. It is a read-only market-data feed, not a broker execution connection. The scanner workflow reports provider errors or insufficient closed candles as failures rather than presenting an empty-data run as a healthy no-signal scan. It also fails closed before strategy evaluation if the newest candle is older than 20 minutes on M5, 45 minutes on M15, 180 minutes on H1, or 600 minutes on H4; the artifact records raw/closed counts, newest candle time, and its age.

### Tests

Run the core unit tests locally:

```bash
python -m unittest discover -s tests -v
```

GitHub Actions runs the same test suite on pushes to `friday-2.0-dev` and pull requests targeting `main`.

### Detector limitations

Supply/demand and order-block outputs are deterministic technical candidates, not guaranteed institutional levels or discretionary ICT interpretations. They require further historical validation and tuning before any live use. AI visual chart/screenshot interpretation is still unimplemented. No free vision model/runtime has been configured in this GitHub Actions environment, so the core does not pretend to interpret chart images.


### Historical walk-forward backtesting

The offline `friday2_backtest.py` runner accepts a JSON export with three arrays named `M5`, `M15`, and `H1` (H4 coordination is evaluated separately by the read-only preview). Each array contains Twelve Data-style candle objects with `datetime`, `open`, `high`, `low`, and `close` fields. Example structure:

```json
{
  "M5": [{"datetime": "2026-01-01T00:00:00Z", "open": "2000", "high": "2002", "low": "1999", "close": "2001"}],
  "M15": [],
  "H1": []
}
```

Run `python friday2_backtest.py historical_xauusd.json`. The default simulation looks ahead 48 M5 candles (four hours) and uses 120 M5 candles as warm-up. To include an assumed total round-trip spread/slippage cost of 0.30 XAUUSD price points, use `--cost-points 0.30`; the report keeps gross R, deducted cost in R, and net R separately. The default cost is zero because the actual broker spread and execution slippage must be measured rather than guessed. Higher-timeframe history is filtered by its actual candle close time at each decision point to prevent look-ahead leakage. Same-candle stop/target ambiguity is resolved conservatively as stop-first. OPEN trades are excluded from closed-trade win rate and expectancy. A meaningful performance claim requires a sufficiently large, representative historical dataset and subsequent out-of-sample validation; this runner does not invent or generate historical prices.


### Free historical XAUUSD data and backtest workflow

The manual/one-time historical-data workflow uses the public Dukascopy XAUUSD feed through the open-source `dukascopy-node` downloader. It requests BID-side M5, M15, and H1 candles without Twelve Data API credits or API secrets, converts the provider timestamps, and runs the same leakage-aware walk-forward engine. The current default replay window is 2026-10-01 through 2026-12-31 (end date exclusive). The next genuinely forward validation window is 2027-01-01 through 2027-04-01 once those candles are available. Completed April-June, July-September and October-December samples, combined results, trigger breakdown and assumed-cost sensitivity are documented in `FRIDAY2_VALIDATION.md`. The raw dataset and report are uploaded as a 14-day GitHub Actions artifact. Historical candles and the real-time scanner both use Dukascopy through different API methods; quotes and execution can still differ from the user's broker feed. Manual dispatch allows a different range up to 120 days.

The workflow's default transaction cost is zero and therefore represents gross simulated R. Set `cost_points` to a measured round-trip spread/slippage assumption to see net R; do not treat a guessed cost as measured execution. Historical BID bars alone do not reconstruct exact historical spread or fill quality.

The converter can also be run locally after downloading three Dukascopy JSON files:

```bash
python friday2_duka_import.py --m5 xauusd-m5.json --m15 xauusd-m15.json --h1 xauusd-h1.json --output historical_xauusd.json
python friday2_backtest.py historical_xauusd.json --cost-points 0.0
```


### Persistent position monitoring journal

`friday2_positions.py` adds a dependency-free, alert-only JSON journal for positions supplied by a reviewed caller. It validates direction and ordered entry/SL/TP levels, records TP1 partial-profit and reversal warnings, marks SL/TP2 touches terminal, and creates deterministic event IDs so reprocessing the same candle after a restart does not duplicate an alert. It fails closed on corrupt history, caps retained positions/events, and uses atomic replacement. Like the signal store, it is single-writer and must be called under a shared run lock if multiple processes may write. It does not connect to a broker, infer an actual filled position, send WhatsApp messages, or execute/modify orders. Unit tests cover persistence, duplicate suppression, terminal-state handling and invalid input.


### Closed-candle position monitoring integration

`friday2_monitor.py` connects the existing `monitor_position()` engine to `friday2_positions.py`. On each read-only preview scan it processes only newly closed M5 candles for positions already registered in the journal, records TP1/SL/TP2/reversal events, and advances a last-processed-candle checkpoint. The preview workflow restores and saves the journal through GitHub Actions cache between runs. TP1 is retained as a separate event even if a later candle in the same batch reaches SL or TP2; terminal positions are not reprocessed. The scanner output includes a `position_monitoring` summary.

This remains alert-only. A position must first be registered from a trusted, confirmed fill source; the current preview does not connect to a broker account or automatically discover open positions. It does not send WhatsApp alerts or execute/modify orders. The workflow is push/manual-dispatch driven and is not scheduled. Do not treat the cache as a broker-grade transactional database; concurrent writers are not supported. The integration is tested with synthetic closed candles, including TP1-then-stop ordering and restart/replay behavior.


### H4 higher-timeframe context (development)

The read-only Dukascopy adapter now fetches and validates closed-candle H4 data alongside M5/M15/H1. The preview reports H4 EMA20 direction/slope, ATR14, confirmed swing highs/lows and the last closed H4 candle. H4 is intentionally informational only at this stage: it does not block or authorize M5 entries until separate walk-forward tests demonstrate that an H4 filter improves out-of-sample results. The scanner fails closed if H4 provider data is missing or stale, and it excludes a still-forming H4 candle from the context calculation. The helper and adapter are covered by unit tests. The preview now also classifies any M5 candidate against H4 as ALIGNED, COUNTER_TREND, NEUTRAL, UNAVAILABLE, or NO_SETUP. This coordination is explicitly informational and does not alter candidate eligibility; a hard H4 filter must first prove benefit in walk-forward and out-of-sample tests.


### Plan A sweep-reversal detector (development)

`friday2_plans.py` now contains a standalone, deterministic Plan A detector. It requires a closed candle to wick through a sell-side/buy-side liquidity level and close back inside, followed by the very next closed candle confirming a directional displacement close beyond the sweep candle. The displacement body must be at least 50% of its range and at least 0.45 ATR by default. A sweep alone is never a candidate, and Plan A does not require a retest. When levels are not supplied, the detector derives confirmed swing highs/lows, EQH/EQL and rolling 60-candle extremes strictly from candles preceding the sweep candle.

The detector is now wrapped by `analyze_plan_a_setup()`, which runs M5 sweep/displacement through M15/H1 EMA20 direction-and-slope alignment, a sweep-extreme-anchored stop, volatility and 11-point stop limits, opposing M15 supply/demand and order-block checks, the shared risk gate, and signal expiry/deduplication. The read-only preview reports this separately as `plan_a_analysis`; it does not replace or silently override the existing baseline scanner candidate. It rejects invalid chronology and future-dated candles. This remains a candidate-only development engine: global session/news filters, location-direction prohibitions, trap lifecycle validation, score threshold, and final global NO-TRADE gates still require implementation and validation. CHAOS_SHIELD and cross-plan arbitration are integrated as described in the latest status section. It never places orders.


### Plan B breakout/retest detector (development)

`friday2_plans.py` now also includes a deterministic Plan B detector. It derives confirmed swing levels only from candles available before each breakout, requires a directional breakout candle with a minimum ATR-normalized body and strong close location, then waits for a genuine level retest and directional rejection/hold within at most 20 closed candles. A candidate is emitted only when the latest closed candle is the confirming retest; a later candle makes that setup stale rather than replaying it. The detector is wrapped by `analyze_plan_b_setup()`, which applies the same M15/H1 direction-and-slope alignment, retest-extreme-anchored stop, volatility/11-point limits, opposing-zone checks, shared risk gate and signal lifecycle as Plan A. The read-only preview reports it separately as `plan_b_analysis`; it does not silently replace the baseline scanner result. Plan B is independently evaluated, and global session/news filters and trap lifecycle validation remain pending; CHAOS_SHIELD and cross-plan arbitration are integrated but still require historical calibration. No orders are placed.

### Latest safety integration status (2026-12-31)

- Cross-plan arbitration is integrated in the read-only preview. It validates candidate direction and ordered entry/stop/targets, enforces the 11-point stop cap, selects a single valid candidate, and returns `NO_TRADE` if two or more plans produce simultaneous candidates. No unvalidated priority ranking is used.
- `friday2_chaos.py` provides a preliminary CHAOS_SHIELD for abnormal range spikes, sustained range expansion and opening gaps. A `CHAOS` or `UNAVAILABLE` result blocks fresh entries while existing-position monitoring remains active. Its thresholds are preliminary and still require walk-forward calibration.
- `friday2_traps.py` detects false-breakout and failed-retest trap warnings from closed M5 candles. A confirmed warning blocks fresh candidates for that scan. Multi-scan trap lifecycle and historical calibration remain pending.
- Latest core CI run for commit `ac5fe8adde7801b08aa74cc1c3960f1e65cd476c` completed successfully: **178 unit tests passed**.
- These checks do not establish profitable performance or production readiness. Global session/news filters, trap lifecycle validation, representative walk-forward and out-of-sample stress tests, WhatsApp delivery, broker-confirmed position discovery, and a free AI chart-vision path remain incomplete.
- The development PR remains unmerged and the existing `sniper.py` workflow remains isolated and unchanged. No live cutover is authorized by this status update.

### Global session and news risk gate (development)

`friday2_global_risk.py` adds a final fail-closed gate for new entries. It requires a verified OPEN session and a CLEAR high-impact-news status with a timezone-aware verification timestamp no older than 30 minutes. Closed sessions or active news block entries; missing, malformed, future-dated or stale context is UNAVAILABLE and also blocks entries. Existing-position monitoring remains independent.

A free USD high-impact economic-news adapter is now connected through `friday2_news.py`, using the public ShowMyTrades JSON endpoint (no API key). It requests USD high-impact events, uses the provider's UTC server clock, validates the response schema and event timestamps, and blocks new entries 30 minutes before through 30 minutes after an event. Provider clock skew, malformed data, oversized responses, HTTP/network errors, or invalid events return `UNAVAILABLE` and fail closed. The API documents a 15-minute cache; the adapter runs once per preview scan and does not poll continuously. Its public documentation describes the endpoint, fields, clock and cache: https://showmytrades.com/docs/api/economic-calendar.

**Important:** the economic-news dimension is now implemented, but this does not yet make the overall global gate operational. Broker-specific XAUUSD trading-session hours are not verified, so the preview deliberately still passes `session_status=UNAVAILABLE`. Consequently, fresh entries remain blocked even when the news feed is clear. The feed is a third-party schedule and cannot guarantee coverage of surprise announcements or last-minute changes; independent source validation and historical news-filter testing remain outstanding. No live entries are authorized by this integration.


### Integrated historical replay foundations (development)

The first reusable replay increment is in `friday2_replay.py`: it admits only fully closed candles at a timezone-aware decision time and reports observed timeframe gaps without assuming that a gap is a market closure or data fault. Boundary, future-data isolation, chronology and gap-reporting tests are in `tests/test_friday2_replay.py`. This is not yet the integrated Plan A/B/C replay. See [FRIDAY2_INTEGRATED_REPLAY.md](FRIDAY2_INTEGRATED_REPLAY.md) for the full design, historical-input blockers and acceptance tests. Historical news/session evidence remains unavailable, so replay eligibility must remain fail-closed.


### Market regime validation lab (research-only)

`friday2_regime_validation.py` performs a causal walk-forward audit of the deterministic regime heuristic. At each decision candle it calls the classifier with only the closed-candle prefix available at that timestamp; the following `horizon` candles are isolated for outcome labels. The report includes regime agreement counts, directional accuracy and coverage, volatility agreement, transition precision/recall, compression persistence precision/recall, and a confusion-count matrix. Overlapping forward windows are explicitly dependent and must not be treated as independent samples.

The forward labels are transparent heuristic outcome definitions based on displacement/path efficiency and realized range relative to prior ATR. They are not objective ground truth, calibrated probabilities, or trade outcomes. This tool does not simulate entries, fills, spread, slippage, stops, targets, or PnL. Run it locally from a Python caller by importing `validate_market_regime` from `friday2_regime_validation`; provide a validated chronological `list[Candle]`, a timeframe label, and optionally a maximum inter-candle gap. Invalid archives fail closed. Results remain `research_only`.


Run the validation lab against the same historical JSON export used by the walk-forward backtest:

```bash
python friday2_regime_validation_cli.py --input historical_xauusd.json --output regime-validation-report.json --horizon 12 --warmup 60 --step 12
```

The historical workflow runs this report for each supplied M5/M15/H1/H4 archive and stores `regime-validation-report.json` in the same 14-day artifact as the raw data. A 12-bar step avoids overlapping forward-label windows within each timeframe; the report still describes label rules as heuristics rather than ground truth.

For a temporal holdout, preserve the pre-holdout candles as warm-up history and score only decisions inside the requested window:

```bash
python friday2_regime_validation_cli.py --input historical_xauusd.json --output regime-validation-report.json --horizon 12 --warmup 60 --step 12 --holdout-from 2026-10-01T00:00:00Z --holdout-to 2027-01-01T00:00:00Z
```

The report separately includes exact-timestamp multi-timeframe directional conflict counts. Missing timeframe validation or no common decision timestamps is reported as unavailable/insufficient overlap, not silently treated as agreement. The October-December 2026 window is a temporal holdout diagnostic, not a pristine untouched scientific holdout if its results are subsequently used to tune thresholds.
