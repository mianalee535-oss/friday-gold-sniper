# F.R.I.D.A.Y. 2.0 Attestation Register

**Policy:** No provider, data source, threshold, schedule, setting, or integration may be trusted or enabled for trading until its authoritative evidence, exact scope, and independent validation are recorded here. Unknown or unsupported claims remain `UNVERIFIED` / `UNAVAILABLE`; fail closed. Documentation of an API contract is not proof of data completeness, broker equivalence, or strategy profitability.

**Audit date:** 2026-12-31  
**Branch:** `friday-2.0-dev`  
**Scope:** First-pass audit of current read-only market-data and economic-calendar integrations. This is not production approval.

## Status definitions

- **CONTRACT VERIFIED:** Official provider/library documentation supports the specific endpoint, parameters, symbols, output fields, or behavior.
- **LIMITED / EXPERIMENTAL:** The documented feature has explicit limitations that prevent a stronger reliability claim.
- **NOT ATTESTED:** Evidence does not establish the exact operational suitability, completeness, broker/account match, threshold, or trading rule.
- **BLOCKED:** Must not authorize new entries until the missing attestation is completed.

## 1. Dukascopy / dukascopy-node market data

| Claim | Evidence | Result |
|---|---|---|
| `xauusd` is a supported instrument ID | dukascopy-node XAU/USD instrument page | CONTRACT VERIFIED |
| M5, M15, H1, H4 and BID/ASK are supported data options | dukascopy-node real-time API documentation | CONTRACT VERIFIED |
| `getRealTimeRates` can return a still-forming candle | Real-time API documentation explicitly says latest candle/hour may still be in progress | CONTRACT VERIFIED; code must continue excluding forming candles |
| Real-time API is stable/permanent | Documentation explicitly labels it experimental and says options may change in a minor release | NOT ATTESTED |
| Dukascopy prices match the user's broker's XAUUSD quotes, spread, fills or trading sessions | Library states it is not affiliated with, endorsed or vetted by Dukascopy Bank; data source is not the user's broker | NOT ATTESTED |
| Feed is suitable as the sole production execution reference | No broker-side equivalence or execution evidence | NOT ATTESTED; read-only research only |

Sources:
- https://www.dukascopy-node.app/downloading-real-time-data
- https://www.dukascopy-node.app/instrument/xauusd
- https://www.dukascopy-node.app/

**Decision:** Keep the adapter read-only and experimental. Do not infer broker price equivalence, spread, fills, session hours, or execution quality from it. Keep freshness and closed-candle checks. Before any live reliance, compare synchronized BID/ASK observations against the actual broker feed over representative market conditions and document discrepancies.

## 2. ShowMyTrades economic calendar

| Claim | Evidence | Result |
|---|---|---|
| Public endpoint and no-key access | Provider API documentation | CONTRACT VERIFIED |
| `currency`, `impact`, `days`, `format` parameters | Provider API documentation | CONTRACT VERIFIED |
| UTC `server_time` and event `ts` fields | Provider API documentation and example JSON | CONTRACT VERIFIED |
| Nine supported currencies and impact labels | Provider API documentation | CONTRACT VERIFIED |
| Calendar cache is 15 minutes; window starts six hours in the past | Provider API documentation | CONTRACT VERIFIED |
| Calendar is complete and release timing is guaranteed | Provider explicitly disclaims completeness/timing guarantees and serves aggregated public-source data as-is | NOT ATTESTED |
| USD-only, high-impact-only filter is sufficient for XAUUSD | API docs describe classifications but do not prove this policy captures every gold-moving event | NOT ATTESTED |
| 30-minute pre/post protection is optimal for this strategy | Current code constant; no strategy-specific evidence or walk-forward calibration | NOT ATTESTED |
| Provider's impact/confidence classifications are independently validated | Provider describes its own classification and confidence fields; no independent validation in this repository | NOT ATTESTED |

Sources:
- https://showmytrades.com/docs/api/economic-calendar
- https://showmytrades.com/guides/free-economic-calendar-api-for-trading-bots

**Decision:** The endpoint contract is documented, but the feed is not independently certified as complete or sufficient for gold risk control. The current `USD + high impact + 30/30 minute` rule is a provisional policy, not an attested trading rule. Keep the global entry gate fail-closed. A `CLEAR` result from this one provider must not be described as proof that no market-moving event exists.

## 3. Global risk / session gate

- The current preview explicitly passes `session_status="UNAVAILABLE"`.
- Broker-specific XAUUSD session hours, daily breaks, holiday schedules, and daylight-saving behavior have not been attested for the user's actual broker/account.
- Therefore `global_risk.allow_new_entries` must remain `false`, regardless of a CLEAR calendar response.

**Status: BLOCKED. No new entries authorized.**

## 4. Code-level observations requiring follow-up

1. The news adapter currently evaluates USD high-impact events only and uses 30-minute pre/post windows. These values need explicit strategy approval and historical/out-of-sample evidence before being treated as validated.
2. The calendar provider's own documentation says it cannot guarantee completeness or timing. A single-provider CLEAR cannot certify a risk-free news window.
3. The real-time Dukascopy API is experimental. Add monitoring for API/schema changes and maintain fail-closed behavior.
4. Dukascopy-node is not the user's broker. BID-only strategy inputs do not represent executable ASK/BID spread or actual fills.
5. The current preview is read-only. No order execution or WhatsApp delivery should be inferred from scanner success.

## 5. Attestation required before production

- Identify the exact broker and account/server product through user-confirmed, non-secret information.
- Obtain official broker documentation for XAUUSD trading hours, daily break, holiday schedule, timezone and DST rules; cross-check against observed broker platform data over multiple weeks.
- Compare Dukascopy feed against broker BID and ASK data; quantify price and timestamp differences.
- Independently assess economic-calendar coverage and event classifications; retain source attribution and uncertainty.
- Validate USD-only/high-impact selection and pre/post buffers using documented strategy requirements plus walk-forward and out-of-sample tests. Do not tune thresholds to a single recent sample.
- Record each evidence URL, retrieval date, scope, test artifact, reviewer decision and next review date.

**No item marked NOT ATTESTED may be silently promoted to VERIFIED. Any material source, API, broker, or policy change requires re-attestation.**


## 6. Indicator formula and strategy-parameter audit

### Mathematical formula checks

| Item | Code behavior | Evidence comparison | Result |
|---|---|---|---|
| EMA recurrence | `k=2/(period+1)`; SMA seed then recursive weighted update | Standard EMA recurrence uses smoothing factor (2/(n+1)) | FORMULA CONSISTENT; period 20 and use as directional filter are strategy choices, not validated |
| True Range | `max(high-low, abs(high-prev_close), abs(low-prev_close))` | Matches TradingView's documented True Range definition | FORMULA VERIFIED |
| Current `atr(..., 14)` | Arithmetic mean of last 14 True Range values | This is an SMA-smoothed ATR variant; TradingView says its default ATR uses RMA/Wilder but supports SMA as an alternative | FORMULA IS A VALID SMA VARIANT; DO NOT LABEL IT WILDER ATR |
| Wilder ATR14 | Not implemented by current `atr()`; Wilder recurrence uses previous ATR and factor (1/n) | TradingView and Fidelity describe Wilder smoothing | NOT IMPLEMENTED |

Sources:
- TradingView ATR definition, True Range formula, and selectable smoothing methods: https://www.tradingview.com/support/solutions/43000501823-average-true-range-atr/
- Fidelity ATP formula reference (Wilder smoothing): https://www.fidelity.com/products/atp/content/wsFuncRef_US.pdf
- EMA recurrence formula: https://link.springer.com/article/10.1186/2251-712X-8-5

**Documentation/test action completed:** The `atr()` function now explicitly documents that it returns an SMA-smoothed True Range average, not Wilder/RMA ATR, and a dedicated unit test locks that behavior. This does not approve the method for production. Before relying on ATR-dependent thresholds, decide whether the strategy intends SMA-ATR or Wilder/RMA-ATR. Do not silently switch smoothing because that changes every ATR-scaled detector and stop filter. Add cross-platform parity fixtures before selecting a canonical variant.

### Strategy thresholds — all NOT ATTESTED

The following values are present in code but no authoritative source can establish that they are optimal or safe for this XAUUSD strategy. They require documented rationale, representative walk-forward tests, out-of-sample validation and sensitivity analysis. Do not promote them to approved production settings solely because unit tests pass.

| Parameter / rule | Current code value | Audit result |
|---|---:|---|
| EMA trend period | 20 | Common indicator parameter, but timeframe/strategy suitability NOT ATTESTED |
| ATR lookback | 14 | Common period, but selected SMA smoothing and suitability NOT ATTESTED |
| Stop hard cap | 11.0 XAUUSD price points | NOT ATTESTED; broker contract/point convention and risk sizing not established |
| Minimum TP1 reward/risk | 1.4R | NOT ATTESTED |
| TP2 target | 2.0R | NOT ATTESTED |
| Plan A TP1 | 1.5R | NOT ATTESTED |
| Plan A displacement body | 50% of candle range and 0.45 ATR | NOT ATTESTED |
| Plan B breakout/retest body | 0.45 ATR / 0.20 ATR | NOT ATTESTED |
| Plan B retest window | Up to 20 M5 candles | NOT ATTESTED |
| Structure/EQH/EQL tolerance | 0.15 ATR with 0.01 floor | NOT ATTESTED |
| OB impulse threshold | 1.2 ATR | NOT ATTESTED |
| Breakout/retest fixed tolerance | 0.05 price points | NOT ATTESTED |
| Trap tolerance | 0.10 ATR with 0.01 floor | NOT ATTESTED |
| Trap lookback / retest window | 40 / 20 candles by default | NOT ATTESTED |
| Data freshness limits | M5 20 min; M15 45 min; H1 180 min; H4 600 min | NOT ATTESTED; broad operational thresholds have no provider/broker publication-latency evidence |
| CHAOS_SHIELD baseline/watch | 20 / 3 candles | NOT ATTESTED |
| CHAOS spike / expansion / gap multiples | 3.0x / 2.5x / 1.5x | NOT ATTESTED |
| Plan C Asian range time and range bounds | 08:00–12:00 Asia/Muscat; 0.30-point edge tolerance; 1.0–20.0-point range width; 48 contiguous M5 candles | NOT ATTESTED; these are code constants, not proof of a market-session definition or optimal thresholds |
| Plan A liquidity lookback | Rolling 60 M5 candles | NOT ATTESTED |
| Plan B max retest period | 20 M5 candles | NOT ATTESTED |

### Pattern-definition limitations

- Swing highs/lows use a two-candle left/right pivot confirmation by default. This is a deterministic local definition, not proof of institutional liquidity.
- FVG, order block, supply/demand, liquidity sweep, and breakout/retest labels are implementation-specific candidate definitions. No universal authoritative standard can certify these labels as actual institutional order flow.
- A unit test proves the code behaves as specified on its fixture; it does not prove a pattern predicts future price movement.
- H4 is informational, and no score threshold/priority model is attested. No signal score may be treated as calibrated confidence.

**Decision:** Keep all strategy candidates in development/read-only status. The formula-level True Range and EMA recurrence can be documented as mathematical definitions, but all strategy periods, tolerances, pattern rules, stop/target limits and CHAOS/trap thresholds remain unapproved for production until empirical validation is complete.



### Additional structural implementation checks

- `swing_points(left=2,right=2)` confirms a pivot only after two candles to its right. This is a causal confirmation rule, but the two-bar pivot width is a strategy parameter and is NOT ATTESTED.
- `equal_levels()` uses an ATR-derived tolerance (0.15 ATR with 0.01 floor), averages paired levels, rounds to 2 decimals and merges nearby clusters using half-tolerance. The algorithm is deterministic; the tolerance, rounding precision and clustering method are NOT ATTESTED against broker tick size or XAUUSD quote precision.
- Supply/demand zone boundaries use pivot wick/body edges and close-through invalidation. These are explicit local definitions, not externally certified universal zone rules.
- Order blocks use the last opposite-colour candle in a five-candle search before a 1.2-ATR structure-breaking impulse. This is a local heuristic; both search depth and impulse threshold are NOT ATTESTED.
- Plan C labels 08:00–12:00 Asia/Muscat as its range window. No evidence currently establishes that this is the correct or advantageous session definition for the intended XAUUSD strategy. Treat the timezone conversion mechanics as software behavior only, not market-session attestation.
- The current EMA function is seeded with the arithmetic mean of the first period values, then uses the conventional (2/(n+1)) recurrence. Formula-level consistency does not attest that EMA20 is a useful filter on M5/M15/H1/H4.



## 7. Historical backtest evidence and applicability

The repository's `FRIDAY2_VALIDATION.md` records four quarterly Dukascopy BID-side samples (2026 Q1–Q4): 541 closed trades, 40.48% win rate, +0.0388R gross expectancy, +20.9879R gross total and 35.1716R maximum drawdown, with four unresolved trades excluded. The report also records negative expectancy in Q3 (-0.0071R) and Q4 (-0.0658R), and a cost sensitivity in which an assumed 0.20-point round-trip cost changes combined expectancy to -0.0115R.

**Interpretation:** This is weak and deteriorating historical evidence, not attestation of an edge. The aggregate gross expectancy is thin, recent quarters are negative, and even a hypothetical small cost assumption reverses the aggregate result. Costs are scenarios, not measured broker spread, commission or slippage. Do not describe the strategy as profitable or production-ready.

### Backtest scope limitations found in source

- `friday2_backtest.py` calls only the baseline `analyze_xauusd_setup()` engine. It does not replay the integrated Plan A/B/C engines, H4 coordination, CHAOS_SHIELD, trap blocking, cross-plan arbitration, economic-news gate, or broker-specific session gate. Therefore these statistics do **not** validate the full current F.R.I.D.A.Y. 2.0 pipeline.
- The workflow downloads Dukascopy BID candles only. It cannot establish executable ASK entry/exit prices, historical spread, commissions, slippage, broker fills, or the user's broker's price equivalence.
- The current cost grid (0.00, 0.05, 0.10, 0.20, 0.30, 0.50 points) is explicitly hypothetical. It is not evidence that these are realistic cost levels.
- The test uses a fixed 48-M5-candle (four-hour) exit lookahead, 120-M5 warmup, non-overlapping simulated positions and stop-first same-candle ambiguity. These are simulation assumptions; their suitability is NOT ATTESTED.
- The historical report lists Actions run IDs and summary statistics, but this audit has not independently re-downloaded and re-computed every original artifact. Treat reported results as repository-recorded evidence pending reproducibility check.

**Status:** Historical backtest method has useful safeguards against higher-timeframe look-ahead (HTF candles are admitted only after their close), but full strategy validation is NOT ATTESTED. A dedicated end-to-end replay of the exact integrated pipeline, with broker-relevant costs and out-of-sample data, is still required. Keep `live_trading_approved=false`.



### Live scanner observation from the ATR documentation/test commit

The read-only scanner completed successfully on commit `d5c8acacd97837ceb04b49643f2bebdad6e65f6a`:
- M5/M15/H1/H4 feed parsing and analysis completed; no fresh candidate was produced.
- CHAOS_SHIELD and trap diagnostics returned CLEAR for that scan, but their thresholds remain NOT ATTESTED.
- H4 context reported BEARISH and remained informational only.
- Economic news returned CLEAR from one provider, but global risk remained UNAVAILABLE because verified broker session status is missing. `allow_new_entries=false`.
- The scanner reported H1 candle age 96.2 minutes and H4 age 276.2 minutes. Both were accepted under current configured limits (180 and 600 minutes); those limits are NOT ATTESTED and the run does not prove those delays are appropriate.
- Position-journal cache save emitted a non-fatal warning because the optional journal file did not exist when there were no positions. Scan artifact upload succeeded; this is a workflow hygiene item, not a Python test failure.



