# A.U.R.A. — Autonomous Unified Reasoning Assistant

## Identity and separation

AURA is an independent market-intelligence research system. It is not a rename, skin, fork, or upgraded interface for F.R.I.D.A.Y. Radar. It must not import that radar's detector implementation or inherit its verdicts as truth. The systems may compare findings only through a documented neutral interface.

AURA's intended interaction style is a concise conversational assistant that explains observations, evidence, invalidation conditions, uncertainty, and reasons for waiting. A voice/personality interface is a later product layer and is not implemented by the research core.

## Mission

Observe a defined market universe when valid data is supplied; build multi-timeframe context; detect developing conditions; evaluate bullish and bearish scenarios; identify risk and trap hypotheses; and produce explainable research candidates only when evidence is sufficient. AURA must not promise prediction or treat a market move as inevitable.

## Verification semantics

`VERIFIED` means a supplied payload passed the implemented schema, chronology, consistency, freshness, and metadata checks. It does not authenticate the external provider, prove feed completeness, or establish institutional authority. Provider identity, coverage, and reliability require separate evidence.

## Intelligence layers

1. **Data integrity** — instrument identity, timestamp semantics, candle finality, chronology, duplicates, OHLC consistency, price side, volume provenance, staleness, and an optional instrument-configured maximum inter-candle gap. No universal gap threshold is assumed because trading calendars differ.
2. **Context memory** — supplied timeframe context, volatility, trend/range state, structure, mapped levels, and event history, all timestamped and versioned.
3. **Independent detectors** — price structure, wick-sweep/reclaim hypotheses, Wyckoff-style events, momentum/displacement, and interaction with externally supplied auction/value-area profiles.
4. **Evidence arbitration** — compare independent detector families, deduplicate correlated evidence, expose disagreement, and preserve uncertainty.
5. **Scenario engine** — conditional bullish and bearish paths, triggers, invalidation, and reference target zones.
6. **Signal research** — separate early/aggressive and confirmed models in future research; track no-fills, missed moves, MFE/MAE, costs, and execution assumptions independently.
7. **Natural assistant interface** — explain decisions in plain language and answer questions about market state. Voice is optional and separate.
8. **Learning and audit** — immutable inputs, reproducible decisions, calibration, regime-aware out-of-sample tests, and error/missed-opportunity reviews.

## Evidence rules

- Every detector finding must identify its family, source/evidence origin, timestamp, and observable evidence.
- Repeated signals from one family do not count as independent confirmation. Findings sharing the same evidence-origin `source_id` also cannot count as independent confirmation.
- Conflicting verified directional evidence produces `CONFLICT / NO_TRADE`.
- Missing or stale critical data fails closed.
- OHLC candles alone do not prove hidden institutional orders, resting liquidity, or actual order flow.
- No fabricated probabilities. Confidence is withheld until calibrated on out-of-sample data.
- Research records preserve the data snapshot, detector versions, scenario, and reasons for abstention where relevant.

## Signal states

- `UNAVAILABLE`: required evidence is malformed or missing.
- `NO_TRADE`: evidence is insufficient or no valid setup exists.
- `CONFLICT`: independent verified evidence disagrees.
- `RESEARCH_CANDIDATE`: a directional research hypothesis has sufficient evidence but is not an actionable/live instruction.
- `ACTIONABLE`: reserved for a future release after separately approved execution, risk, session, news, broker, and forward-validation gates. Not implemented.

## Implemented research slices

These modules are research components, not production/live integrations:

