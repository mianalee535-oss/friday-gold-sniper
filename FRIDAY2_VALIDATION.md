# F.R.I.D.A.Y. 2.0 validation notes

**Current decision: research only. Live trading is not approved.**

## Method

- Free Dukascopy XAUUSD BID candles, M5/M15/H1.
- Walk-forward evaluation; higher-timeframe candles are admitted only after their close.
- 120 M5 candles of warm-up and 48 M5 candles (four hours) of exit look-ahead.
- Non-overlapping simulated trades; same-candle stop/target ambiguity is resolved stop-first.
- All completed samples use zero assumed spread/slippage cost. These are gross BID-side simulations, not broker-fill results.
- OPEN trades are excluded from closed-trade win rate and expectancy.

## Completed samples

| UTC window (end exclusive) | M5 / M15 / H1 candles | Candidates | Closed | Wins | Losses | Win rate | Expectancy | Total R | Max drawdown | Actions run |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-04-01 to 2026-07-01 | 21,660 / 7,220 / 2,184 | 138 | 138 | 62 | 76 | 44.93% | +0.1757R | +24.2400R | 8.7423R | `52895388777` |
| 2026-07-01 to 2026-10-01 | 22,236 / 7,412 / 2,205 | 149 | 146 | 58 | 88 | 39.73% | -0.0071R | -1.0347R | 13.6377R | `52895155542` |
| 2026-10-01 to 2026-12-31 | 21,738 / 7,246 / 2,157 | 157 | 157 | 58 | 99 | 36.94% | -0.0658R | -10.3364R | 24.3608R | `52895013228` |

The July-September sample has 3 OPEN/unresolved trades. The other samples have none.

Across all three samples: **441 closed trades, 178 wins, 263 losses, 40.36% win rate, +0.0292R expectancy, +12.8689R total, and 35.1716R maximum drawdown** (chronologically combined; zero assumed costs).

The positive aggregate is driven by April-June. The two later samples are negative. This is not evidence of a stable edge; performance weakened materially in the more recent periods.

## Combined trigger breakdown

| Trigger | Closed trades | Win rate | Total R | Expectancy |
|---|---:|---:|---:|---:|
| BEAR_BREAK_RETEST | 157 | 43.31% | +20.1897R | +0.1286R |
| BULL_BREAK_RETEST | 133 | 41.35% | +5.2989R | +0.0398R |
| BUY_SIDE_SWEEP | 89 | 39.33% | -0.4820R | -0.0054R |
| SELL_SIDE_SWEEP | 62 | 32.26% | -12.1377R | -0.1958R |

Trigger performance also changes by period. This is a warning about regime instability, not enough evidence to remove a trigger or tune thresholds on these same samples.

## Assumed-cost sensitivity

The combined trades were re-evaluated with hypothetical round-trip costs deducted in XAUUSD price points. These are sensitivity assumptions, not measured broker spreads or fills.

| Assumed cost | Net expectancy |
|---:|---:|
| 0.00 points | +0.0292R |
| 0.05 points | +0.0160R |
| 0.10 points | +0.0028R |
| 0.20 points | -0.0236R |
| 0.30 points | -0.0501R |
| 0.50 points | -0.1029R |

The apparent aggregate edge is extremely thin: an assumed 0.10-point round-trip cost nearly erases it, and 0.20 points makes expectancy negative. Actual broker costs have not been measured.

## Limitations and next checks

- All samples are BID-only. They do not reconstruct historical ask prices, spread variation, commissions, slippage, or broker execution.
- The combined positive expectancy is not robust across time; two of the three individual samples are negative.
- Nine months of data is not enough to claim a durable edge. Another untouched period and broker-specific execution validation are required.
- Rule-based zones and triggers are technical candidates, not guaranteed institutional levels.
- AI chart/screenshot interpretation is not implemented in the free GitHub Actions runtime.
- No orders or WhatsApp alerts are sent by this scanner.
- The next untouched validation window is configured as 2026-01-01 to 2026-04-01. Results must be reviewed before any strategy change.

**Do not use these results as a live trading signal or performance promise.**