## 9. Latest full-year baseline replay — 2026-12-31

**Workflow:** GitHub Actions run [52932532317](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52932532317) — all steps completed successfully. **Artifact:** [friday2-xauusd-backtest-52932532317](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52932532317/artifacts/18316791113) (14-day retention).

### Input coverage observed

- Dukascopy BID-only XAUUSD export, UTC; requested interval 2026-01-01 inclusive to 2027-01-01 exclusive.
- M5: 87,566 candles; first 2026-01-01 00:00 UTC; last 2026-12-31 08:35 UTC.
- M15: 29,189 candles; H1: 8,662 candles.
- All 12 calendar months had at least one M5 candle. This is month-presence coverage only; it does **not** prove gap-free trading-session coverage, expected daily breaks, or broker equivalence.

### Baseline-only outcome

| Metric | Result |
|---|---:|
| Candidates / tested trades | 551 |
| Closed trades | 547 |
| Win rate | 40.77% |
| Gross expectancy (0 assumed cost) | +0.0447R |
| Gross total | +24.4756R |
| Max drawdown | 33.4292R |
| Expectancy at hypothetical 0.05-point round-trip cost | +0.0322R |
| Expectancy at hypothetical 0.10-point round-trip cost | +0.0196R |
| Expectancy at hypothetical 0.20-point round-trip cost | -0.0055R |
| Expectancy at hypothetical 0.30-point round-trip cost | -0.0307R |
| Expectancy at hypothetical 0.50-point round-trip cost | -0.0810R |

**Scope limitation:** This run invokes friday2_backtest.py, which replays only analyze_xauusd_setup() baseline. It does not replay Plan A/B/C, H4 coordination, CHAOS_SHIELD, trap detection, cross-plan arbitration, historical news/session gates, or broker execution. It is BID-only and uses a hypothetical cost grid; it is not a broker-fill simulation. The 48-M5-bar exit horizon, non-overlap rule and stop-first same-candle assumption remain model assumptions.

**Interpretation:** A small positive gross expectancy is erased by a hypothetical 0.20-point cost. This is fragile, not evidence of a robust edge. No cost scenario is an attested representation of the user's broker. Do not use these figures to authorize live trading or calibrate thresholds. The workflow success means the computation and artifact upload completed, not that the strategy passed validation.

**Decision remains:** live_trading_approved=false; session/news attestation remains BLOCKED; current strategy thresholds remain NOT ATTESTED.


## 10. Replay foundation implementation and CI — 2026-12-31

- Added friday2_replay.py with timezone-aware, close-time-based as-of slicing for M5/M15/H1/H4. A candle is returned only when its full interval has closed at or before the decision timestamp.
- Added audit_candle_coverage() to report observed gaps and irregular interval spacing without guessing whether a gap is a valid weekend/daily market closure or missing provider data. Session interpretation remains NOT_ASSESSED until an authoritative instrument calendar is attested.
- Added eight tests covering exact close boundaries, one-second-before boundary, H1 close eligibility, future-candle mutation isolation, naive timestamps, duplicate/out-of-order candles, aligned gaps and irregular gaps.
- GitHub Actions core-test run [52933230959](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52933230959) completed successfully: **209 tests passed**.
- This is a tested replay foundation only. The existing backtest has not yet been replaced by an integrated Plan A/B/C + H4 + CHAOS + trap + arbitration + global-risk replay. Historical news/session inputs and broker-side price/cost evidence remain unavailable. No production approval is implied.


## 11. Integrated exit-path simulation status — 2026-12-31

- The integrated replay runner now invokes the idealized OHLC exit simulator once for each unique gate-eligible selected signal. Future M5 candles are filtered to start no earlier than the decision-time M5 close; blocked decisions do not receive exit simulation.
- Exit outcomes are diagnostic gross R only. The simulator uses stop-first resolution when a bar touches both stop and targets, and does not model spread, ASK/BID conversion, commissions, swaps, slippage, gaps or broker fills.
- The default TP1 partial fraction of 0.50 is a research convenience only and is explicitly **NOT ATTESTED**. It must not be treated as an approved position-management setting.
- The integrated replay summary labels its exit outcomes as idealized OHLC diagnostics. It does not establish executable performance or trading edge.
- Tests on commit `06d51791aa77d0c70a4bd45030cef322d6971ffc`: **255 tests passed** in GitHub Actions run [52940013179](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52940013179).
- Final documentation commit `b1bdd620afe04724546ac87c779ce5bc7a8e7dd5`: push run [52940025391](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52940025391) and pull-request run [52940031300](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52940031300) both completed successfully.
- Remaining evidence gaps: no full, provenance-verified integrated replay archive has yet been supplied and run; historical session/news snapshots remain unavailable; broker BID/ASK and cost/fill assumptions remain unattested; strategy thresholds and partial fraction remain uncalibrated.

**Decision:** This code increment is CI-verified for the tested fixtures only. It is not a strategy validation, not broker-execution validation, and does not change `live_trading_approved=false`.


## 12. Exit replay M5 coverage gate — 2026-12-31

- Updated `friday2_exit_simulation.py` to require exact five-minute continuity from the signal candle close through the supplied future M5 bars.
- A missing first bar or any later gap returns `UNAVAILABLE` with gap endpoints and elapsed minutes. It is not classified as OPEN, STOP or TP2 across an unknown interval.
- If TP1 was reached before a gap, realized diagnostic R and remaining fraction are retained, but final outcome stays UNAVAILABLE.
- No weekend, holiday or daily-session closure is inferred. Without an attested provider/broker calendar, even a legitimate market closure is conservatively treated as an unresolved gap.
- Added tests for an immediate post-signal gap and a gap after TP1. CI must pass on the final commit before this change is marked verified.
- This is a replay-data integrity safeguard only. It does not attest the historical archive, establish execution prices/costs, calibrate the 0.50 partial fraction, or approve live trading.


## 13. Fixed-parameter quarterly holdout diagnostics — 2026-12-31

- Added `quarterly_walk_forward_backtest()` to run four chronological Q1–Q4 evaluation windows for a specified year.
- Decision generation is restricted to the quarter's [start, end) decision-time window. Full later M5 candles remain available only to the exit-path evaluator; M5 history before the quarter is retained for warm-up, and M15/H1 detectors remain close-time as-of. This includes boundary signals without allowing post-window candles into signal generation.
- Each fold reports candidate/tested/closed/open counts, win rate, expectancy, total R, drawdown, sample-size label and the predeclared hypothetical cost grid.
- No training, parameter fitting, ranking or threshold optimization is performed on these folds. Each quarter is a separate diagnostic run and resets its simulated non-overlap position lock; a trade is not carried as an active position from one quarter into the next. Therefore quarterly counts are not additive and need not reconcile exactly with the continuous annual baseline. This is a chronological diagnostic split, not a claim of independent broker-grade out-of-sample validation.
- Tests verify Q1–Q4 decision boundaries, warm-up availability, future M5 bars used only for exits, out-of-window signal rejection and invalid-year rejection.
- Added explicit `decision_start_time` / `decision_end_time` bounds to the baseline engine so future candles may be used for exits but never for candidate generation outside a fold.
- GitHub Actions core tests on commit `f51c1be8dfa66f5ae23a684ec739f986b0c19ca3`: **269 tests passed**; push core-test run succeeded. PR check is being verified.
- Corrected quarterly data run is pending; earlier fold metrics are preliminary until the corrected report is available.

**Limitations remain:** The data is Dukascopy BID-only; provider calendar/session interpretation is NOT_ASSESSED; historical news/session context and broker BID/ASK, costs and fills are unavailable or unattested. Small quarter samples are inconclusive. `live_trading_approved=false`.


## 14. Replay timeline as-of index optimization — 2026-12-31

- Optimized `replay_decision_timeline()` to validate each timeframe's chronology/OHLC once, retain the validated UTC timestamp index, and use binary-search cutoffs for each M5 decision.
- The per-decision cutoff remains unchanged: only a candle whose full interval has closed at or before the decision time is exposed to detectors. Public one-off `closed_candles_as_of()` validation remains strict.
- Added a test that counts validation calls and proves each supplied timeframe is validated once for the complete timeline.
- Core CI on commit `901349acc2ae9810a134f52d7bbca6b7a2abb475`: **270 tests passed**; push and PR core-test runs succeeded.
- This is a performance-only replay harness optimization; it does not change strategy thresholds or authorize live trading. The bounded integrated replay workflow using this optimized path is still running.

**Boundary:** Runtime completion and fail-closed behavior must be verified on the actual historical workflow artifact. `live_trading_approved=false`.


## 15. Live-fetch-sized replay history limits — 2026-12-31

- Verified in `friday2_duka_live.mjs`: the read-only scanner requests up to 180 M5, 180 M15, 120 H1 and 120 H4 provider rows.
- `friday2_replay_engine.py` now caps each already-as-of detector history to those same maximum recent-row limits. `friday2_replay.py` also supports explicit per-timeframe `max_history` limits so the integrated replay timeline does not repeatedly copy the entire year-to-date prefix for every M5 decision.
- The cap is an operational input-size parity rule derived from the checked-in live fetch configuration, not an attested trading lookback or calibrated strategy threshold. Historical replay archives contain closed candles; exact closed-row counts can be lower than provider fetch counts.
- Added tests for timeline caps, invalid cap maps and engine input limits. Core CI on commit `3cf641c77d26012ae3adb89042ca7385abbd3842`: **274 tests passed**; push and PR core-test runs succeeded.
- Actual integrated diagnostic workflow using these limits remains pending; no performance result or live approval is claimed.

**Boundary:** Session/news historical context remains UNAVAILABLE and fail-closed; BID-only data and broker costs/fills remain unattested. `live_trading_approved=false`.


## 16. Exit-path edge-case regression checks — 2026-12-31

- Added regression coverage for positive/valid signal levels and malformed future candles after an M5 coverage gap, preserving fail-closed exit outcomes.
- Core CI on commit `384af2aaa1324eb1532167a6eb68782d951e3773`: **276 tests passed**; push run [52947492185](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52947492185) and PR run [52947498814](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52947498814) both succeeded.
- This verifies code behavior on the regression fixtures only. It does not attest broker fills, session closures, or strategy performance.

**Decision remains:** live trading is not approved.


## 17. 2026 historical archive, quarterly diagnostics and integrated-engine sample — run 52947018833

**Workflow result:** SUCCESS. All steps passed: four-timeframe Dukascopy BID download, strict archive conversion, coverage/provenance validation, annual baseline, quarterly holdouts, bounded integrated-engine diagnostic, and artifact upload.

**Archive coverage:**
- Requested UTC range: `2026-01-01` through `2027-01-01` exclusive.
- M5: 87,586 candles; first `2026-01-01T00:00:00Z`, last `2026-12-31T10:15:00Z`.
- M15: 29,196; H1: 8,663; H4: 2,169.
- All 12 calendar months are represented, but 31 December is partial. Provider session/holiday interpretation remains `NOT_ASSESSED`.

**Annual baseline (BID-only, no broker fills):** 551 candidates/tested, 547 closed, 40.77% wins, gross expectancy `+0.0447R`, max drawdown `33.4292R`. At hypothetical 0.20 XAUUSD price-point round-trip cost, expectancy is `-0.0055R`; at 0.50 points, `-0.0810R`. These costs are sensitivity assumptions, not verified broker costs.

**Independent quarterly diagnostics** (each fold resets its simulated position lock; do not add fold counts as if they were one continuous portfolio):

| Fold | Tested | Closed | Win rate | Gross expectancy | At assumed 0.20-point cost |
|---|---:|---:|---:|---:|---:|
| Q1 | 101 | 100 | 41.00% | +0.0812R | +0.0423R |
| Q2 | 141 | 141 | 45.39% | +0.1896R | +0.1415R |
| Q3 | 151 | 148 | 40.54% | +0.0065R | -0.0436R |
| Q4 | 158 | 158 | 37.34% | -0.0544R | -0.1140R |

Q4 is partial through 31 December 10:15 UTC. Results show substantial quarter-to-quarter variation; Q3 becomes negative at assumed costs and Q4 is negative gross. This does not establish a robust edge.

**Integrated engine diagnostic:** Four one-day samples (287, 288, 288, 288 M5 decisions). All four reported zero eligible entries; global risk was `UNAVAILABLE` for every decision because archived session/news evidence was absent. This is the expected fail-closed result. H4 remained informational; Q1 H4 bias was UNKNOWN. Exit signals: zero. Broker execution simulation: `NOT_AVAILABLE`.

**Artifact:** `friday2-xauusd-backtest-52947018833` (3,879,953 bytes; 14-day retention) contains `historical_xauusd.json`, `replay_xauusd.json`, `backtest-report.json`, `quarterly-stress-report.json`, and `integrated-replay-diagnostic.json`.

**Decision:** Historical data pipeline and bounded engine wiring are verified. Strategy performance, historical context, provider session calendar, broker spread/cost/fills and threshold attestation remain unresolved. `live_trading_approved=false`.

## 18. Development CI action runtime attestation — 2026-12-31

The following upstream action manifests were inspected at their exact tags. Each declares `runs.using: node24`:

| Action | Exact tag | Verified runtime |
|---|---|---|
| actions/checkout | v7.0.1 | node24 |
| actions/setup-python | v7.1.0 | node24 |
| actions/setup-node | v7.1.0 | node24 |
| actions/cache restore/save | v5.0.1 | node24 |
| actions/upload-artifact | v7.0.2 | node24 |

Upstream evidence:
- https://github.com/actions/checkout/blob/v7.0.1/action.yml
- https://github.com/actions/setup-python/blob/v7.1.0/action.yml
- https://github.com/actions/setup-node/blob/v7.1.0/action.yml
- https://github.com/actions/cache/blob/v5.0.1/action.yml
- https://github.com/actions/upload-artifact/blob/v7.0.2/action.yml

Only F.R.I.D.A.Y. 2.0 development workflows were updated. The legacy `.github/workflows/sniper.yml` and production `main` branch were deliberately left untouched. Therefore this attestation does not claim that the legacy live workflow has been upgraded.

Verification:
- Development core CI push and PR checks succeeded with 312 tests.
- Official news archive workflow succeeded after action upgrades.
- Read-only preview scanner succeeded after action upgrades.
- The preview workflow's first upgraded run exposed a missing empty position-journal cache file; an initialization step was added. The subsequent scanner run succeeded with no cache-save warning and no Node.js 20 deprecation warning.
- Historical backtest workflow run `52959500165` was still in progress at the time of this note; its completion is not claimed here.

**Boundary:** This verifies development CI compatibility on the current GitHub-hosted runner. It does not change any strategy parameter, authorize production use, or approve live trading.


## 7. Historical backtest and execution-cost realism review (2026-12-31)

**Code reviewed:** `friday2_backtest.py` and `tests/test_friday2_backtest.py` on `friday-2.0-dev`.

