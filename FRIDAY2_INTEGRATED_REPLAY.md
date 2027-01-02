# F.R.I.D.A.Y. 2.0 Integrated Historical Replay — Engineering Specification

**Status:** DESIGN / NOT IMPLEMENTED  
**Date:** 2026-12-31  
**Branch:** friday-2.0-dev  
**Purpose:** Define a leakage-controlled replay of the complete read-only decision pipeline without converting unknown historical inputs into guessed values.

## 1. Why the existing backtest is insufficient

The current walk-forward backtest calls only the baseline analyze_xauusd_setup() engine with M5/M15/H1 candles. It does not execute the Plan A/B/C detectors, H4 context, CHAOS_SHIELD, trap detector, cross-plan arbitration, signal lifecycle, economic-news gate, or broker-session gate in the same order as the live preview. Its current full-year 2026 BID-only result is recorded in FRIDAY2_ATTESTATION.md. The observed positive gross expectancy is small and becomes negative under a hypothetical 0.20-point round-trip cost. That result is not an integrated-system validation.

## 2. Non-negotiable replay rules

1. **Decision-time isolation:** At each M5 close timestamp T, only candles whose full interval has closed at or before T may be passed to any detector.
2. **No future state:** Future candles may be used only by the exit-path evaluator after a candidate is frozen. They must never influence candidate generation, zone discovery, filters, arbitration, or risk context.
3. **Same pipeline order:** Replay the same order as friday2_preview.py: data validation/freshness; closed-candle preparation; H4 context; baseline and Plan A/B/C; cross-plan arbitration; CHAOS_SHIELD; trap block; news/session global risk; signal lifecycle/deduplication; then candidate record. Existing-position monitoring is a separate stream and must not create new entries.
4. **Fail closed:** Missing, malformed, stale, or historically unavailable gate inputs are UNAVAILABLE, never CLEAR.
5. **Separate diagnostics from eligibility:** Strategy candidates before global gates may be counted as diagnostic candidates. Executable-eligible candidates must be separately counted after every gate. Do not present diagnostic results as approved trades.
6. **No hidden threshold tuning:** Keep current values fixed for the first replay. Sensitivity tests are separate, predeclared experiments, not post-hoc optimization on the same sample.
7. **Execution honesty:** BID-only OHLC and hypothetical costs do not establish executable fills. No broker-equivalent performance claim without synchronized broker BID/ASK history and documented commissions, swaps, slippage and fill assumptions.

## 3. Required historical input schema

Required price series: M5, M15, H1 and H4, each with timezone-aware UTC candle start, OHLC, source identifier, price side, and interval. Validate strictly increasing unique timestamps, OHLC consistency, finite positive prices, and exact interval identity.

Coverage report must include first/last timestamp, count, duplicate count, out-of-order count, missing expected intervals, and all gap lengths. Do not label gaps as errors or valid market closures until the exact provider instrument calendar and its daily breaks/weekend/holiday schedule are attested. A simple "all months present" check is not a gap-free coverage test.

Historical context inputs must be time-indexed and independently sourced:
- economic calendar snapshots/events with publication/update timestamps, currency, impact, event timestamp, provider and provenance;
- broker-specific XAUUSD session state including timezone, DST and holiday handling;
- broker BID and ASK quotes or bars if execution-cost realism is claimed.

If these historical inputs do not exist, the corresponding gates return UNAVAILABLE and block eligibility. Do not backfill today's news/session state into past timestamps.

## 4. Replay sequence at each M5 decision close

1. Build a decision timestamp at the end of the just-closed M5 candle.
2. Slice M5/M15/H1/H4 histories using close-time cutoffs, not candle-start comparison alone.
3. Validate freshness and history sufficiency against separately attested rules. Until limits are attested, report freshness as diagnostic and do not claim it is production-valid.
4. Build H4 context and retain ALIGNED / COUNTER_TREND / NEUTRAL / UNAVAILABLE as descriptive fields only; H4 must not silently become a hard filter.
5. Run baseline, Plan A, Plan B and Plan C independently using only the as-of histories and the same signal-history state that would have existed at T.
6. Arbitrate simultaneous candidates conservatively. Preserve rejected-plan reasons.
7. Apply CHAOS_SHIELD and trap detection using only candles available at T. Preserve each diagnostic and its blocked candidates.
8. Apply historical news and broker-session global risk. If either dimension is missing or stale, eligibility is false.
9. Apply signal lifecycle and duplicate suppression using a replay-local persistent state. Never use the final live state file as if it existed historically.
10. Record the full decision trace, including every plan result, every gate status/reason, chosen candidate, signal ID and input cut-off timestamps.
11. Only after the decision record is immutable may future M5 candles be supplied to the trade-path evaluator.

