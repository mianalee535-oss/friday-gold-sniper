# A.U.R.A. — Autonomous Unified Reasoning Assistant

## Identity and separation
A.U.R.A. is a new, independent trading-intelligence companion. It is not a rename, skin, fork, or upgraded interface for the existing F.R.I.D.A.Y. Radar. It must not import that radar's detector implementation or inherit its verdicts as truth. The two systems may later compare findings through a documented neutral interface.

AURA's intended interaction style is a natural, concise, conversational assistant: it explains what it sees, what changed, what evidence supports each hypothesis, what would invalidate it, and why it is waiting. A voice/personality interface is a later product layer; it is not implemented by this research core.

## Verification semantics
`VERIFIED` means the supplied payload passed AURA's implemented schema, chronology, consistency, freshness and metadata checks. It does **not** authenticate the external provider, prove feed completeness, or establish that the source is institutionally authoritative. Provider identity, coverage and reliability require separate evidence.

## Mission
Observe a defined market universe continuously when valid data is available. Build multi-timeframe context, detect developing conditions, evaluate bullish and bearish scenarios, identify trap/risk conditions, and produce explainable research candidates only when evidence is sufficient. Do not promise prediction or treat a market move as inevitable.

## Intelligence layers
1. **Data integrity** — instrument identity, timestamp semantics, candle finality, chronology, duplicates, OHLC consistency, price side, volume provenance and staleness. An explicit configurable maximum inter-candle gap check is available; it must be set according to the instrument's trading calendar because legitimate session/weekend closures vary. Archive completeness and external feed-health verification remain pending.
2. **Context memory** — session, volatility regime, trend/range state, higher-timeframe structure, mapped levels and event history, all timestamped and versioned.
3. **Independent detectors** — market structure, liquidity interaction, Wyckoff hypotheses, auction/value-area behaviour, momentum/displacement, compression, volatility expansion, failed breakouts/traps, session effects, and news risk.
4. **Evidence arbitration** — compare independent detector families, deduplicate correlated evidence, expose disagreement, and preserve uncertainty.
5. **Scenario engine** — bullish and bearish paths, trigger conditions, invalidation, target zones, timing constraints, and alternative explanations.
6. **Signal research** — separate early/aggressive and confirmed models; track no-fill, missed moves, MFE/MAE, costs and execution assumptions independently.
7. **Natural assistant interface** — explain decisions in plain language and answer questions about current market state. Voice is optional and separate.
8. **Learning and audit** — immutable inputs, reproducible decisions, calibration, regime-aware out-of-sample tests, error/missed-opportunity reviews.

## Evidence rules
- A detector finding must identify its family, source, timestamp and observable evidence.
- Repeated signals from one family do not count as independent confirmation. Findings sharing the same evidence-origin `source_id` also cannot count as independent confirmation; adapters must use source IDs that identify the actual evidence origin, not merely a detector run.
- Conflicting verified directional evidence produces CONFLICT / NO_TRADE.
- Missing or stale critical data fails closed.
- OHLC candles alone do not prove hidden institutional orders or true order flow.
- No fabricated probabilities. Confidence is withheld until calibrated on out-of-sample data.
- Every research signal records the data snapshot, detector versions, scenario, entry hypothesis, invalidation, risk, and reason for abstention where relevant.

## Signal states
- UNAVAILABLE: required evidence is malformed or missing.
- NO_TRADE: evidence is insufficient or no valid setup exists.
- CONFLICT: independent verified evidence disagrees.
- RESEARCH_CANDIDATE: a directional hypothesis has sufficient research evidence, but it is not an actionable/live instruction.
- ACTIONABLE: reserved for a future release only after separately approved execution, risk, session, news, broker and forward-validation gates. Not implemented.

## Research and release gates
AURA starts research-only. A candidate must be evaluated with causal/no-lookahead replay, month-by-month and regime-aware out-of-sample validation, realistic spread, slippage, commission, swap, partial-fill and rejection modelling where data exists. A minimum sample is not proof. The system must publish losing cases, missed moves, no-fills, drawdown, expectancy uncertainty and data limitations.

## Initial implementation
aura_reasoning.py is the first independent evidence-arbitration slice. It consumes structured findings from future detector modules and returns transparent research verdicts. It does not scan charts, fetch market data, generate calibrated probabilities, connect to a broker, or issue actionable signals. These capabilities must be built and validated as separate increments.