**Verified implementation facts:**
- `walk_forward_backtest()` accepts one scalar `cost_points` input measured in XAUUSD price points. Its default is **0.0**, so a caller that omits the argument runs with zero assumed transaction cost.
- The cost model subtracts `cost_points / risk_points` from realized R for closed simulated outcomes. It does not separately model entry/exit BID and ASK, variable spread, commission, slippage, financing/swap, partial-fill behavior, rejected orders, or broker-specific execution rules.
- The report's sensitivity grid (0.00, 0.05, 0.10, 0.20, 0.30 and 0.50 price points) is a hypothetical scenario grid, not measured broker cost data.
- The evaluator uses a documented stop-first assumption when stop and target are both touched within the same M5 candle. OHLC bars cannot establish the true intrabar sequence, so this is a conservative simulation convention, not a reconstruction of actual fills.
- The code explicitly sets `live_trading_approved=False`. Its positive/negative expectancy labels describe computed results after the configured assumed cost; they are not approval or proof of a profitable strategy.
- Existing unit tests verify cost arithmetic, invalid-input rejection, zero-cost behavior, chronological folds, and look-ahead boundaries. They do not establish broker execution equivalence or strategy edge.

**Attestation decision:** The current backtest is a leakage-aware research simulator with a simplified assumed-cost deduction. It is **NOT an execution-realistic broker backtest**. Until the exact broker/account contract and official specifications are identified and independently attested, actual spread/commission/slippage/swap and order-fill behavior remain **UNAVAILABLE / NOT ATTESTED**. Do not infer these values, do not set a non-zero “broker cost” from the sensitivity grid, and do not approve live trading from a positive expectancy label.

**Required evidence before execution-realistic validation:**
1. Official broker XAUUSD contract specification for the exact account/server: symbol, contract size, tick size/value, volume step/minimum, trading sessions and stop/freeze restrictions.
2. Broker-specific historical or recorded BID/ASK spread observations across liquid, illiquid and high-volatility periods.
3. Official commission and financing/swap schedule applicable to the exact account type.
4. Measured or conservatively justified slippage/fill assumptions, with order rejection and partial-fill behavior documented.
5. Re-run walk-forward and out-of-sample tests with the attested cost model; retain data provenance, sample-size and sensitivity reporting.

No broker-specific cost or execution setting is enabled by this review.


## 19. Historical archive ingestion and coverage-gate review — 2026-12-31

**Code reviewed:** `friday2_duka_import.py`, `friday2_replay_data.py`, `friday2_duka_live.py`, and `.github/workflows/friday2-history-backtest.yml` on `friday-2.0-dev`.

**Verified safeguards:**
- The archive importer rejects malformed rows, invalid/non-finite/non-positive OHLC values, inconsistent OHLC ranges, timezone-naive string timestamps, duplicate timestamps, and empty timeframe downloads. It normalizes timestamps to UTC and sorts converted rows chronologically.
- The replay loader requires schema version 1, explicit XAUUSD instrument identity, exactly M5/M15/H1/H4, per-timeframe source ID, declared price side and interval, non-empty candle arrays, valid UTC-aware timestamps, valid OHLC, and strict chronological uniqueness. It does not repair, sort, fill gaps or infer sessions.
- The live read-only adapter rejects malformed/empty timeframe payloads, invalid/future timestamps, duplicate timestamps and invalid OHLC. It does not itself establish provider uptime or broker equivalence.
- The history workflow downloads Dukascopy-node 1.52.0 BID candles for four intervals and stores explicit source/side metadata in the replay archive. Its coverage gate checks the requested range against the first/last M5 date and verifies that every requested calendar month has at least one M5 row. The replay loader separately validates all four series structurally and reports observed spacing/gaps.

**Coverage limitation identified:**
- The workflow's explicit range/month-presence gate is M5-only. It does not require each of M15/H1/H4 independently to span the full requested interval, nor does it define expected active-session bar counts or classify gaps against an authoritative Dukascopy XAUUSD trading calendar.
- Month presence is not continuous coverage. A dataset can pass this check while still containing missing intraday or multi-day intervals. The coverage auditor reports observed gaps/irregular spacing, but without an independently attested provider session calendar it cannot determine whether a gap is a legitimate closure or missing data.
- The `source_id` is caller-supplied archive metadata; it records the claimed downloader/version/symbol/side but is not a cryptographic provider attestation or independent proof that the downloaded payload was not altered.
- The reviewed workflow records BID-only history. ASK-side spread, quote pairing, broker-specific price equivalence and execution remain unavailable.

**Attestation decision:** Parser-level integrity safeguards are verified by code review and the existing CI tests, but historical archive coverage is **PARTIAL / NOT SESSION-ATTESTED**. Do not describe monthly presence as gap-free history, do not infer market closures, and do not treat source metadata as proof of immutable provider provenance. Before using the archive for stronger validation, independently establish the provider's instrument/session calendar, preserve original download artifacts and checksums, and validate interval coverage against that calendar for all four timeframes.

No parser, trading gate, session threshold, provider setting or broker-specific execution setting was changed by this review. `live_trading_approved=false` remains unchanged.


## 20. Full-year 2026 historical baseline and integrated replay execution (2026-12-31)

**Workflow:** [F.R.I.D.A.Y. 2.0 Historical Gold Backtest, run 52966019882](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52966019882)  
**Commit:** `086e1633d33b4d5d00a6423ae35e1b563903c342`  
**Artifact:** `friday2-xauusd-backtest-52966019882` (3,881,357 bytes; SHA-256 `691cc6b9928f11beaa30b07068d31961843c175f89b967e61485b1e425db3f86`; retention through 2027-01-14).

### Workflow verification

All workflow steps completed successfully: requested-date validation; free Dukascopy XAUUSD BID downloads; conversion to strict replay archive; four-timeframe coverage/provenance validation; walk-forward baseline; bounded integrated engine diagnostics; and artifact upload. The workflow's structural coverage check confirms M5, M15, H1 and H4 each span the requested 2026 window and contain at least one candle in each requested calendar month. This does **not** establish gap-free/session-complete history or broker equivalence.

### Baseline result (assumed round-trip cost = 0.0 XAUUSD price points)

- Status: `READY`; 551 candidates tested; 547 closed trades; 4 unresolved.
- Win rate: 40.77%; expectancy: +0.0447R; total: +24.4756R; maximum drawdown: 33.4292R.
- Hypothetical cost sensitivity reduces expectancy to +0.0322R at 0.05 points, +0.0196R at 0.10, -0.0055R at 0.20, -0.0307R at 0.30 and -0.0810R at 0.50 (values from the workflow report).

### Chronological quarterly holdouts

| Fold | Closed trades | Win rate | Expectancy | Total R | Max drawdown R | Result |
|---|---:|---:|---:|---:|---:|---|
| Q1 | 100 | 41.00% | +0.0812R | +8.1190R | 8.3410R | Positive at zero assumed cost; +0.5-point sensitivity is negative |
| Q2 | 141 | 45.39% | +0.1896R | +26.7368R | 8.7423R | Positive across tested 0.0–0.5 assumed costs |
| Q3 | 148 | 40.54% | +0.0065R | +0.9623R | 13.6377R | Turns negative at 0.05 assumed cost |
| Q4 | 158 | 37.34% | -0.0544R | -8.5940R | 24.3608R | Negative even at zero assumed cost |

Method reported by workflow: four chronological quarter holdouts, fixed parameters, no in-sample tuning, and each fold excludes future candles. The fold-to-fold deterioration and cost sensitivity show that the aggregate positive zero-cost result is not robust evidence of a durable edge. These costs are hypothetical price-point deductions, not measured broker spread, commission, slippage, financing or fill behavior.

### Integrated engine diagnostic

The one-day bounded integrated diagnostic completed with 287 decisions. All 287 were blocked or had no candidate; eligible decisions were zero. Global-risk status was `UNAVAILABLE` for all 287 decisions because historical session/news coverage context was not attested. The diagnostic completed successfully and preserved fail-closed behavior; it did not validate signal profitability or permit execution.

**Attestation decision:** Workflow and artifact execution are VERIFIED for this run. Historical market-data coverage remains structural/partial, execution costs remain hypothetical, strategy edge remains NOT ESTABLISHED, and live trading remains `NOT APPROVED`. Do not use this report to enable live orders or promote current strategy thresholds to approved settings.


## 21. Plan C session-window and integration attestation review — 2026-12-31

**Code reviewed:** `friday2_plans.py` (`detect_plan_c` and `analyze_plan_c_setup`), `friday2_replay_engine.py`, and `tests/test_friday2_plans.py` on `friday-2.0-dev`.

**Verified implementation facts:**
- The low-level Plan C detector defaults to a local range of 08:00–12:00 in the `Asia/Muscat` timezone. It builds the range from candles whose local start times are in the half-open interval [08:00, 12:00), and only evaluates a rejection after the range end.
- The integrated `analyze_plan_c_setup` wrapper calls the detector with `expected_interval_minutes=5` but does not override the time-window or timezone defaults. The integrated replay engine calls this wrapper, so the defaults are active in the development diagnostic path.
- The detector checks for at least four range candles. In the integrated wrapper, the expected five-minute interval additionally requires the full 48 five-minute candles and exact five-minute spacing inside the four-hour range.
- The detector's edge tolerance (0.30), minimum range width (1.0), and maximum range width (20.0) are code defaults. The wrapper applies a maximum stop configuration default of 11.0 points. Unit tests establish deterministic code behavior for fixtures; they do not establish that these session times or numeric thresholds are market-validated.
- The reviewed Plan C tests include fixtures based on the same configured Muscat session. Such tests verify implementation consistency, not independent evidence that the session window is the correct or profitable XAUUSD session.

**Attestation decision:** The Plan C session window, timezone applicability, range-width limits, edge tolerance and stop threshold are **IMPLEMENTATION-VERIFIED / MARKET-UNATTESTED**. No authoritative source or independently validated XAUUSD session study was identified in the reviewed project evidence to establish these as approved trading parameters. They must not be promoted as verified market rules or used as a basis for live enablement. Keep this distinction explicit; do not silently substitute another timezone or session.

**Required evidence before market approval:** establish the intended session definition from authoritative market/broker session documentation where applicable; define the relevant instrument and exact candle interval semantics; test timezone/DST and holiday/closure handling; then validate the range and rejection thresholds on independently sourced, session-attested historical BID/ASK data with chronological out-of-sample folds and realistic execution costs. Preserve evidence and reviewer sign-off.

No Plan C parameter, session setting, gate, workflow or production file was changed by this review. `main` and production `sniper.py` remain outside this change; live trading remains **NOT APPROVED**.


## 22. Full-year trigger, calendar and UTC-hour diagnostic — 2026-12-31

**Source artifact:** Historical workflow run `52966019882`, artifact `friday2-xauusd-backtest-52966019882`, file `backtest-report.json`. The artifact was downloaded and its JSON report parsed directly. This is the same fixed-parameter 2026 BID-only research run documented in section 20; these are descriptive subgroups of the same sample, not independent validation.

### Trigger-kind breakdown (zero assumed transaction cost)

| Trigger kind | Closed trades | Win rate | Expectancy (R) | Total R | Max DD (R) |
|---|---:|---:|---:|---:|---:|
| BEAR_BREAK_RETEST | 178 | 43.82% | +0.1410 | +25.0916 | 17.6482 |
| BULL_BREAK_RETEST | 180 | 42.78% | +0.0959 | +17.2675 | 13.0299 |
| BUY_SIDE_SWEEP | 103 | 39.81% | +0.0048 | +0.4991 | 16.0093 |
| SELL_SIDE_SWEEP | 86 | 31.40% | -0.2138 | -18.3826 | 20.8358 |

**Observed concern:** SELL_SIDE_SWEEP is the weakest trigger subgroup in this report and has negative zero-cost expectancy; BUY_SIDE_SWEEP is approximately flat. The two break/retest groups are positive in this zero-cost sample. These labels are trigger kinds, not verified one-to-one proof of Plan A/B/C identity. Do not infer that Plan C has been separately tested or that disabling a trigger is validated.

### Calendar and time-of-day observations

- Monthly results are mixed: January -0.1132R (34 trades), July -0.2126R (50), September -0.1266R (48), October -0.1666R (58), and November -0.1268R (47) were negative; March +0.3297R (34), May +0.3053R (50), and August +0.2984R (50) were positive. This indicates material regime variation in the same sample.
- UTC-hour groups with at least 30 trades include hour 1: -0.2409R (27 trades; below the 30-trade comparison threshold), hour 4: -0.1019R (32), hour 17: -0.0019R (33), and hour 23: -0.1303R (31). Other hour groups are below the configured 30-trade comparison threshold and should not be used to select session filters.
- Weekday observations: Friday -0.0548R (95 trades), Wednesday -0.0231R (119), while Tuesday +0.1796R (123) and Monday +0.1249R (110). These are descriptive only and are not proof of a stable weekday effect.

### Interpretation and guardrails

- The report uses a zero assumed transaction-cost baseline. Actual broker BID/ASK spread, commission, slippage, financing and fill behavior remain unattested; section 7 governs this limitation.
- The subgroup breakdowns reuse the same historical sample and involve multiple comparisons. They are vulnerable to selection bias and regime dependence; no subgroup finding is a validated trade filter.
- No trigger, weekday, month, UTC-hour, session or plan was disabled, enabled, retuned or promoted based on these observations.
- A Plan A/B/C attribution requires tracing each generated candidate to the plan identifier in the backtest record and independently verifying that the historical backtest actually executes that plan's complete production-equivalent logic. The current trigger-kind summary alone is insufficient to claim Plan C performance.
- Next validation must use a separately preserved chronological holdout, attested session/calendar and BID/ASK execution inputs, and pre-registered subgroup hypotheses before any parameter or plan change.

**Attestation decision:** The artifact subgroup statistics are **RETRIEVED / COMPUTATIONALLY OBSERVED**. Their market edge and generalizability are **NOT ESTABLISHED**. No live-trading approval follows. Production `main` and `sniper.py` remain untouched.


### Additional code-path clarification (verified after artifact review)

The 2026 historical backtest calls `friday2_core.analyze_xauusd_setup()` directly. That function selects M15/H1 EMA20 bias and an M5 liquidity sweep or breakout/retest trigger; it does **not** call the separate `analyze_plan_a_setup`, `analyze_plan_b_setup`, or `analyze_plan_c_setup` wrappers in `friday2_plans.py`. Consequently:
- The four trigger-kind rows above describe the generic core setup's sweep and break/retest triggers.
- They cannot be attributed as measured Plan A or Plan B wrapper performance without a verified one-to-one code-path mapping.
- Plan C is **NOT INCLUDED / NOT BACKTESTED** by this 2026 historical backtest path. Its session-range rejection logic and Plan C-specific MTF/risk wrapper were not exercised by these 547 closed-trade results.
- Therefore no conclusion about Plan C profitability, Plan C loss rate, or Plan C relative performance can be drawn from this artifact.

A separate plan-specific historical replay harness, with explicit per-plan candidate provenance and tests proving each plan wrapper is invoked, is required before reporting A/B/C comparative performance. No plan activation or parameter was changed.

## 23. Plan-specific replay harness implementation contract — 2026-12-31

The separate Plan A/B/C detector and integration wrappers exist in `friday2_plans.py`, and unit fixtures in `tests/test_friday2_plans.py` exercise each detector and at least one integrated candidate path per plan. These tests establish deterministic fixture behavior only; they do not establish historical performance.

### Required replay behavior before comparative results can be reported