- `aura_reasoning.py`: independent-family evidence arbitration; returns research-only hypotheses, conflict, no-trade, or unavailable.
- `aura_market_data.py`: closed-candle, interval, OHLC, chronology, duplicate, price-side, volume-provenance, and optional maximum-gap validation.
- `aura_context.py`: causal EMA/ATR trend, volatility, structure, and compression context for each supplied timeframe. It does not implicitly resample timeframes.
- `aura_regime.py`: causal market-regime classification (trending up/down, ranging, compression, transition, mixed) plus volatility state and multi-timeframe conflict reporting. Uses only supplied closed-candle archives; thresholds are transparent research heuristics, not calibrated probabilities.
- `aura_structure.py`: prior-range break and wick-sweep/reclaim observations. These are OHLC hypotheses, not proof of actual stop runs or order-book liquidity.
- `aura_wyckoff.py`: Spring, Upthrust, Sign of Strength, and Sign of Weakness hypotheses against prior-only ranges. These labels do not prove accumulation, distribution, institutional activity, or future direction.
- `aura_momentum.py`: closed-bar directional displacement and range expansion with causal prior-only baselines; price-only, not order flow.
- `aura_auction.py`: provenance-aware interaction with externally supplied value-area/POC profiles. It does not calculate a live volume profile or infer hidden orders.
- `aura_adapters.py`: conservative momentum and auction-profile adapters into the reasoning core.
- `aura_session.py` and `aura_news.py`: validators for caller-supplied, provenance-tagged schedules and event feeds. They do not fetch or authenticate external providers; missing, stale, malformed, or unverified inputs fail closed.
- `aura_gate_adapter.py`: converts supplied market-data, session, news, and execution reports into critical gate states.
- `aura_pipeline.py`: caller-driven research-cycle orchestration over supplied findings and gate reports, with optional durable ledger recording. It always returns non-actionable research output.
- `aura_ledger.py` and `aura_ledger_store.py`: deterministic hash-chained research records, verification, and atomic JSONL persistence. The file store is single-writer; corruption blocks append.
- `aura_research_recorder.py`: records explicitly non-actionable verdicts with caller-supplied provenance and market snapshots.
- `aura_replay.py`: sequential causal OHLC observation replay. Each decision is rebuilt from its closed-candle prefix; this is not a trade/PnL backtest.
- `aura_replay_recorder.py`: atomic batch recording of causal replay observations; malformed or duplicate batches are refused.
- `aura_scanner.py`: bounded, finite, caller-supplied batch scanner. It can write each evaluated cycle to the research ledger, rejects duplicates, and refuses a corrupt existing ledger. Appends are atomic per cycle, not all-or-nothing across the batch.
- `aura_csv.py` and `aura_duka_csv.py`: strict historical CSV ingestion, including explicit Dukascopy UTC millisecond timestamps and BID/ASK side; undeclared volume provenance is not invented.
- `aura_cli.py` and `AURA_QUICKSTART.md`: local CSV import and causal observation replay, optional gap guard, and optional replay-ledger output.
- `aura-dashboard/`: responsive static offline research workspace with local replay/ledger import. It is not deployed and does not run the Python engine.
- `.github/workflows/aura-tests.yml`: dedicated Python and dashboard syntax/import test workflow.

## Latest recorded verification

Historical counts above are superseded by the latest workflow run attached to the current development head. Always verify the exact commit's Actions result before treating a change as complete.

## Explicitly not implemented / remaining

- No independent live market-data provider connection, polling, feed heartbeat, gap recovery, or provider failover.
- No continuous scheduler or autonomous always-on scanner. The current scanner processes only finite batches supplied by a caller.
- No authenticated external news or trading-session provider; current modules validate supplied reports only.
- No live bid/ask execution model or verified broker spread, slippage, commission, swap, fill, rejection, and financing model.
- No live order-book/depth feed or internally calculated, provider-verified volume profile.
- No calibrated probability model, complete strategy backtest with realistic fills/costs, or regime-aware out-of-sample performance evidence. The regime classifier is a deterministic research heuristic and has not yet been validated for predictive value or tuned on out-of-sample data.
- No actionable/live signal state, broker integration, trade execution, notification delivery, voice assistant, or hosted dashboard.
- No automatic live-feed-to-scanner-to-ledger integration. The current pipeline/scanner are caller-driven research tools.
- Cloudflare hosting remains deferred until a tested dashboard bundle and deployment checks are ready.

## Research and release gates

AURA remains research-only. Future strategy validation must be causal/no-lookahead, month-by-month and regime-aware, and out-of-sample. It must model spread, slippage, commission, swap, partial fills, and rejection behaviour when reliable data exists. Reports must include losing cases, missed moves, no-fills, drawdown, uncertainty, and data limitations. A minimum sample is not proof. No live/actionable promotion is permitted until all critical data, session, news, execution, risk, broker, forward-validation, and explicit approval gates are independently satisfied.