## Implemented research slices (not production-ready)
- `aura_reasoning.py`: independent-family evidence arbitration. It returns research-only hypotheses, conflict, no-trade, or unavailable; even fully verified gate labels do not unlock actionability.
- `aura_market_data.py`: closed-candle timestamp, interval, OHLC, chronology, duplicate, price-side and volume-provenance validation. It does not establish archive completeness or feed authenticity.
- `aura_context.py`: causal EMA/ATR context, descriptive trend/volatility/structure and compression fields for each supplied timeframe. It does not resample timeframes or infer missing candles.
- `aura_structure.py`: prior-range break and wick-sweep/reclaim observations. These are OHLC hypotheses only, not proof of actual stop runs or order-book liquidity.
- `aura_wyckoff.py`: conservative Spring, Upthrust, Sign of Strength and Sign of Weakness OHLC hypotheses against prior-only ranges. These labels do not prove accumulation, distribution, institutional activity or future direction.
- `aura_momentum.py`: latest-closed-bar directional displacement and range-expansion observer, with configurable ATR/body thresholds and causal prior-only baselines. It is a price-only observation, not order flow.\n- `aura_auction.py`: provenance-aware interaction with externally supplied value-area/POC profiles; classifies acceptance, testing, rejection and inside-value states. It does not compute a volume profile or infer hidden orders.
- `aura_adapters.py`: conservative momentum and auction-profile adapters into the reasoning core; no-event remains observed/neutral and unavailable input stays unavailable.
- `aura_reasoning.py` additionally rejects apparent multi-family confirmation when the findings share a single evidence-origin ID.
- `aura_ledger.py`: deterministic SHA-256 hash-chained research-record builder and verifier, with strict schema, chronology, unique event IDs, finite JSON snapshot checks, and no ACTIONABLE state.
- `aura_ledger_store.py`: atomic JSONL file persistence and full-chain verification before append; corruption blocks further writes. It is explicitly single-writer.
- `aura_research_recorder.py`: records only explicitly non-actionable AURA verdicts with detector-version metadata and a caller-supplied market snapshot. It does not invent provenance or connect an automatic scanner.\n- `aura_replay_recorder.py`: batch-records all causal replay observations atomically; duplicate replays and malformed batches are refused without partial writes.
- `aura_session.py`: validates caller-supplied provenance-tagged session schedules, timezone conversion, freshness, holidays and session overlaps. It does not fetch or authenticate calendars; missing or stale schedules fail closed.
- `aura_news.py`: validates caller-supplied provenance-tagged event feeds and configurable impact-based blackout windows. It does not fetch news or infer coverage; missing, stale, malformed or unverified feeds fail closed.
- `aura_gate_adapter.py`: converts market-data, session, news and execution report states into critical gate labels; closed sessions and active news blackouts become BLOCKED, while missing execution evidence remains UNAVAILABLE.
- `aura_pipeline.py`: caller-driven end-to-end research cycle combining supplied findings, gate reports, evidence arbitration and optional durable ledger recording. It has no live feed, scheduler, or broker capability and always returns non-actionable research output.
- `aura_replay.py`: sequential historical OHLC observation replay, rebuilding each decision from its own closed-candle prefix using bounded trailing windows for linear-time processing. Same-origin detectors cannot manufacture independent confirmation; no trades, PnL, costs or probabilities are calculated.
- `aura_csv.py`: strict historical OHLC CSV ingestion with explicit instrument, interval, price side, timezone-aware timestamps and volume provenance; every parsed row passes the market-data integrity gate.\n- `aura_duka_csv.py`: converts Dukascopy public historical CSV exports from UTC Unix milliseconds, preserving explicit BID/ASK side and refusing undeclared volume provenance.
- `aura_cli.py` and `AURA_QUICKSTART.md`: local command-line CSV import and causal observation replay, with optional atomic replay-ledger recording, JSON summary output and no paid services.
- `aura-dashboard/`: responsive static research workspace shell with explicit unavailable gates and no external runtime dependencies. It is not deployed and does not run the Python engine.
- Automated tests cover data integrity, detector behaviour, causality, evidence independence, session/news gates, ledger integrity and persistence, replay, CSV/CLI, and dashboard safety. The latest verified AURA CI run passed 187 tests, and the dashboard JavaScript syntax check passed.

## Explicitly not implemented yet
No live or scheduled market feed, continuous radar-zone monitoring, live news/session providers or external schedule authentication, bid/ask execution model, authenticated volume-profile/order-book feed, calibrated probability model, trade-signal delivery, automatic live scanner-to-ledger/replay integration, broker integration, voice assistant, or hosted live dashboard is connected; only an undeployed static interface shell exists. Wyckoff and auction modules are narrow OHLC/profile interaction observers, not complete Wyckoff methodology or a live auction feed. Cloudflare hosting is deferred until a tested dashboard bundle exists.


## Bounded batch scanner

`aura_scanner.py` adds a caller-driven finite batch interface over already
prepared research-cycle inputs. It does not fetch a provider feed, schedule
itself, or run continuously. It refuses malformed timestamps and duplicate
cycle identities, checks the existing hash-chained ledger before a batch,
continues past an individually malformed cycle, and returns per-cycle
research-only outcomes. A corrupt existing ledger refuses the entire batch.
Ledger appends are atomic per cycle, not an all-or-nothing transaction across
the whole batch. No live/actionable state is emitted.