1. **Causal timestamp alignment:** At each M5 decision timestamp, supply only closed M5/M15/H1 candles whose close time is no later than the decision time. Do not pass future or still-forming higher-timeframe candles. Preserve original UTC timestamps and reject non-monotonic, duplicate, missing, or malformed rows.
2. **Independent plan invocation:** Invoke `analyze_plan_a_setup`, `analyze_plan_b_setup`, and `analyze_plan_c_setup` independently on the same eligible information set. Record a plan-specific result even when it returns WAIT, INACTIVE, NO_TRADE, DUPLICATE, or a blocked gate; do not count only successful candidates.
3. **Candidate provenance:** Every emitted candidate must retain the explicit plan identifier, decision timestamp, signal timestamp/ID, direction, entry, stop/invalidation, targets, risk-gate result, and exact input-data provenance. A generic core trigger label must never be substituted for the plan identifier.
4. **No cross-plan double counting:** Keep each plan's candidate and trade ledger separate. If a later production arbitration layer is included, report its selected plan and rejected alternatives separately; do not silently merge plan returns.
5. **Deterministic exit simulation:** Use the existing trade-path evaluator only after checking that its assumptions match each plan's actual entry/stop/target structure. Preserve unresolved trades and same-candle ambiguity explicitly. Do not fabricate missing ASK prices or transaction costs.
6. **Chronological evaluation:** Freeze parameters before the holdout. Report time-ordered folds and subgroup sample sizes. Do not optimize thresholds on the same observations used for final evaluation.
7. **Coverage and failure reporting:** Report per-plan eligible decision count, WAIT/blocked reason counts, candidates, closed/unresolved trades, win rate, expectancy, total R, drawdown, and cost-sensitivity assumptions. A plan with no candidates is NOT EVALUATED, not a zero-loss or successful plan.
8. **Tests:** Add tests proving all three wrapper functions are invoked with causal slices, that a deliberately future-dated higher-timeframe candle is excluded/rejected, that plan IDs remain distinct, that unresolved trades remain in the report, and that no-candidate plans are marked NOT_EVALUATED. Run the full unit suite and verify both push and PR CI before claiming this harness increment complete.

### Current disposition

This section is an implementation contract, not a claim that the replay harness has been implemented. The existing `friday2_backtest.py` remains a baseline generic-core backtest and must not be relabelled as Plan A/B/C performance. The current plan fixture tests are not historical validation. Plan-specific empirical performance remains **NOT EVALUATED** until the above harness, tests, and a reproducible chronological data run exist.

No strategy thresholds, session defaults, plan enablement, production code, or live-trading gates were changed by this contract review. `main` and production `sniper.py` remain untouched; live trading remains **NOT APPROVED**.


## 24. Plan-separated causal candidate replay implementation review — 2026-12-31

**Code reviewed:** `friday2_plan_replay.py`, `friday2_plans.py`, and `tests/test_friday2_plan_replay.py` on `friday-2.0-dev`.

**Implemented and unit-tested:**
- A separate candidate-only replay module invokes the real Plan A, Plan B and Plan C integration wrappers independently at each M5 candle close.
- For each decision, the replay constructs M5/M15/H1 slices and includes only candles whose full timeframe interval has closed by that decision timestamp. Timestamps are normalized to UTC for comparison.
- Input candle ordering and uniqueness are checked by the causal slice helper; timezone-naive decision times and unsupported intervals are rejected.
- Each plan has a separate decision ledger and summary. WAIT/blocked/other statuses are retained; no-candidate runs are labelled `NOT_EVALUATED`, while evaluated runs with no candidates are labelled `EVALUATED_NO_CANDIDATES`.
- Tests exercise the real analyzer wrappers, verify causal slices across all three timeframes, verify forming/future candles are excluded, reject naive and duplicate/out-of-order timestamps, and preserve the no-candidate distinction.
- The replay output explicitly sets `performance_evaluated=false` and `live_trading_approved=false`.

**Verified CI:** Commit `a4fa0ddebf96f8f2757543161d967ec1de71cf57` had 323 Python unit tests pass; push run [52979361047](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52979361047) and PR run [52979369645](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52979369645) both reported success.

**Remaining limitations — NOT COMPLETE:**
- The current harness is candidate diagnostics only; it does not run the exit simulator, calculate per-plan realized trade statistics, or produce chronological plan-specific P&L folds.
- The ledger retains the plan, decision timestamp, result and signal fields returned by the wrapper, but does not yet bind each decision to an independently verified archive/source provenance record.
- The existing real-analyzer test confirms wrapper invocation and no signature mismatch, but its synthetic fixture does not prove that historical candidates occur or that any plan has a trading edge.
- Session/news gates and broker execution assumptions remain subject to their separate attestations. No unavailable session, news, ASK, spread, commission, slippage or fill input is inferred.
- The recurring `npx` CalledProcessError observed after Python tests in the CI logs remains **UNRESOLVED**; the checked workflow has no explicit `npx` step, and its originating process has not been identified.

**Attestation decision:** The causal, plan-separated candidate replay implementation is **IMPLEMENTED / UNIT-TESTED / CI-VERIFIED** for the scope above. Plan-specific historical performance and execution realism remain **NOT EVALUATED / NOT ATTESTED**. Section 23's broader requirements for exit simulation, trade statistics, provenance, and chronological holdouts remain open. No trading parameters or live gates were changed. `main` and production `sniper.py` remain untouched; live trading remains **NOT APPROVED**.


## 25. Plan-separated OHLC exit replay — implementation added, verification pending — 2026-12-31

**Code changes on `friday-2.0-dev`:**
- Added `run_plan_performance_replay()` to `friday2_plan_replay.py`. It takes each independently generated Plan A/B/C candidate, checks that the candidate signal candle matches its causal M5 decision close, and passes only subsequent M5 candles to the existing conservative `simulate_exit_path()`.
- Each plan has an independent trade ledger and summary. Signal IDs are deduplicated within each plan. Per-trade output carries the supplied M5/M15/H1 provenance block when present.
- Summary fields include candidate count, closed paths, open horizons, unavailable paths, win/loss counts, win rate, expectancy in R, total realized R, and sequential closed-trade drawdown.
- Invalid/missing signal timestamps, mismatched decision timestamps, malformed signals and M5 archive gaps are not counted as closed trades; they are marked unavailable.
- The simulator's existing 50% TP1 partial fraction is exposed as an explicit research assumption. It is not broker-attested. Costs, spread, commission, slippage, financing, fills and portfolio capital constraints are not modelled. Overlapping candidates are evaluated independently and must not be interpreted as a portfolio equity curve.
- Added tests for independent Plan A/B/C TP1/TP2 outcomes, missing-M5-bar fail-closed behavior, and no-candidate status.

**Verification state:** The code and tests have been committed to `friday-2.0-dev`, but no GitHub Actions run was returned for the latest commits when checked on 2026-12-31. Therefore this increment is **IMPLEMENTED / TESTS ADDED / CI VERIFICATION PENDING**, not complete. Do not use any performance figures until the test suite passes and a real historical archive replay has been executed.

**Research interpretation:** Even after CI passes, results from this module are idealized OHLC R outcomes only. They do not establish strategy edge, broker-equivalent execution, session completeness, or live readiness. A gap in M5 history remains `UNAVAILABLE` because the instrument session calendar is not attested. Live trading remains **NOT APPROVED**.


## 26. Plan-separated OHLC exit replay CI verification update — 2026-12-31

The plan-performance replay implementation and its tests were present at code commit `303bb199f290e22adc95951c629bd630d2ad0c42`.

- Push workflow run [52982954822](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52982954822): completed **SUCCESS**.
- PR workflow run [52982960325](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52982960325): completed **SUCCESS**.
- Both runs executed **326 Python unit tests; all passed**.
- The added plan-performance tests cover independent A/B/C TP1+TP2 paths, M5 gap classification as `UNAVAILABLE`, and no-candidate status.
- The recurring post-test `npx` error is still present in both logs: `CalledProcessError: Command '['npx']' returned non-zero exit status 1.` The Python test command reports `OK`; the extra process source is still not identified and is not declared fixed.

**Updated decision:** Plan-separated candidate-to-OHLC-exit replay is **IMPLEMENTED / UNIT-TESTED / PUSH-CI-VERIFIED / PR-CI-VERIFIED** for the tested scope. This does not mean the real 2026 archive has been replayed plan-by-plan; no historical Plan A/B/C performance result is asserted here. The 50% TP1 partial is a research-model assumption, not broker-attested. Costs, session completeness, news gates, broker execution, portfolio overlap and live approval remain outside the verified scope. Live trading remains **NOT APPROVED**.


## 27. Bounded Plan A/B/C historical replay CLI and workflow integration — 2026-12-31

**Implementation on `friday-2.0-dev`:**
- Added `friday2_plan_performance_cli.py` to load the strict schema-v1 XAUUSD archive using `load_replay_dataset()`; it requires validated M5/M15/H1 source IDs and an attested BID/ASK/MID price-side label before plan replay.
- The CLI runs four explicitly bounded samples at the start of Q1/Q2/Q3/Q4 (default one day each). It restricts candidate decision timestamps to each sample and uses the existing independent Plan A/B/C candidate-to-M5-OHLC-exit simulator.
- Each fold exports per-plan summaries, candidate diagnostics and the complete per-plan trade ledgers, including signal, exit path and M5/M15/H1 provenance. OPEN and UNAVAILABLE paths remain separate from closed trades.
- The report explicitly states that these are bounded samples, not full-year holdouts; no portfolio netting, broker fills, costs, session calendar or live approval are modelled. The 50% TP1 partial fraction remains a research assumption.
- Added CLI tests for four fold windows, output/fail-closed flags, invalid sample windows and missing/unknown timeframe provenance.
- Optimized causal replay slicing: each M5/M15/H1 archive is now timestamp-validated once, and binary search locates the closed-candle prefix for each M5 decision instead of reparsing the entire archive for every decision. Existing candle-close and ordering safeguards are retained.
- Wired the CLI into `.github/workflows/friday2-history-backtest.yml` and its uploaded artifact; added the CLI to core compile checks.

**CI verification:**
- The first test pass found a fixture mismatch after the trade-ledger output was added: the mocked replay response omitted the new `trades` key. This was a test fixture defect, not a runtime result; it was corrected in commit `cb2179e39b13a4064b5b3000a1e71cfe6ba559aa`.
- Latest push core run [52983772208](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983772208) and PR core run [52983779924](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983779924) both ran **329 Python unit tests; all passed**. Both run job steps reported success.
- The recurring post-test `npx` error remains in the log output despite the Python suite reporting `OK`: `CalledProcessError: Command '['npx']' returned non-zero exit status 1.` Its originating process remains unidentified and **UNRESOLVED**.
- Historical workflow run [52983613404](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983613404) was observed in progress at the Dukascopy download step when this section was written. Additional push-triggered runs [52983644416](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983644416) and [52983698048](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983698048) were also queued/in progress. No completed archive artifact or Plan A/B/C historical results had yet been verified. One earlier run [52983545958](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983545958) failed because the workflow step was initially written with literal escaped newline characters; the workflow formatting was corrected before the later runs.

**Attestation decision:** The bounded plan replay CLI, provenance checks, artifact wiring and optimized causal slicing are **IMPLEMENTED**; the current core test suite is **329/329 PASS on push and PR**. The real archive replay and its artifact remain **PENDING** until a history workflow run completes successfully. No plan-specific profitability, full-year holdout performance or live readiness is asserted. `main`, production `sniper.py` and the unmerged PR state remain unchanged; live trading remains **NOT APPROVED**.

## 28. Plan replay exclusive-window boundary correction — 2026-12-31

- Review identified an end-boundary inconsistency: the plan candidate replay CLI defines each quarterly sample's end as exclusive, but the candidate replay previously admitted a decision whose timestamp was exactly equal to that end.
- Corrected the filter to exclude decision timestamps greater than or equal to the exclusive end.
- Added a regression test that places M5 decisions on both sides of the exclusive boundary and verifies only the in-window decision is evaluated.
- Code commit: `573ba03786e49dae6e951988dceb6a69360db0a2`.
- Regression-test commit: `6c764383c51b7d779f3892df739f5f8b265de769`.
- Core CI for the regression-test commit: push run `52985536092` and PR run `52985527546`; both completed SUCCESS. The PR run reports 330 Python unit tests, all passing.
- The recurring `CalledProcessError: Command '['npx']' returned non-zero exit status 1.` diagnostic still appears in the core job log after the Python test suite reports OK. Its emitting process/source is not identified by the checked-in core workflow or repository file tree. It remains UNRESOLVED; successful GitHub job status does not establish that this separate diagnostic is fixed.
- Historical Plan A/B/C sample runs `52983613404`, `52983644416`, and `52983698048` remain in progress at the bounded plan replay step at the time of this review. Their logs still return BlobNotFound and artifacts are not yet available. No plan-specific historical performance conclusion is recorded here.
- This correction does not attest trading-session completeness, news coverage, BID/ASK equivalence, broker costs/fills, portfolio-level performance, or live trading approval.


## 29. Completed 2026 archive plan-sample replay verification — 2026-12-31

The three previously pending historical workflow runs have now completed successfully, and each uploaded the six-file historical artifact:

- [Run 52983613404](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983613404), source commit `077b59800cbf872780fa0291f16f39522f6a4f23`, artifact `friday2-xauusd-backtest-52983613404`, SHA-256 `8230278b3861056a5da148854394cc34ee6100ec44792c313975e45c641b01b1`.
- [Run 52983644416](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983644416), source commit `3e877fe2264600e06f0763d972a77212618cdc59`, artifact `friday2-xauusd-backtest-52983644416`, SHA-256 `1c953855a49bb36720d5eb7c485ff23d16c32f69e9568fc259e3fe44b3a12dc5`.
- [Run 52983698048](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52983698048), source commit `8ff6597f07bfac1364cc54d4b3628df993eb8972`, artifact `friday2-xauusd-backtest-52983698048`, SHA-256 `18145fd9e07fb096ac862ddaa58c43f393446d8bf1b8dc81613e1d2a2b4d9f0a`.

All three historical jobs completed successfully, including Dukascopy download, strict archive conversion, coverage/provenance validation, baseline walk-forward backtest, integrated diagnostic, Plan A/B/C sample replay, and artifact upload. The plan-separated artifacts were downloaded and inspected; their four-fold summary values match.

**Bounded one-day Plan A/B/C sample results (gross BID OHLC model; not full-year performance):**

| Fold | Plan | Candidates | Closed | Win rate | Expectancy | Total R |
|---|---:|---:|---:|---:|---:|---:|
| Q1 (Jan 1) | A/B/C | 0 / 0 / 0 | 0 / 0 / 0 | N/A | N/A | N/A |
| Q2 (Apr 1) | A | 2 | 2 | 100.00% | +1.7485R | +3.4971R |
| Q2 (Apr 1) | B | 30 | 29 | 44.83% | +0.1204R | +3.4930R |
| Q2 (Apr 1) | C | 0 | 0 | N/A | N/A | N/A |
| Q3 (Jul 1) | A | 2 | 2 | 0.00% | -1.0000R | -2.0000R |
| Q3 (Jul 1) | B | 18 | 18 | 27.78% | -0.3220R | -5.7955R |
| Q3 (Jul 1) | C | 0 | 0 | N/A | N/A | N/A |
| Q4 (Oct 1) | A | 4 | 4 | 75.00% | +0.6870R | +2.7480R |
| Q4 (Oct 1) | B | 19 | 19 | 57.89% | +0.4998R | +9.4960R |
| Q4 (Oct 1) | C | 0 | 0 | N/A | N/A | N/A |