## 5. Evaluation layers and reporting

Report at least three separate layers:
- **Raw strategy diagnostics:** each plan's candidate count and outcome under the existing conservative path model, clearly marked as ungated diagnostic research.
- **Pipeline-gated eligibility:** counts after arbitration, CHAOS, trap, news and session gates. UNAVAILABLE must remain blocked; if historical gate evidence is absent, expected eligible count may be zero and must not be bypassed.
- **Broker execution simulation:** only available after attested broker BID/ASK, costs, contract/point conventions, session calendar and fill model exist. Until then report NOT AVAILABLE.

For each layer include candidate counts, rejection counts by reason, closed/open/unresolved counts, win rate, expectancy, total R, drawdown, monthly and regime breakdowns, and sensitivity to predeclared costs. Include sample-size labels and confidence intervals where methodology is specified. Never rank or optimize parameters on the same data used to claim out-of-sample performance.

## 6. Required tests before implementation is accepted

- Candle-close boundary tests for M15/H1/H4, including exact boundary and one-second-before/after cases.
- Future-candle mutation tests: modifying any post-decision candle must not change the decision trace at T.
- H4 informational-only invariant tests.
- Plan A/B/C and baseline fixture tests under a single shared replay clock.
- Cross-plan arbitration tests for one, multiple same-direction and opposite-direction candidates.
- CHAOS and trap blocks must suppress all fresh candidates but not existing-position monitoring.
- Missing/stale historical news or session inputs must produce UNAVAILABLE and no eligible entry.
- Replay-local signal deduplication must match sequential scan behavior and remain deterministic.
- Gaps, duplicate timestamps, missing timeframe bars, malformed OHLC and source-side mismatches must fail closed or be explicitly reported.
- Exit evaluator must receive only candles strictly after the signal candle; same-candle stop/target ambiguity remains explicitly conservative.
- Full CI and reproducible artifact report; no production workflow or live sniper.py modifications.

## 7. Current blockers and decision

- Historical H4 data is not included in the existing 2026 backtest artifact's converted dataset; the current downloader fetches only M5/M15/H1.
- Historical economic-news snapshots and broker-specific session calendar are not established.
- Existing history is Dukascopy BID-only and is not broker-equivalent evidence.
- Strategy thresholds and freshness limits remain NOT ATTESTED.
- Current backtest has a fixed 48-M5 exit horizon and non-overlap model; these need sensitivity and independent rationale.
- Visual chart interpretation is not part of the deterministic historical replay because no free vision runtime/data archive is configured and attested.

**Decision:** Do not claim integrated replay exists yet. First implement the reusable as-of data slicing and coverage audit with tests, then integrate the four plan engines and H4 context. Keep global risk fail-closed until historical trusted inputs are available. Keep live_trading_approved=false.


## 8. Implementation increment — gate orchestration (2026-12-31)

**Implemented (research-only):** `friday2_replay_pipeline.py` now accepts detector outputs already computed from as-of closed candles and applies the preview's downstream gate sequence: cross-plan arbitration, CHAOS_SHIELD, trap detection, then global news/session risk. It preserves per-plan results, gate trace, H4 context (informational only), and explicitly marks broker execution simulation unavailable. Missing detector results and unavailable/chaotic/trap/global-risk states cannot produce an eligible diagnostic candidate.

**Tests added:** `tests/test_friday2_replay_pipeline.py` covers single candidate, multi-candidate conflict, CHAOS clear/block/unavailable, trap block, unavailable session, missing detector, H4 informational-only invariant, input immutability, and timezone validation.

**Not yet implemented:** This is a downstream gate orchestrator, not the complete historical replay runner. It does not yet iterate a historical M5 timeline, call the baseline/Plan A/B/C engines at each decision time, maintain replay-local signal lifecycle state, or evaluate future exits. Historical news/session snapshots and broker BID/ASK remain unavailable/unattested. No production approval follows from these tests. CI must pass before this increment is considered verified.


## 9. Historical decision timeline harness (2026-12-31)