Q1 had no candidates for any plan. Plan C had no candidates in all four one-day samples. These samples are too small and date-selection-biased to establish plan profitability or compare plans reliably. They must not be combined as a portfolio curve. The 50% TP1 partial fraction remains a research assumption.

Archive coverage metadata reports gap counts M5=52, M15=52, H1=4, H4=3. The gaps are interval-aligned in the provider archive, but their session interpretation is **NOT ASSESSED** because the authoritative Dukascopy XAUUSD instrument/session calendar has not been attested. Data is BID-only; no ASK quote pairing, measured spread, commissions, slippage, financing or broker fill behavior is represented. No costs or portfolio overlap are modelled. Live trading remains **NOT APPROVED**.

**Follow-up workflow improvement:** The one-day samples were insufficient to produce Plan C candidates and left Q1 uninformative. Workflow commit `b2409a5425493052e62f1d10ef6d937b428fc87b` adds a validated `plan_sample_days` manual-dispatch input (1–7 days), defaults the bounded Plan A/B/C sample to seven days, and passes the value to the existing CLI. A new history workflow run is in progress; its seven-day results are **PENDING** and must be inspected before any wider-sample conclusion is recorded.

**CI and recurring error:** Core push run [52986942503](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52986942503) completed SUCCESS with 330 Python unit tests passing. Its log still contains the unexplained post-test JSON diagnostic `CalledProcessError: Command '['npx']' returned non-zero exit status 1.`; the core workflow itself has no npx command and the source process remains **UNRESOLVED**. Do not claim this diagnostic is fixed.

**Decision:** The plan-separated CLI has now completed real archive-based bounded samples and produced auditable artifacts. This is not full-year Plan A/B/C evaluation, not proof of a durable edge, and not live approval. The seven-day follow-up remains pending. Keep `main`, production `sniper.py`, and PR #1 unchanged/unmerged pending review.


## 30. Exclusive end-boundary enforcement for plan exit paths — 2026-12-31

A second boundary review found that `run_plan_performance_replay()` filtered future M5 exit candles with `candle_close <= end`, while candidate decision windows use an exclusive end. This allowed an M5 candle whose close was exactly equal to the sample end to contribute to an exit result. The filter is now strict (`candle_close < end`) so the exit path respects the same exclusive end boundary as candidate selection.

- Code commit: `f6eeb330a3ff92954d6595d463733dcc78568da8`.
- Regression test commit: `84aaf508eba553ae05558d3968eba58421a7f7f6`.
- First test run exposed an incorrect test expectation: the simulator reports an incomplete remaining horizon as `OPEN`, not `UNAVAILABLE`. This was corrected in commit `4e716089f14b1174e0d1454d4b58155430b477da`.
- Core push run [52989519271](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52989519271) completed **SUCCESS**, with **331 Python tests passed**. The boundary regression is therefore verified at that commit.
- The recurring post-test diagnostic `CalledProcessError: Command '['npx']' returned non-zero exit status 1.` remains present in the log even though the core job concludes SUCCESS. The core workflow has no npx invocation; its source remains **UNRESOLVED**.

PR #1 description was refreshed to reflect the actual Plan C and plan-separated replay implementation, the current validation limitations, pending seven-day replay, and live-trading restrictions. PR remains OPEN and UNMERGED. No change was made to `main` or production `sniper.py`.

The seven-day historical run remains pending; its Plan A/B/C output and artifact are not yet verified. No live approval is granted. News coverage, Plan C session-time attestation, authoritative Dukascopy session interpretation, broker execution/cost contract, and full-year plan performance remain outstanding.


## 31. Preview subprocess diagnostics and latest CI verification — 2026-12-31

The preview runner previously reduced a `subprocess.CalledProcessError` to `str(exc)`, which omits captured provider output. This obscured the actual provider failure reason. The handler now appends non-empty captured stderr and stdout to the diagnostic reason while preserving the existing ERROR status and non-zero fail-closed return. It does not convert provider failures into success or permit trading.

- Code commit: `9ed23992b18e9d0c071a0efa6d30f34daabba91f`.
- Core push run [52990516594](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52990516594): **SUCCESS**, 331 Python unit tests passed.
- Core PR run [52990523288](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52990523288): **SUCCESS**, 331 Python unit tests passed.
- Read-only scanner push run [52990516571](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52990516571): **SUCCESS**. Its output explicitly reports global risk **UNAVAILABLE** and `allow_new_entries=false` because verified trading-session status is unavailable. This is the expected fail-closed outcome, not a valid trading signal or execution approval.
- The three latest job logs were inspected. The prior unexplained post-test npx diagnostic was **not present** in these runs. This confirms it did not recur in these exact logs; it does not identify or explain the source of the earlier diagnostic.

The historical seven-day replay runs [52986942420](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52986942420) and [52989440897](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52989440897) were rechecked. Both remained in progress at **Run bounded Plan A/B/C OHLC exit samples**; artifact upload had not started. No seven-day replay result or artifact is attested. Runtime/performance investigation remains open; no arbitrary lookback truncation has been introduced because it could change strategy semantics.

The preview diagnostics fix is CI-verified. Historical Plan A/B/C seven-day replay remains pending. News/session attestation, Plan C timing attestation, broker execution/cost contract, and durable strategy edge remain unavailable/not established. Live trading remains **NOT APPROVED**; PR #1 remains unmerged and production `sniper.py` remains outside this change.


## 32. Plan replay runtime hot-path optimization — 2026-12-31

A code inspection identified two repeated historical scans in the Plan A/B/C replay path. The optimizations below preserve the existing decision rules and causal candle boundaries; they do not impose a new lookback cap or alter trading thresholds.

- Plan B: `detect_plan_b()` previously recalculated `swing_points(candles[:i])` for every possible breakout index in the retest window. It now calculates confirmed swing points once for the validated candle series and uses binary-search prefix boundaries so each breakout sees only swings that would have been confirmed before that breakout. Code commit: `4b7421c3d25c7632550ae92c53eaa1f83ddb2428`.
- Plan B regression: a test asserts one swing-point computation per detector call while retaining the existing buy/sell, weak-breakout, and 20-candle retest-boundary tests. Test commit: `669e71c2f42d62a9704c3967f2a4ee75585b09f2`.
- Plan C: session range extraction now walks backward from the latest candle and stops at the previous local calendar day, then restores chronological order. This is equivalent to the prior same-local-date filter because replay inputs are strictly chronological; older days cannot contribute to the latest session range. Code commit: `629f7e541cffd975bddf07854d0048a5373be620`.
- Plan C regression: an extreme prior-day candle is added to a fixture and must not change the latest day's range. Test commit and current branch head: `41026f91082c611ff0f89fa7984649798c1eb06c`.
- Core push CI run [52991522477](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991522477): **SUCCESS**, 333 Python unit tests passed. The job log was inspected; no npx diagnostic appeared.
- Core PR CI run [52991530450](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991530450): pending at the time of this attestation; do not claim PR verification until it completes.

These are code-path complexity reductions, not a measured end-to-end speedup claim. A controlled runtime benchmark on the seven-day historical replay is still needed. The historical seven-day Plan A/B/C jobs [52986942420](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52986942420) and [52989440897](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52989440897) were still in the Plan replay step at the last status check; neither had uploaded its artifact. Their outputs remain unverified. No strategy lookback, entry rule, stop, target, or session threshold was changed. Live trading remains **NOT APPROVED**.


## 33. Reuse strict archive validation across causal plan replay — 2026-12-31

The plan replay adapter already validates chronological timestamps and now validates finite positive OHLC values and OHLC consistency once for each complete input timeframe. A private identity token allows the three plan analyzers and their detector functions to skip repeating the same full-prefix OHLC/time validation on every M5 decision, but only when invoked by this validated replay adapter. Direct/public detector calls continue to perform their normal validation. Causal closed-candle prefix construction, per-decision future-time checks, and each strategy's decision rules remain in place.

- Analyzer/detector fast path: `8de402eb2794b07bffdfa23e27f4c1c63ee43eb9`.
- Replay adapter full-archive OHLC validation and trusted-token forwarding: `99903120f83bea09e206383ded560249cff3be12`.
- Regression tests verify malformed OHLC is rejected before replay and the per-prefix detector validation is skipped only on the trusted replay path: `4e56fa989bbb565b319c740db0aa360ecb363405`.
- First CI attempt exposed three test-fixture analyzers that did not accept the new internal keyword; no strategy output was evaluated in those failing runs. The fixtures were corrected to accept the internal keyword in commit `008234c51ea41ec506915faf27418bea9e86c53c`.
- Core push run [52991782863](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991782863): **SUCCESS**, 335 Python unit tests passed.
- Core PR run [52991789574](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991789574): **SUCCESS**, 335 Python unit tests passed.
- Both latest logs were inspected; neither contains the previously unexplained npx diagnostic.

This removes repeated full-prefix validation from the trusted replay loop, but does not yet establish end-to-end runtime or wall-clock speedup. A measured seven-day replay benchmark remains outstanding. Earlier seven-day workflow runs [52986942420](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52986942420) and [52989440897](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52989440897) were still observed in the Plan A/B/C sample step with no artifact uploaded. No result is inferred from those runs. Live trading remains **NOT APPROVED**.


## 34. Dukascopy XAU/USD trading-hours source scope review — 2026-12-31

Official Dukascopy documentation was reviewed for a narrow provider-platform trading-hours fact:

- Dukascopy Europe General Features states most instruments trade from Sunday 21:00 GMT in summer / 22:00 GMT in winter to Friday 21:00 GMT summer / 22:00 GMT winter, and lists the XAU/USD daily trading break as 21:00–22:00 summer / 22:00–23:00 winter. It separately states an expanded 17:00–21:00 summer / 18:00–22:00 winter interruption on US national holidays. Source: https://www.dukascopy.com/europe/english/forex/forex-trading-accounts/link/ (reviewed 2026-12-31; relevant page section “Trading Hours”).
- Dukascopy JForex Trading Sessions lists XAU (Gold) in America/New_York time, 18:00–17:00, and carries a disclaimer that the website information may be incomplete or outdated. Source: https://wiki.dukascopy.com/en/manuals/jforex4-desktop/trading-sessions/ (reviewed 2026-12-31; “Precious Metals”). The daily break aligns with the Dukascopy Europe page after daylight-saving conversion.

**Attestation boundary:** These sources attest trading-hour information for Dukascopy platform/product scopes only. They do not attest the completeness, candle emission behavior, holiday gaps, timestamp/session conventions, or historical archive continuity of the separate `dukascopy-node@1.52.0` BID download pipeline. They also do not attest the user's unknown broker/account schedule. Therefore the replay archive's session interpretation remains **NOT ATTESTED**, and no missing candles may be reclassified as normal closed-market periods on this evidence alone.

Plan C's current 08:00–12:00 Asia/Muscat window (04:00–08:00 UTC) lies outside the documented daily XAU/USD maintenance break in the cited Dukascopy schedules, but that fact does not establish that this is an optimal or validated “Asia session” strategy window. Plan C timing remains **NOT ATTESTED / NOT PERFORMANCE-VALIDATED**; no default was changed and no trading gate was enabled.


## 35. Per-plan replay timing diagnostics and current verification — 2026-12-31

The causal Plan A/B/C candidate replay now records total candidate-replay elapsed seconds and per-plan analyzer elapsed seconds / mean milliseconds per decision. The per-plan metric measures analyzer execution only; total replay elapsed also includes causal prefix slicing and orchestration. Timing fields are diagnostics, not strategy inputs, and do not affect candidate decisions.

- Timing instrumentation: `ae2fbeaba8f4a86ed06b9670fbed90984a5c03e0`.
- Timing-field regression assertions: `42449dedfdc4006a95c7d1d70ccfa82e05855b96`.
- Core push run [52992094324](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992094324): **SUCCESS**, 335 Python unit tests passed.
- Core PR run [52992100734](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992100734): **SUCCESS**, 335 Python unit tests passed.
- Both logs were inspected; no npx diagnostic appeared.
- The historical workflow [52991699745](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991699745), which checked out the updated replay code before timing instrumentation, had completed download, archive conversion and coverage/provenance validation, and was still in the baseline backtest step at the last check. It has not yet produced Plan A/B/C timing measurements or an artifact.

The optimization work now has tests for single-pass swing calculation, latest-day Plan C range extraction, strict archive OHLC validation, and replay validation reuse. Actual seven-day end-to-end runtime and per-plan timing remain **PENDING** until a current historical workflow completes and uploads its artifact. No measured speedup is claimed. Live trading remains **NOT APPROVED**.


## 36. Dukascopy-node candle/tick data contract review — 2026-12-31

The official dukascopy-node v1.52.0 documentation was reviewed to separate verified data-format semantics from assumptions about session coverage:

- Output-format documentation states candle timestamps are Unix milliseconds in UTC and mark the start of the candle; candle OHLC fields correspond to the selected BID or ASK side. Tick rows contain both askPrice and bidPrice, plus askVolume and bidVolume. Source: https://www.dukascopy-node.app/output-formats (reviewed 2026-12-31).
- CLI documentation states `priceType` selects `bid` or `ask`; tick mode includes both sides. Source: https://www.dukascopy-node.app/config/cli (reviewed 2026-12-31).
- The provider's backtesting guide says weekends have no data, holidays can be quiet, and candles can be requested as BID or ASK; it also advises checking data rather than filling expected gaps. Source: https://www.dukascopy-node.app/download-free-forex-tick-data (reviewed 2026-12-31).
- Date/time documentation confirms the UTC timestamp semantics and explicit IANA timezone conversion behavior. Source: https://www.dukascopy-node.app/custom-date-format-and-timezone-conversion (reviewed 2026-12-31).

**Applicability:** This supports the archive's declared UTC candle-start and BID-side semantics for the pinned dukascopy-node client. It also establishes that the client has an ASK candle option and tick output containing both sides in its documented general contract. It does not prove that every requested XAUUSD tick interval is available, that the historical feed has no missing ticks, or that Dukascopy quotes match the user's broker. Current historical workflow still downloads BID candles only; no ASK/tick archive or spread measurement has been produced. Weekend/holiday guidance is generic and is not a complete XAUUSD trading-session calendar. Session-complete coverage remains **NOT ATTESTED**. A separate instrument-specific tick availability/coverage audit and paired tick-spread study would be required before using any measured cost assumption.


## 37. First paired XAUUSD tick-spread sample — 2026-12-31

A new research-only workflow downloaded one UTC calendar day of XAUUSD paired BID/ASK ticks with dukascopy-node v1.52.0 and produced artifact [friday2-xauusd-tick-spread-52992322491](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992322491). Artifact ID: `18340394992`; ZIP SHA-256: `8262534ef9eaa5abead0249f1ff94dc846cb88289eb2becbba235f8ba1c5ee01`; raw tick JSON SHA-256: `fe1238046f4681973c374666113352dc3a6553ccf211e7e9cb8c529fa1916fbc`; artifact retention through 2027-01-14.

**Observed sample:** 7,245 paired ticks; first tick 2026-01-01 23:00:00.596 UTC; last tick 2026-01-01 23:59:58.401 UTC. The requested date range was 2026-01-01 through 2026-01-02 exclusive, but observed data span was only 3,597.805 seconds (about one hour), not a full day. Reason for the short window is not attested and must not be guessed.

Feed spread distribution over only those observed ticks, in XAUUSD price points:
- Mean: 1.405414
- Median: 1.160000
- P90: 2.297000
- P95: 3.126400
- P99: 3.930000
- Maximum: 5.580000

Raw tick data file size: 499,905 bytes. The report file is 753 bytes. These figures describe only this short Dukascopy-node sample; they are **not** representative full-session or all-day spreads, not a cost assumption, not broker-equivalent, and not applied to backtest P&L. Commission, slippage, financing, fills, and holiday/session coverage remain unmodelled/unattested.

The XAUUSD instrument page in the dukascopy-node documentation lists tick data from 2003-05-05 and exposes paired bid/ask tick downloads, but the site states the tool is not affiliated with, endorsed, or vetted by Dukascopy Bank SA. Source: https://www.dukascopy-node.app/instrument/xauusd (reviewed 2026-12-31). The first sample's one-hour span demonstrates why date-range validation alone is not a session-coverage test.

The study script now reports observed span and UTC dates, and the next automatic sample has been moved to 2026-01-05 through 2026-01-06 to avoid repeating the Jan 1 calendar date. That follow-up result is pending; it must be checked before any broader interpretation.


## 38. Full-day paired XAUUSD tick-spread sample — 2026-12-31

The follow-up one-day sample for 2026-01-05 through 2026-01-06 exclusive completed successfully using the free Dukascopy-node v1.52.0 tick feed. Workflow: [52992465444](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992465444). Artifact: `friday2-xauusd-tick-spread-52992465444`; artifact ID `18341690515`; 3,162,786 bytes; retention through 2027-01-14 15:40:31 UTC; artifact SHA-256 `43f5cedf08b8b1ab13f58ceef9501dc74b59d6f9e6f8f56d340db8b8e7c0f7cf`. Raw paired tick JSON SHA-256 `7cc4e221400ee6ba3cdf192048d6b7d1d5096ef34c6d7259e4c288e7a3b72c1d`.

**Observed sample:** 404,125 paired ticks; first tick 2026-01-05 00:00:00.199 UTC; last tick 2026-01-05 23:59:58.686 UTC; observed span 86,398.487 seconds; only UTC date 2026-01-05. Spread distribution in XAUUSD price points: mean 0.736554; median 0.687; P90 0.920; P95 1.000; P99 1.150; maximum 4.937.

This is one full observed UTC calendar-day sample, not a multi-day or seasonal spread study. It does not establish all-session completeness, broker equivalence, commission, slippage, financing, fill/rejection behavior, or a suitable backtest cost model. No spread costs were applied to strategy results. Live trading remains **NOT APPROVED**.

For contrast, the first Jan 1 sample only covered 23:00–23:59 UTC, showing that requested date boundaries alone are not proof of full-day coverage. The study now records observed span and observed UTC dates; every future sample must be checked for those fields before interpretation.


## 39. Plan B full-archive swing-cache optimization — 2026-12-31

The Plan B replay previously recomputed `swing_points()` across the entire growing M5 prefix for every M5 decision. The replay now computes confirmed swing highs/lows once over the validated full M5 archive and passes that immutable cache to Plan B. Causality is preserved because each breakout's original cutoff excludes swing indices that could not yet have their two right-hand confirmation candles at that decision. The Plan B detector only accepts this cache when called through the private replay validation path; ordinary standalone detector calls still calculate and validate their own swing points.

Regression coverage compares cached and uncached Plan B results for every prefix of a dataset with future candles appended, and asserts the candidate replay computes the full-archive swing cache exactly once.

- Plan B cache support: `3687da0caf2fdc6f70c3001b9936aa4397141f0d`.
- Prefix-equivalence regression: `8f648bc0be82b9bae4bb6e2552798e4278b55b98`.
- Replay one-time cache regression: `cf11e49a078add5a6d08c8bfd4aa1b49dbae1aca`.
- Core PR CI [52992882169](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992882169): **SUCCESS**, 343 Python tests passed; no npx diagnostic in inspected logs.
- Core push CI [52992875487](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992875487): **SUCCESS**, 343 Python tests passed; no npx diagnostic in inspected logs.
- Read-only scanner workflow [52992826083](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992826083): **SUCCESS** for the code commit that introduced Plan B cache support; all scan, journal/cache, and artifact-upload steps succeeded.
- New historical workflow [52992838634](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992838634) started against the optimized replay commit and was still downloading the four-timeframe archive at the last check. It has not yet measured full replay runtime or produced a plan replay artifact.

The cache is a semantics-preserving optimization supported by prefix-equivalence tests. **No end-to-end speedup is claimed** until the new historical workflow completes. Existing stuck/slow historical runs remain unresolved and their unfinished outputs are not treated as results. Live trading remains **NOT APPROVED**.


**Latest attestation documentation CI:** the update to section 39 was committed as `7c47601548e913a35cd0909a071fcb278ac47f09`. Push [52992954527](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992954527) and PR [52992963837](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992963837) both completed successfully with 343 Python tests; inspected logs contained no npx diagnostic.


## 40. Latest read-only scanner artifact review — 2026-12-31

The read-only scanner run [52992826083](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992826083) completed successfully and its artifact was downloaded and inspected. Artifact `friday2-scan-52992826083`, ID `18342210211`, ZIP SHA-256 `d9f4e3e749486ea1d836676676ff998b33da65f07bb56be5d01fc678f330129d`, JSON SHA-256 `dcd2f46bbb7812abc802feaa44cd227e003bd3d3fbaa6dd270f2949302dfcc65`, retained through 2027-01-07 15:42:49 UTC.

Observed output:
- Overall scanner status **WAIT**: no fresh M5 liquidity sweep or breakout/retest confirmation.
- Plan A: WAIT; sweep found but next candle lacked strong displacement.
- Plan B: WAIT; no strong breakout with confirmed retest/hold on latest closed candle.
- Plan C: WAIT; Asian range width 22.38 exceeded the configured 20-point maximum.
- Trap diagnostics: **NO_TRADE** because conflicting trap directions were detected at the same decision point.
- H4 context: READY / BEARISH, explicitly informational only and not an authorization gate.
- Position monitoring: no open positions or new position-monitoring events.
- Cross-plan arbitration: NO_CANDIDATE.
- Global risk: **UNAVAILABLE**, `allow_new_entries=false`, because verified trading-session status was unavailable. This correctly blocked entries.
- Economic news payload showed zero events from ShowMyTrades, but that does not attest complete news coverage. The news source limitations and fail-closed global risk policy in the earlier attestation sections remain in force; do not interpret this payload as proof that the protection window had no relevant event.

This artifact validates that the current read-only scanner can complete a run and block entries when session status is unattested. It does not validate profitable signals, strategy edge, broker execution, or live readiness. No orders were placed. Live trading remains **NOT APPROVED**.


**Section 40 documentation CI:** push [52993128178](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993128178) and PR [52993133113](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993133113) both completed successfully with 343 Python tests; inspected logs contained no npx diagnostic.


## 39. Plan B causal swing-cache optimization and CI — 2026-12-31

The Plan B detector previously recalculated `swing_points()` for every M5 decision prefix during the full replay. The replay now precomputes M5 swing points once for the validated archive and passes the cache only through the internal replay-validation token. Plan B retains the original causal cutoff: for a breakout at index `i`, only swings with index strictly less than `i - 2` are eligible, matching the prior `swing_points(candles[:i])` behavior. Future-confirmed swings cannot leak into an earlier breakout decision.

Regression tests compare cached and uncached Plan B detector results at every prefix of a fixture containing later swing confirmations, and assert replay calls the swing calculation exactly once. Core CI push run [52992875487](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992875487) and PR run [52992882169](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992882169) both completed **SUCCESS**. The job records confirm unit-tests passed; log blob was unavailable when test count was requested, so no test count is asserted here.

This change reduces repeated swing calculation work in Plan B. No end-to-end runtime improvement is claimed until a comparable full replay completes and reports timing. The current historical run [52991699745](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991699745) remains in the bounded Plan A/B/C OHLC replay step, with artifact upload pending. The Plan B cache optimization landed after that run's checkout and therefore has not yet been exercised by that in-progress run. Live trading remains **NOT APPROVED**.


## 40. Official XAU/USD trading-session schedule evidence — 2026-12-31

Official Dukascopy Bank SA account-hours documentation explicitly lists XAU/USD as an instrument with a daily trading break. The regular market session is described as Sunday opening at 21:00 GMT in summer / 22:00 GMT in winter through Friday closing at the same respective times; XAU/USD daily break is 21:00–22:00 GMT in summer and 22:00–23:00 GMT in winter. The footnote states XAU/USD is not tradable from 17:00–21:00 during summer time and 18:00–22:00 during winter time on US national holidays. Source: https://www.dukascopy.com/swiss/english/forex/forex-trading-accounts/link/?c=659ee037587d8 (section Trading Hours, reviewed 2026-12-31).

Dukascopy JForex documentation independently lists precious-metals XAU trading hours as 18:00–17:00 in the `America/New_York` timezone. Source: https://wiki.dukascopy.com/en/manuals/jforex4-desktop/trading-sessions (section Precious Metals, reviewed 2026-12-31).

**Attestation scope:** These are official Dukascopy Bank/JForex trading-session rules, not a universal gold-market calendar and not proof that the dukascopy-node historical archive is complete or gap-free. They do not attest other brokers' XAUUSD hours. Special holiday closures, DST transitions, temporary interruptions and feed-side missing records still require explicit treatment. Do not infer that a missing candle is a legitimate session break solely from this schedule. Do not use these hours to mark historical coverage complete without a date-specific calendar implementation and independent archive gap audit. Plan C's Asia/Muscat 08:00–12:00 range remains a strategy parameter, not a broker trading-session rule, and is still **NOT STRATEGY-ATTESTED**.


## 41. ATR suffix-scan optimization and equivalence verification — 2026-12-31

The ATR implementation previously computed true ranges over the entire supplied history, then used only the final `period` values. It now begins at `max(1, len(candles) - period)`, computes exactly the true ranges that contribute to the same SMA result, and preserves their order and summation. This reduces each ATR calculation from a full-history scan to at most `period` true-range calculations without changing the SMA-smoothed ATR definition.

A regression test compares the optimized result exactly against the original full-history reference for candle counts 15, 16, 30, 100 and 257 and periods 1, 2 and 14. Core push run [52993509378](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993509378) completed **SUCCESS**; its job log confirms **343 tests passed** in 0.189 seconds. The matching PR run is still being checked. Historical run [52993509430](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993509430) has started with the optimized code; its current progress and eventual Plan A/B/C replay timing must be verified before claiming end-to-end improvement. This is a code-path efficiency change only; it does not validate strategy edge or approve live trading.


## 42. Latest read-only scanner and CI verification — 2026-12-31

After the ATR optimization, the read-only scanner workflow [52993509379](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993509379) completed **SUCCESS**. Its output still reports global risk `UNAVAILABLE`, `allow_new_entries=false`, reason `Verified trading-session status is unavailable`. This is expected fail-closed behavior: the newly documented Dukascopy Bank hours are provider-specific and do not attest the currently configured Twelve Data feed's session state or the user's unidentified broker/account. The scanner must not inherit Dukascopy's calendar as if it were universal.

Core CI push [52993509378](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993509378) passed 343 tests; PR CI [52993536920](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993536920) passed 344 tests. Neither log contained the previously recurring npx diagnostic. The Plan B swing cache and ATR suffix optimization are code-tested; full-year Plan A/B/C replay timing remains pending because historical runs [52991699745](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991699745) and [52992838634](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52992838634) remain in their Plan A/B/C replay step, while [52993509430](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993509430) is still downloading its four-timeframe history. No artifact or speedup claim is available from these runs yet.


## 43. Cached EMA / zero-copy replay test failure correction — 2026-12-31

The first CI attempt for the MTF EMA and zero-copy candle-prefix replay tests failed because the new test imported `PLAN_ANALYZERS` from `friday2_plans`, although that mapping is intentionally defined in `friday2_plan_replay`. The production replay code was not the source of this failure. The test import was corrected to import `PLAN_ANALYZERS` from its defining module. Corrected commit `2a24f63afd698446031e258c11dce585c5cfeddf` passed both Core CI push run [52993910129](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993910129) and PR run [52993916669](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993916669); both logs confirm **347 tests passed**. Earlier failed runs [52993827852](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993827852) and [52993835747](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993835747) are superseded by the corrected passing runs.

The completed seven-day sample artifact from historical run [52991699745](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52991699745), SHA-256 `e8d8c84872ff864837f5c1cab369e0810c91fa8fb385cc1917ff7874effec1fe`, was inspected. Plan A results by Q1/Q2/Q3/Q4 samples were respectively +0.3656R (28 closed), -0.0359R (7), -0.0836R (9 closed, 2 open), and -0.0708R (10). Plan B results were +0.0904R (76 closed), -0.0828R (69 closed, 2 unavailable), -0.0527R (93 closed, 1 open), and -0.0454R (82 closed). Plan C had zero candidates in all four samples and is **NOT EVALUATED**. The two Q2 Plan B unavailable paths cross a multi-day M5 archive gap; because session closure is not attested, the exit simulator correctly labels them UNAVAILABLE rather than assuming the gap was a legitimate market closure. These seven-day quarter-start samples are small and not full-quarter/full-year holdouts. They do not establish a profitable edge; no costs, broker execution or portfolio overlap are modelled. Live trading remains **NOT APPROVED**.



## 44. Historical replay completion and stale status correction — 2026-12-31

Historical workflow run [52993509430](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993509430) is now confirmed **SUCCESS**. Its `historical-backtest` job completed all 12 steps, including free Dukascopy XAUUSD BID download, strict replay archive conversion, four-timeframe coverage/provenance checks, baseline walk-forward backtest, integrated fail-closed diagnostics, bounded Plan A/B/C OHLC replay, and artifact upload.

Uploaded artifact: `friday2-xauusd-backtest-52993509430`; size 3,922,713 bytes; GitHub artifact digest `sha256:93846e0386517215014afb0acc61d89d9bf1d8aeadbcdb3126e4b4c0ea51fd4e`; artifact ID `18342790205`; retention expiry 2027-01-14. The archive was downloaded and inspected. It contains `plan-separated-replay.json` with status `PLAN_SEPARATED_QUARTER_SAMPLES_COMPLETED` and four quarterly-start sample folds.

**Important code-version limitation:** This historical run checked out head `4ecc1cbb9b35ecc2aa29e143b1526c901523420f`. It predates the subsequent EMA-prefix and zero-copy candle-prefix replay changes. Its plan-separated output contains no replay elapsed-time or per-analyzer timing fields. Therefore this completion verifies the earlier bounded replay path and artifact integrity only; it does **not** benchmark or verify end-to-end runtime of the latest optimized code. No speedup claim is made. A fresh historical run on the optimized head remains required.

This section supersedes stale pending-state statements in sections 41 and 42 for run 52993509430. The matching ATR PR CI run [52993536920](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52993536920) is also confirmed **SUCCESS** (344 tests passed), so section 41's statement that the matching PR run was still being checked is no longer current.

Current development head at this documentation update is `342f5cfc9d0a57462af318237ebd2af677cc3c67`. Core push run [52994351900](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52994351900) and PR run [52994357378](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52994357378) both completed **SUCCESS**, with 347 tests passed in each. The previously observed npx diagnostic did not appear in these two logs; its earlier source remains unidentified, so this is not a root-cause resolution. PR #1 remains open and unmerged. Live trading remains **NOT APPROVED**.



## 45. Per-plan replay timing telemetry — 2026-12-31