Added `replay_decision_timeline()` to `friday2_replay.py`. It advances one decision per M5 candle close, slices every supplied timeframe using its own interval-close boundary, and invokes a caller-supplied deterministic evaluator with only as-of candles. It validates chronology/OHLC and timezone-aware replay bounds; evaluator output must be a dictionary. It performs no external fetches, state writes, alerts, or order actions.

Four additional tests cover per-close invocation, M15/M5 as-of alignment, future-candle exclusion, time-window filtering, and invalid evaluator output. The core workflow compile step now includes both replay modules.

**Boundary:** This is a reusable timeline harness, not yet the final engine binding. A caller still needs to wire the baseline and Plan A/B/C analyzers plus chaos/trap and historical global-risk snapshots into the evaluator. Broker costs and exit/fill simulation remain unimplemented and unattested. CI run `52934812875` is queued at the time of this update.


## 10. Real strategy-engine adapter (2026-12-31)

**Implemented (adapter + unit tests):** `friday2_replay_engine.py` now binds the actual baseline `analyze_xauusd_setup` and Plan A/B/C `analyze_*_setup` functions to one replay decision. All four receive the same M5/M15/H1 histories already sliced by `replay_decision_timeline`; H4 context is built from the supplied as-of H4 slice. The adapter then runs the existing CHAOS_SHIELD, trap detector and downstream arbitration/global-risk orchestrator.

**Historical evidence contract:** Session/news values are explicit inputs. If the caller does not supply archived, decision-time-appropriate evidence, the adapter supplies UNAVAILABLE and the global gate blocks eligibility. It does not fetch current news during historical replay or manufacture historical session state. The adapter has no network, state-write, alert or order side effects.

**Tests:** Added four tests for all-four-engine wiring, shared as-of input identity, fail-closed missing historical context, invalid time/context and missing timeframe rejection. CI compilation now includes the adapter.

**Remaining boundary:** This increment wires one decision's actual detectors into the timeline harness, but a full dataset runner must still load and validate source-tagged M5/M15/H1/H4 histories, provide a time-indexed historical session/news archive, maintain replay-local signal deduplication state, and evaluate future exits separately. No integrated performance claim or live approval follows.


## 11. Provenance-aware historical archive loader (2026-12-31)

**Implemented:** `friday2_replay_data.py` provides a local JSON archive loader for exactly four XAUUSD series: M5, M15, H1 and H4. Each timeframe must independently declare a non-empty source ID, explicit BID/ASK/MID price side, and the exact interval length. The loader rejects UNKNOWN price side, missing timeframes, schema/instrument mismatch, naive timestamps, booleans/non-finite/non-positive prices, inconsistent OHLC, duplicate timestamps, out-of-order rows and interval mismatch. It does not sort, repair, synthesize or download data.

**Coverage/provenance report:** The loader preserves per-timeframe source ID, price side, interval, count and first/last candle starts, and attaches the existing gap diagnostics. Gaps remain descriptive; no weekend, holiday or daily-break inference is made. The report explicitly keeps session interpretation and broker execution equivalence unestablished and sets `live_trading_approved=false`.

**Schema v1 example:**

```json
{
  "schema_version": 1,
  "instrument": "XAUUSD",
  "timeframes": {
    "M5": {
      "source_id": "provider-export-id",
      "price_side": "BID",
      "interval_minutes": 5,
      "candles": [
        {"datetime": "2026-01-01T00:00:00+00:00",
         "open": 2000.0, "high": 2002.0, "low": 1998.0, "close": 2001.0}
      ]
    }
  }
}
```

The same per-timeframe object is required for M15, H1 and H4, with matching interval values. The example is a schema illustration, not a real market-data attestation or complete archive.

**Tests:** Ten tests cover provenance, four-timeframe requirements, schema/instrument, side and interval validation, chronology, timestamps/prices, gap reporting, local file loading and invalid JSON. CI compile step includes the loader.

**Remaining boundary:** No historical archive has been supplied or independently attested by this increment. The loader does not create historical candles, prove provider completeness, classify gaps as market closures, supply historical session/news context, or establish ASK/spread/commission/fill data. A real archive must be loaded and its provenance independently verified before any replay results are treated as evidence.


## 12. Sequential integrated replay runner (2026-12-31)