The bounded quarterly Plan A/B/C replay report now exports the candidate-replay wall time and per-plan analyzer timing for each fold: total analyzer seconds, average milliseconds per decision, and decision count. This makes later optimized-head runs measurable without conflating provider download, archive conversion, baseline backtest, integrated diagnostics, candidate analysis, and exit simulation. The timing fields are observational only and do not change candidate eligibility, thresholds, exits, or strategy semantics.

A focused CLI test verifies that the replay timing fields are preserved in each quarterly fold. Core push run [52996119892](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996119892) completed **SUCCESS** with **347 tests passed**. Matching PR run [52996122941](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996122941) was still in progress at the time of this entry and is not yet claimed successful.

The history workflow was automatically triggered by the replay CLI change: [run 52996115268](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996115268). At the time of this entry it was downloading the four-timeframe Dukascopy archive; no Plan A/B/C timings or artifact are available yet. When it completes, inspect the artifact and record the actual per-fold timing values. This run is the first expected timing capture after the timing export change, but the exact checked-out commit must be confirmed from the run metadata before attributing it to the current code head.

No end-to-end speedup is claimed until comparable runs on identified code heads and equivalent data windows are available. No arbitrary lookback cap or strategy-semantic change has been introduced. Live trading remains **NOT APPROVED**.



## 46. Timing telemetry CI verification — 2026-12-31

The timing-export implementation and its focused test are now verified on both CI event types. Core push run [52996119892](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996119892) completed **SUCCESS** with **347 tests passed**. Matching PR run [52996122941](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996122941) also completed **SUCCESS** with **347 tests passed**. The documentation update at head `2e7c557ff689fd45a54b4c1fcd46580e8a8ea196` then passed core push run [52996208779](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996208779) and PR run [52996218492](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996218492), each with **347 tests passed**. None of these four inspected logs contained the prior npx diagnostic; its earlier source remains unidentified.

The new historical workflow [52996115268](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996115268) remains in its Dukascopy download step at the time of this update. It has not yet reached plan replay or artifact upload, so no timing output is claimed. Once the run completes, the uploaded per-fold telemetry must be inspected and tied to its exact checked-out code SHA. No speedup or strategy-edge claim is made. Live trading remains **NOT APPROVED**.



## 47. Attestation-document head CI verification — 2026-12-31

Current documentation head `8e82c045cad670ddd2eddc34720c93d68b1532ab` passed Core CI on both events: push run [52996300480](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996300480) and PR run [52996307616](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996307616), each **SUCCESS** with **347 tests passed**. Both logs were inspected; neither contained the earlier npx diagnostic. Its historical source remains unidentified.

The timing-export historical run [52996115268](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996115268) remains in the Dukascopy download step. No Plan A/B/C replay timings or uploaded artifact are available yet. Do not infer that the optimized implementation has passed an end-to-end benchmark from unit-test success alone. Live trading remains **NOT APPROVED**.


## 48. Candidate replay timing propagation correction — 2026-12-31

A code-path audit found that `run_plan_candidate_replay()` measured candidate replay elapsed time, but `run_plan_performance_replay()` did not forward that value in its returned report. The quarterly CLI therefore read a missing field and could export `null` for total candidate replay time even though per-plan analyzer timings were available. This was a reporting/telemetry propagation defect; it did not alter candidate decisions, exit simulation, or strategy thresholds.

Commit `34219a4096e2cabc4a72af997a31ecc680c61649` adds `candidate_replay_elapsed_seconds` to the performance replay report. Its PR Core CI run [52998038276](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52998038276) completed **SUCCESS** with **347 tests passed**. A regression test was then added in commit `8a12f88d73db7806e25922f37cd44837d60868f3`, asserting the performance report exposes a numeric candidate replay duration. Both Core CI push run [52998047886](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52998047886) and PR run [52998054283](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52998054283) completed **SUCCESS**, each with **348 tests passed**. Both logs were inspected; neither contained the earlier npx diagnostic.

The historical workflow [52998031793](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52998031793), on the timing-propagation code commit, was still downloading Dukascopy history at the time of this entry. The earlier optimized-head historical run [52996532066](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996532066) was still executing the bounded Plan A/B/C replay. Neither run is treated as a completed timing benchmark until its artifact is uploaded, downloaded, and inspected. No end-to-end speedup claim is made. PR #1 remains open and unmerged; live trading remains **NOT APPROVED**.


## 49. Twelve Data production-feed contract boundary review — 2026-12-31

Read-only inspection of the existing production `main` branch `sniper.py` confirmed that its legacy fetcher calls `https://api.twelvedata.com/time_series` with symbol `XAU/USD`, interval supplied by the caller, output size, and timezone `Asia/Muscat`; it does not send an explicit exchange selector. The parser reverses the response after unconditionally skipping the first returned value, and consumes only `open/high/low/close/datetime`. No bid/ask fields, spread, price-side declaration, per-candle finality flag, or quote provenance are read by this code. The production file was inspected only and was not changed.

Official Twelve Data commodity documentation identifies a Gold Spot / US Dollar XAU/USD Commodity Aggregate and describes `/time_series` as returning OHLC time-series values; it does not establish in the reviewed page that the legacy request without an exchange selector is bound to a specific provider-side aggregate or that its OHLC is BID, ASK, or MID. The official Forex API v2 support article separately describes a composite weighted-average feed and mid-price WebSocket updates, but this does not attest that the legacy REST `/time_series` request is using that feed/version or that its OHLC has the same price-side semantics. The official WebSocket documentation shows bid/ask fields only “where available” in a separate streaming example; it is not evidence that the REST candle endpoint supplies bid/ask.

Sources reviewed:
- Twelve Data Commodity instruments and endpoint description: https://twelvedata.com/exchanges/commodity?group=core
- Twelve Data Forex API v2 source and delivery description: https://support.twelvedata.com/en/articles/12520817-forex-api-v2
- Twelve Data WebSocket response formats, including conditional bid/ask example: https://twelvedata.com/docs/websocket/websocket-getting-started

Attestation outcome: the legacy production request's exact resolved instrument/exchange, data aggregation/version, BID/ASK/MID semantics, and candle-finality contract remain **UNAVAILABLE / NOT ATTESTED**. The unconditional first-row skip is visible code behavior, not proof that the skipped row is always forming or that every remaining row is closed. Do not use this legacy feed as evidence for broker-equivalent execution prices or for a BID/ASK cost model. No changes were made to `main` or `sniper.py`; this review does not authorize live trading. The F.R.I.D.A.Y. 2.0 preview's explicit closed-candle validation and fail-closed session gate remain separate controls.


## 50. Completed historical Plan A/B/C sample artifact and runtime bottleneck — 2026-12-31

Historical workflow run [52996532066](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/52996532066) has now completed **SUCCESS** and uploaded artifact `friday2-xauusd-backtest-52996532066` (artifact ID `18343963193`). The downloaded ZIP SHA-256 was independently calculated as `0c5d4699c28296fb67b99d0ed0b4e62da2b5d9dc1d379c295426c9f52d3b108e`, matching GitHub's artifact digest. Artifact contents included the historical/replay archives, baseline report, quarterly stress report, integrated diagnostic, and Plan A/B/C sample report.

The Plan A/B/C report is a **seven-day sample at the start of each quarter**, not a full-quarter or full-year Plan A/B/C evaluation. It reports:
- Q1: Plan A 28/28 closed, 53.57% wins, +0.3656R expectancy, +10.2365R total, 4.0000R max drawdown. Plan B 76/76 closed, 43.42%, +0.0904R, +6.8668R, 10.3553R drawdown. Plan C no candidates.
- Q2: Plan A 7/7 closed, 42.86%, -0.0359R expectancy, -0.2515R total, 3.7486R drawdown. Plan B 71 candidates, 69 closed and 2 unavailable paths, 37.68%, -0.0828R, -5.7144R, 11.2039R drawdown; its performance is not interpretable because paths are unavailable. Plan C no candidates.
- Q3: Plan A 11 candidates, 9 closed and 2 still open at the sample horizon, 33.33%, -0.0836R, -0.7525R, 5.0000R drawdown. Plan B 94 candidates, 93 closed and 1 open, 38.71%, -0.0527R, -4.9030R, 17.2280R drawdown. Plan C no candidates.
- Q4: Plan A 10/10 closed, 40.00%, -0.0708R, -0.7077R, 5.0000R drawdown. Plan B 82/82 closed, 37.80%, -0.0454R, -3.7231R, 21.6105R drawdown. Plan C no candidates.

These results are bounded research samples, use a research-only 50% TP1 partial fraction, and model neither broker fills nor costs. The archive's Dukascopy XAUUSD BID provenance is explicit, but session interpretation is `NOT_ASSESSED`; gaps and market closures are not inferred from these results. No durable strategy edge or live suitability is established. Plan C's lack of candidates in these samples is not proof that it can never qualify.

The same artifact's integrated diagnostic sampled one day per quarter: Q1 287 decisions, Q2 288, Q3 288, Q4 288; **zero eligible decisions in all four folds**. Global-risk status was `UNAVAILABLE` for every decision, and all entries were blocked. Historical news/session context and broker BID/ASK execution simulation were unavailable. This is the intended fail-closed outcome, not an execution test.

The artifact included per-plan analyzer timings. Plan B was the dominant runtime cost and degraded materially through the year:
- Q1: 1.8053 ms/decision (3.074379 s total across 1,703 decisions).
- Q2: 26.0710 ms/decision (36.603670 s across 1,404 decisions).
- Q3: 135.8312 ms/decision (223.306471 s across 1,644 decisions).
- Q4: 269.6938 ms/decision (456.321848 s across 1,692 decisions).

Plan A also increased from 0.1202 ms/decision in Q1 to 64.1454 ms/decision in Q4. The artifact's `candidate_replay_elapsed_seconds` field was null because it was produced before the timing-propagation fix recorded in section 48; therefore no total replay elapsed time or end-to-end speedup is claimed. These measurements identify a runtime hotspot but do not, by themselves, establish its root cause.

The artifact was produced on an earlier development commit, before the later bounded-window iteration optimization. That optimization is separately committed as `46481e37eacbd96557950d15272b20002efd319d`, with a regression test in `40d4ab15e67fd09ec0b354655eb5d2bd08f38ae7`; its CI verification is tracked separately and must pass before it is called complete. PR #1 remains open/unmerged, production `main` and `sniper.py` remain unchanged, and live trading remains **NOT APPROVED**.


## 51. Plan B swing-level price-range index — 2026-12-31

The Plan B runtime audit identified repeated full-history swing-level filtering inside each M5 decision. The prior implementation precomputed swing points once, but still copied/scanned all earlier swing highs/lows for each possible breakout in the retest window. The replay path now builds a private immutable-by-convention cache sorted by swing price once per archive. For each breakout, binary search narrows the possible levels to the exact price interval that can qualify; the existing strict causal index cutoff is then applied to those candidates. This retains the prior breakout/retest thresholds, strict prior-swing confirmation boundary, and all qualifying price levels. The direct detector path and legacy validated tuple cache remain supported.

The equivalence test now compares cached indexed results with uncached results for every causal prefix, including future bars that may confirm later swings. The replay-level instrumentation test confirms the archive swing computation is still invoked exactly once. The first CI attempt exposed a stale test monkeypatch target after the cache builder moved into friday2_plans; the test was corrected to instrument the actual friday2_plans.swing_points call. No production strategy threshold or execution behavior was changed.

Commits: detector/index 2b783d9f9bd5594277b3c07b2a59cc077e918e24; replay wiring f8521a3dcbf6d347e54e10e8d4b8464691c2c6ad; causal-prefix test a71bdc414221e80305dd0f15636294e96883f418; reusable-list correction 319148ce95dae70ef78fc4c3d390d2bb9d1ffa61; instrumentation test correction 7b7a96ce81b38ad05e69515e2bb255fc4a3f2ba4. Final Core CI push [53002084241](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53002084241) and PR [53002089943](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53002089943) both completed **SUCCESS**, each with **349 tests passed**. Both logs were inspected; the two causal-cache regression tests passed and the earlier npx diagnostic did not appear. An earlier attempt on this change failed only because the test still patched the removed replay-module import; that failure was corrected and the final two CI runs passed.

This is a code-path optimization, not yet a measured runtime improvement. A fresh historical Plan A/B/C run on this exact optimized head is still required to compare Plan B Q3/Q4 analyzer timings against the previous artifact. No speedup, strategy edge, or live suitability is claimed. PR #1 remains open/unmerged, production main and sniper.py remain untouched, and live trading remains NOT APPROVED.

## 52. Trap diagnostic swing-cache optimization and freshness-policy audit — 2026-12-31

A code-path audit of `friday2_traps.py` found that the failed-retest loop recalculated swing points over a growing candle prefix for every possible breakout candle. The detector now computes the full-series swing candidates once and applies the same strict causal cutoff (`swing_index < breakout_index - 2`) before using them. The latest-candle false-breakout path also applies the original lookback-window boundaries, including the two-bar swing confirmation margin. This avoids repeated swing calculations and prefix-list allocations without allowing a swing to use bars that were not yet closed at the historical decision point.

Regression tests instrument the swing function and confirm one call per valid trap scan, and compare cached full-series swing candidates against independently computed swing points for every tested causal prefix and lookback slice. Existing invalid-input, normal-market, and replay-pipeline trap-block tests remain in the suite. Commits: implementation `f59d8b8ebb7da2acc092112686153c5f194f2b6d`; single-call regression test `800e1fc43eaad41b7ad53c19f39b64d24b15d6f3`; causal-prefix/lookback equivalence test `7fef3f0a5e215a54bfa910b22ada4b24739ff366`. Core CI push [53005372060](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53005372060) and PR [53005378993](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53005378993) both completed **SUCCESS** with **351 tests passed**; both logs confirm `test_swing_points_computed_once_for_trap_scan` and `test_cached_swings_match_every_causal_prefix_and_lookback` passed. This verifies the code path and causal cutoff test coverage; it is not yet a measured runtime benchmark or evidence of improved trading performance.

The scanner freshness policy was also inspected. `friday2_preview.py` currently contains internal maximum-age limits of M5 20 minutes, M15 45 minutes, H1 180 minutes, and H4 600 minutes. No authoritative source reviewed in this audit establishes that these exact limits are appropriate for the configured Dukascopy payload, the relevant candle intervals, or all intended operating sessions. Their status is therefore **INTERNAL OPERATIONAL GUARD / NOT STRATEGY-ATTESTED**; they must not be interpreted as broker-session evidence or as permission to trade. The separate broker-specific session gate remains explicitly `UNAVAILABLE`, so `global_risk.allow_new_entries` remains false regardless of these freshness checks.

The previously observed repeated `FAILED_RETEST` diagnostics are diagnostic events associated with distinct candidate levels/breakout histories; they are not Python exceptions or workflow failures. This optimization does not suppress or merge events, and no directional rule or trap threshold was changed. Event aggregation remains a separate review item because it could alter diagnostic detail. PR #1 remains open/unmerged; production `main` and `sniper.py` remain untouched; live trading remains **NOT APPROVED**.


## 53. Plan A opposing-zone suffix index — 2026-12-31

A runtime audit of `analyze_plan_a_setup()` found that every qualifying Plan A decision materialized all M15 supply/demand zones and order blocks, then each detector rescanned the post-confirmation candle tail separately for every zone to establish invalidation. Plan A's risk gate only consumes the nearest valid opposing zone; it does not use zone touch counts. The Plan A path now computes suffix maximum/minimum close indexes once and uses them to test zone invalidation in constant time per zone. It derives only the directionally relevant supply or demand swing zones and bearish or bullish order blocks, then selects the same nearest valid zone relative to the current entry.