**Implemented:** `friday2_integrated_replay.py` runs the as-of M5 timeline through the real-engine adapter sequentially. It calls a caller-supplied historical-context provider at each decision time, passes only the archived context returned for that timestamp, and maintains an in-memory replay-local seen-signal list. Only a gate-eligible selected signal ID is added, matching the intended post-gate lifecycle boundary. No live network calls, persistent state writes, alerts or orders occur.

**Tests:** Four tests cover sequential invocation, as-of candle slicing, replay-local duplicate state, missing context pass-through, invalid context and required callback. CI compilation includes the runner.

**Remaining boundary:** This runner is an orchestration API, not a source of historical evidence. It cannot create a trusted session/news archive; absent context remains fail-closed. Its eligibility counters are diagnostic only. Future exit simulation, full real-data run, execution costs, walk-forward validation and attestation remain outstanding.


## 13. Conservative exit-path simulation increment (2026-12-31)

**Implemented:** `friday2_exit_simulation.py` adds an auditable exit simulator for a frozen signal and subsequent M5 OHLC candles. It records TP1 partial realization, remaining exposure, TP2 closure, stop closure and unresolved/open horizon outcomes in an event ledger. The future-candle list must begin strictly after the signal candle timestamp and be timezone-aware, chronological, finite and OHLC-consistent.

**Ambiguity rule:** If a candle touches the stop and one or more profit targets, the stop is processed first. If TP1 and TP2 are both reached without a stop touch, TP1 is booked first and TP2 closes the remainder. An open horizon is not forcibly liquidated; any already-realized TP1 fraction remains reported separately from the open remainder.

**Tests:** Dedicated tests cover BUY/SELL TP2, TP1-then-stop, same-candle stop-first ambiguity, open horizon, strict post-signal chronology, malformed levels/timestamps/OHLC and explicit non-broker execution labeling. CI compiles the new module and runs the full test suite.

**Boundary:** Outcomes are idealized gross R diagnostics only. The simulator does not model gap-through stop fills, intrabar ordering beyond the conservative rule, spread, ASK/BID conversion, commission, swaps, slippage, broker execution or position sizing. No historical archive has yet been run through this module, and no performance or live-trading claim follows.


## 14. Exit simulation wired into integrated replay (2026-12-31)

**Implemented (diagnostic only):** `run_integrated_replay()` now freezes each gate-eligible selected signal and evaluates only M5 candles whose starts are at or after that decision's M5 close. The exit simulator is called once per unique selected signal ID; blocked decisions do not receive an exit path. Each decision carries its own exit outcome, and the replay summary separates closed, open and unavailable outcomes.

**Reporting boundary:** The aggregate is gross realized R from the idealized OHLC path only. The 50% TP1 partial fraction is an explicit research default marked NOT_ATTESTED, not a production setting. BID/ASK conversion, spread, commissions, swaps, slippage, gaps and broker fills remain unavailable. This integration must not be interpreted as broker-executable performance or live approval.

**Tests added:** An end-to-end runner fixture confirms future bars begin after the signal close and that a TP1/TP2 path is counted once; a blocked decision is confirmed not to trigger exit simulation. Full CI is required before this increment is verified.


## 15. Gap-aware exit replay (2026-12-31)

**Implemented:** The exit simulator now requires contiguous five-minute bars beginning immediately after the frozen signal candle. If the first expected bar or any later M5 interval is missing, the outcome becomes `UNAVAILABLE`, not `OPEN` or a fabricated stop/target result. The report includes the exact gap endpoints and elapsed minutes. If TP1 was already reached before a gap, its realized diagnostic R and remaining exposure are preserved, while the final path remains unresolved.

**Fail-closed rationale:** The archive loader reports gaps but does not have an attested provider/broker session calendar. The simulator therefore cannot distinguish a valid weekend/daily closure from missing historical data. Rather than infer closures, it blocks the final exit-path classification at the first gap. This conservative policy may mark legitimate market closures unavailable until a calendar is independently attested.

**Tests added:** A gap immediately after the signal returns UNAVAILABLE; a gap after TP1 preserves the partial realization but does not invent a final outcome. Full CI verification is required.


## 16. Fixed-parameter quarterly holdout diagnostics — 2026-12-31