The order-block search retains the existing five-candle lookback, 1.2 ATR impulse threshold, last opposite-colour origin candle, structure-break condition, zone rounding, and post-impulse invalidation rule. Supply/demand zones retain the existing two-left/two-right confirmed swing definition, pivot bounds, rounding, and post-confirmation invalidation rule. The optimized path omits touch-count calculation because it is not read by Plan A's risk gate. No entry trigger, direction, stop, target, ATR, risk, or lifecycle threshold was changed.

A deterministic randomized equivalence test compares the optimized nearest opposing zone with the previous full `detect_supply_demand_zones()` + `detect_order_blocks()` selection across 20 generated 180-candle histories, for both BUY and SELL. Core push run [53006939485](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53006939485) completed **SUCCESS**; its inspected job log reports **352 tests passed**, including `test_suffix_index_matches_legacy_nearest_zone_selection`. The log contained no traceback, test failure, or earlier npx CalledProcessError diagnostic.

This verifies equivalence on the deterministic test corpus and CI behavior; it is not yet a measured historical runtime improvement. A fresh historical Plan A/B/C benchmark on this exact optimized head is still required before reporting speedup. Historical benchmark execution remains separate from unit-test verification. PR #1 remains open/unmerged, production `main` and `sniper.py` remain untouched, and live trading remains **NOT APPROVED**.


## 54. Forward-test scope freeze, external trigger and research ledger — 2026-12-31

The user approved the following operating contract for the next phase:

1. Freeze and audit the current strategy/model before changing entry, exit, confirmation, or plan thresholds. The audited development baseline is commit `a8bd7a4d4f3301bb784005a3dbdca07821485a8f`; this is a code baseline, not a claim that the model is production-ready.
2. Forward-test on live candles in research/record-only mode until both the trading-session gate and news gate are independently verified. Any unavailable critical gate remains fail-closed. Candidate diagnostics may be retained for research, but no actionable trade signal may be issued while a critical gate is unavailable.
3. Do not implement Telegram delivery. The user will specify a notification channel later; no channel is selected or authorized yet.
4. Preserve production `sniper.py` and do not merge PR #1 without the user's explicit approval.
5. After safety-gate verification and the later user-selected notification delivery implementation, collect at least 30 forward-test signals before making a reliability assessment. Thirty is an initial evaluation threshold, not statistical proof or a guarantee.

### External recurring trigger

The user identified the existing production pattern: cron-job.org sends an authenticated external `workflow_dispatch` request, rather than relying on GitHub's `schedule` event. This is compatible with keeping the scanner workflow on `friday-2.0-dev` and leaving default-branch `main` unchanged.

Official GitHub workflow-dispatch documentation confirms that the REST endpoint accepts a branch ref and requires a fine-grained PAT with repository **Actions: write** permission (or a classic token with the broader `repo` scope). Official cron-job.org documentation confirms custom HTTP methods, headers and request bodies are supported. No token or credential is stored in this repository.

Configuration target for the user's cron-job.org account (not yet created/verified by this assistant):

- Method: `POST`
- URL: `https://api.github.com/repos/mianalee535-oss/friday-gold-sniper/actions/workflows/friday2-preview.yml/dispatches`
- Headers: `Accept: application/vnd.github+json`; `Authorization: Bearer <fine-grained-token>`; `X-GitHub-Api-Version: 2022-11-28`; `Content-Type: application/json`
- Body: `{"ref":"friday-2.0-dev"}`
- Token scope: only this repository, Actions permission set to write; no Contents permission is needed for the dispatch token.
- Suggested cadence: every 15 minutes, subject to the user's existing cron-job.org schedule preference.

The workflow already listens for `workflow_dispatch` and explicitly checks out `friday-2.0-dev`. The cron-job.org account is not connected to the available tools, so job creation, token placement, schedule activation and cron execution-history verification remain **PENDING USER-SIDE CONFIGURATION**. No secret was requested or exposed, and no recurring operation is claimed active.

### Append-only research ledger

Added `friday2_audit_ledger.py` and `tests/test_friday2_audit_ledger.py`. Each scanner invocation now writes a complete self-contained JSONL record under `.friday2-ledger/YYYY-MM-DD.jsonl`, including:

- Full scanner output and diagnostics, all baseline / Plan A / Plan B / Plan C statuses and candidate details.
- Blocked candidates, arbitration results, every NO_TRADE status/reason, news and global-risk gate outputs.
- Run ID/attempt, branch ref, commit SHA, UTC record time, schema version and stable idempotency key.
- Explicit `RESEARCH_ONLY` classification and `actionable: false` regardless of candidate status.

The append path fsyncs each record, rejects corrupt/unsupported existing JSONL instead of overwriting it, and deduplicates a repeated GitHub run attempt. The workflow now grants its own `GITHUB_TOKEN` Contents: write permission and commits the daily ledger file back to `friday-2.0-dev`. The ledger directory is deliberately absent from the workflow's push-path allowlist, preventing ledger commits from recursively launching another scan. The existing cache-based signal-ID state remains a separate deduplication aid; the committed JSONL ledger is the durable research record. Scanner exceptions are also written as `ERROR` records when the ledger itself remains readable/writable; if the ledger is the failing component, the scanner emits the error to the workflow log without recursively retrying persistence. A regression test asserts corrupt signal state is retained as an ERROR ledger record.

Core push CI [53017504617](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53017504617) completed **SUCCESS**, with **357 tests passed**, including all five new audit-ledger tests. Core PR CI [53017511527](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53017511527) also completed **SUCCESS**, with **357 tests passed**. The first end-to-end scanner attempt [53017504869](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53017504869) produced the ledger record but its commit push was rejected as non-fast-forward: a documentation commit moved the dev branch after that run checked it out. This recurring-write failure was investigated from the job log; the workflow now fetches and rebases onto the latest dev branch before pushing. The subsequent scanner run [53017651497](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53017651497) completed **SUCCESS**, including the ledger commit step. The next scanner run [53017760408](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53017760408) also completed **SUCCESS**. The committed file `.friday2-ledger/2026-12-31.jsonl` was fetched back from `friday-2.0-dev` and parsed successfully; it contains two self-contained records, one per run, with all four strategy statuses, news result, unavailable session gate and explicit `RESEARCH_ONLY / actionable=false` classification. Both scanner outputs were WAIT across baseline and Plans A/B/C; no trade signal was issued. The latest scanner artifact is diagnostic only and expires after seven days; the committed JSONL file is the durable record. After adding scanner-error persistence and its regression test, core push CI [53017826688](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53017826688) and core PR CI [53017832320](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53017832320) both completed **SUCCESS**, each with **357 tests passed**.

### Safety and status

The scanner still explicitly passes `session_status="UNAVAILABLE"` to global risk. The news provider's status/coverage is not independently attested as complete or sufficient. Therefore all records are research-only and no actionable trade signal may be issued. Session/news attestation, full safety-gate verification, cron-job.org setup and execution verification, notification delivery (channel intentionally undecided), and the 30-signal forward test remain pending. Telegram is excluded.

PR #1 remains required to stay OPEN and UNMERGED; production `main` and `sniper.py` remain untouched. This work does not approve live trading.

## 55. Research ledger tamper evidence and crash-recovery hardening — 2026-12-31

The research ledger now stores a canonical SHA-256 digest per record and links new records to the preceding record digest through previous_record_hash. On every append, the writer validates every existing JSONL line, each available record digest, and each available chain link before writing. This detects changed record content, deleted/reordered records within a linked segment, malformed JSON, empty lines and interrupted/truncated tail writes. Duplicate workflow run-attempt IDs remain idempotent.

Compatibility is deliberately conservative: pre-hash legacy records remain readable and are not silently rewritten. Existing independent-hash records without a chain-link field remain digest-checked; the next newly appended record begins a linked chain from the latest verified digest. Legacy records without hashes cannot be retroactively authenticated. A truncated or malformed record is not auto-truncated or discarded: append fails closed and preserves the bytes for investigation/recovery. This avoids silently deleting audit evidence.

The scanner workflow already defines a single concurrency group (friday2-preview-state) with cancel-in-progress=false, serializing workflow scans that mutate the shared state and append the daily ledger. Its commit step fetches/rebases the development branch before push to address non-fast-forward updates. This serializes GitHub workflow runs; it does not prove protection against an independent writer outside that workflow.

Regression coverage now includes content tampering, middle-record deletion/hash-chain break, duplicate run attempts, corrupt JSONL, truncated-tail preservation, legacy unhashed-record compatibility and chaining forward. Core push run [53021334481](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53021334481) and PR run [53021343084](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53021343084) both completed SUCCESS with 361 tests passed. Earlier intermediate CI failures were inspected: one was a test fixture newline escaped incorrectly; another exposed an uninitialized chain-head variable, which was corrected. Do not cite those intermediate runs as successful verification.

Integrity limitation: an unkeyed hash chain is tamper-evident against accidental edits and partial deletion when the latest trusted chain head is retained, but an actor able to rewrite the entire ledger can recompute all hashes. Strong authenticity would require an independently protected signing key or external immutable checkpoint; none is configured or claimed.

News evidence was independently rechecked against the provider's current API documentation and terms on 2026-12-31. The provider documents stable event IDs, moved/tentative states and a changes endpoint, but explicitly provides no guarantee of completeness or timing. The current adapter does not reconcile every event family against publisher primary sources or archive/replay the changes feed. Comprehensive XAUUSD news coverage remains NOT ATTESTED / BLOCKED; see NEWS_SOURCE_ATTESTATION.md section 9.

Session evidence was also rechecked against Dukascopy Bank SA's official XAU/USD break table and JForex precious-metals session table. These establish Dukascopy's own published schedule only. The Dukascopy real-time archive/client is not the user's broker, and no exact broker/account server, holiday calendar or observed broker-hours equivalence is established in this repository. Therefore the user's trading-session gate remains UNAVAILABLE / BLOCKED. No session attestation was promoted.

All research records remain RESEARCH_ONLY / NOT_ACTIONABLE. No real-trade signal is permitted until both gates are independently attested. PR #1 remains open/unmerged; production main and sniper.py remain untouched; cron-job.org activation is pending user-side configuration; no 30-signal forward test has started.
### Concurrent branch-update recovery follow-up

During the post-hardening scanner run [53021281332](https://github.com/mianalee535-oss/friday-gold-sniper/actions/runs/53021281332), market scanning and artifact upload succeeded, but the ledger commit push failed because a documentation commit advanced the dev branch after the workflow's fetch/rebase and before its push (GitHub rejected the expected old branch SHA). This is a distinct race from a conventional non-fast-forward caught before rebase. The workflow commit step now retries fetch + rebase + push up to five times with increasing short delays. This retry path is implemented but remains **END-TO-END UNVERIFIED** until a later scanner run completes its ledger commit step. The failed run's scan artifact was uploaded; do not count it as a committed ledger record.

## 56. Jaal Control two-sided research MVP — initial implementation

**Scope approved:** small research-first increment only. Probability calibration and regime classification are explicitly deferred. No production promotion or live-entry permission.

### Implemented on `friday-2.0-dev`

- Added independent `friday2_jaal.py`; scanner now includes `jaal_control_analysis` in every full scan record.
- Pre-maps prior UTC-day PDH/PDL when the supplied M5 history actually contains the prior day.
- Maps causally confirmed M15 swing highs/lows and EQH/EQL using only closed candles; the active map is capped at the nearest eight levels per side, with PDH/PDL reserved when available.
- Adds active M15 supply/demand zone edges as separate mapped levels. Break/flip and sweep/reversal are evaluated as alternative scenarios at each mapped level.
- Each mapped level now carries explicit two-way scenario templates: BUY-side liquidity maps sweep-reversal SELL and break-flip BUY; SELL-side liquidity maps sweep-reversal BUY and break-flip SELL. Each template predefines both AGGRESSIVE (displacement-body midpoint limit hypothesis) and CONFIRMED (retest/rejection) entry rules, wick-based stop anchor and nearest-magnet target rule. Exact numeric entry/SL/TP are only resolved when the trigger candle exists; fixed premarket prices would otherwise be stale.
- BUY and SELL scenarios are both evaluated. If opposing-direction candidates occur in the same scan, all such candidates are marked `BLOCKED_AMBIGUOUS_TWO_WAY`; no side is silently preferred.
- Each candidate includes entry, structural stop from the trigger candle, nearest mapped target magnet(s) where available, source level, setup, entry model and candle timestamp.
- The existing append-only scan ledger preserves the complete Jaal map and candidate diagnostics. It also computes a cautious scan-to-scan market-movement audit using the prior scan close and the intervening M5 OHLC window. All outputs remain `RESEARCH_ONLY` and `actionable=false`.

### Provisional parameters and explicit limitations

- Displacement body threshold 0.35 × current M5 SMA-ATR; level tolerance 0.15 × M5/M15 SMA-ATR (with 0.01 floor); stop buffer 0.01 price units. These are implementation hypotheses, **NOT STRATEGY-ATTESTED**.
- The engine does not claim a broker-valid limit fill, actual spread/slippage, or executable BID/ASK price. No order is placed.
- PDH/PDL are omitted and listed as missing when the prior UTC day is outside the supplied M5 history. The current live fetch window may not contain a full prior day; therefore PDH/PDL availability is not guaranteed yet.
- Structural targets are nearest mapped levels, not calibrated TP probabilities. No probability number is emitted.
- No position management, partial close or break-even action is connected to this research engine.
- The initial missed-move audit measures upside/downside/range movement between consecutive scans, counts prior Jaal candidates, and can label a documented global-gate block as `GATE`. When no prior candidate exists, it deliberately reports `FILTER_LOCATION_DELAY_UNRESOLVED` rather than guessing which filter/location/timing caused the miss. Actual captured points remain null because no order/fill integration exists. Therefore this is a scan-to-scan movement audit, **not yet a complete root-cause or execution-capture audit**.
- No 30+30 sample has been collected. The 30 aggressive and 30 confirmed comparison remains a future evaluation milestone.
- News and broker-session gates remain unavailable/unattested. All Jaal candidates are research-only; no actionable signal is permitted.

### Verification

- Core test run `53028967287`: SUCCESS, 369 tests passed, including aggressive and confirmed entry models, target-buffer, compact map, missing prior-day fail-closed, two-way scenario templates, ambiguity guard, invalid timestamp, no-candidate and missed-move/no-fill honesty cases.
- PR core test run `53028997770`: SUCCESS, 369 tests passed.
- An earlier assertion expected the wrong SELL target-side buffer (94.99 rather than 95.01); the assertion was corrected and the complete suite rerun successfully.
- Scanner workflow run `53028991022`: SUCCESS; all steps completed, including Jaal scan, append-only ledger commit, state saves and artifact upload. The ledger was re-read from the development branch and contains the two-way scenario templates. Its newest scan had a Jaal candidate and global session gate `UNAVAILABLE` / `allow_new_entries=false`; its missed-move audit was `UNAVAILABLE` because the scans were only seconds apart and no new M5 candle had closed. This is the correct fail-closed audit result, not an inferred zero move. A prior scanner pair (run `53028967200`) measured 2.76 XAUUSD price points upside and 0.04 downside across one newly closed M5 candle; it labelled the prior candidate `GATE`-blocked and kept `captured_points=null` because no order/fill tracking exists.
- `main`, production `sniper.py`, and PR #1 merge state are outside this change. PR #1 remains open/unmerged.