Added an optional quarterly diagnostic alongside the annual baseline backtest. The runner divides the requested year into Q1, Q2, Q3 and Q4. Each fold includes pre-window M5 warm-up candles and evaluates signals only inside its own quarter. Future M5 bars remain available to the exit simulator after a signal is frozen, while detector histories remain strictly as-of and the decision window ends at the quarter boundary. Returned signals outside the fold are rejected. Parameters remain fixed; there is no in-sample tuning or threshold selection.

The report includes each fold's candidate/tested/closed/open counts, win rate, expectancy, total R, drawdown, sample-size assessment and the existing hypothetical cost grid. Each fold resets its simulated non-overlap position lock rather than carrying open-position state across quarters; quarterly counts therefore are not additive and need not reconcile exactly with the annual continuous run. This is a chronology/leakage diagnostic, not proof of strategy robustness. The four folds use the same historical dataset and strategy parameters; no independent provider/broker evidence is added.

**Verification:** Tests cover Q1–Q4 boundaries, warm-up history, decision-window exclusion, post-window exit candles, out-of-window signal rejection and invalid years. Core CI passed 269 tests on commit `f51c1be8dfa66f5ae23a684ec739f986b0c19ca3`. The corrected real-data quarterly report is pending the historical workflow run.

**Safety boundary:** BID-only Dukascopy bars, unverified costs, unavailable historical session/news snapshots and unattested thresholds remain blockers. All outputs remain research diagnostics; `live_trading_approved=false`.


## 17. Replay timeline performance safeguard — 2026-12-31

The historical timeline now validates each timeframe once and reuses its strictly chronological UTC timestamp index for binary-search as-of slicing at every M5 decision. This avoids revalidating the entire annual archive on every decision while preserving the same full-candle-close cutoff. Future bars remain unavailable to detector histories; they are only passed to the separate exit evaluator after a signal is frozen.

A regression test confirms one validation pass per supplied timeframe across a complete timeline. Core CI passed **270 tests** on commit `901349acc2ae9810a134f52d7bbca6b7a2abb475` (push and PR). This is a replay-harness performance optimization, not a strategy or execution change. Actual bounded integrated replay runtime and artifact verification remain pending.


## 18. Live-fetch-sized integrated replay history

The checked-in read-only fetch adapter requests up to 180 M5, 180 M15, 120 H1 and 120 H4 provider rows. The integrated replay engine caps already-as-of detector inputs to those operational limits, and the timeline supports the same explicit per-timeframe caps to avoid copying the entire growing historical prefix at every M5 decision. This is input-size parity with the live fetch configuration, not an attested strategy lookback or a calibrated threshold. Because historical archives contain closed candles, exact counts may be below the provider's requested raw-row maximum.

Tests cover cap application, invalid cap maps and the engine's as-of input windows. Core CI passed **274 tests** on commit `3cf641c77d26012ae3adb89042ca7385abbd3842` (push and PR). The real integrated diagnostic workflow is still pending; no performance or live-readiness claim follows.


## 19. Verified 2026 archive and integrated diagnostic — run 52947018833

The historical workflow completed successfully and uploaded the four-timeframe XAUUSD BID archive, baseline report, quarterly stress report and integrated diagnostic. Coverage: M5 87,586; M15 29,196; H1 8,663; H4 2,169. The requested interval was 2026-01-01 through 2027-01-01 exclusive; the final M5 candle is 2026-12-31 10:15 UTC, so the final calendar day is partial. Session/holiday interpretation is NOT_ASSESSED.

Annual baseline: 551 candidates, 547 closed, 40.77% wins, gross expectancy +0.0447R, max drawdown 33.4292R. Hypothetical 0.20-point cost reduces expectancy to -0.0055R. The quarterly holdouts show Q1 +0.0812R, Q2 +0.1896R, Q3 +0.0065R and Q4 -0.0544R gross; at the same assumed cost they are +0.0423R, +0.1415R, -0.0436R and -0.1140R respectively. Folds reset position-lock state and must not be summed as a continuous portfolio; Q4 is partial.

The actual integrated engines ran four one-day samples (287/288 decisions each). Eligible decisions were zero in all windows because historical session/news evidence was unavailable; global risk was UNAVAILABLE throughout. No exit signals or execution simulation were produced. This confirms fail-closed wiring, not strategy profitability.

The uploaded artifact is `friday2-xauusd-backtest-52947018833` (14-day retention). Broker costs/fills, session calendar, historical news, threshold attestation and full-year complete Q4 data remain unavailable. Live trading remains blocked.
