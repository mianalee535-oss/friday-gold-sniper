# F.R.I.D.A.Y. 2.0 validation notes

**Current decision: research only. Live trading is not approved.**

## Method

- Free Dukascopy XAUUSD BID candles, M5/M15/H1.
- Walk-forward evaluation; higher-timeframe candles are admitted only after their close.
- 120 M5 candles of warm-up and 48 M5 candles (four hours) of exit look-ahead.
- Non-overlapping simulated trades; same-candle stop/target ambiguity is resolved stop-first.
- The reported samples use zero assumed spread/slippage cost. These are gross BID-side simulations, not broker-fill results.
- OPEN trades are excluded from closed-trade win rate and expectancy.

## Completed samples

| UTC window (end exclusive) | M5 / M15 / H1 candles | Candidates | Closed | Wins | Losses | Win rate | Expectancy | Total R | Max drawdown |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-07-01 to 2026-10-01 | 22,236 / 7,412 / 2,205 | 149 | 146 | 58 | 88 | 39.73% | -0.0071R | -1.0347R | 13.6377R |
| 2026-10-01 to 2026-12-31 | 21,738 / 7,246 / 2,157 | 157 | 157 | 58 | 99 | 36.94% | -0.0658R | -10.3364R | 24.3608R |

The first sample has 3 OPEN/unresolved trades. The second has none.

Across both completed samples: **303 closed trades, 116 wins, 187 losses, 38.28% win rate, -0.0375R expectancy, -11.3711R total, and 35.1716R maximum drawdown** (chronologically combined; zero assumed costs).

## Combined trigger breakdown

| Trigger | Closed trades | Win rate | Total R | Expectancy |
|---|---:|---:|---:|---:|
| BEAR_BREAK_RETEST | 105 | 41.90% | +7.8944R | +0.0752R |
| BULL_BREAK_RETEST | 91 | 41.76% | +2.3919R | +0.0263R |
| BUY_SIDE_SWEEP | 62 | 37.10% | -3.3224R | -0.0536R |
| SELL_SIDE_SWEEP | 45 | 24.44% | -18.3350R | -0.4074R |

Trigger performance differs between the two windows. This is a warning about regime instability, not enough evidence to remove a trigger or tune thresholds on these same samples.

## Assumed-cost sensitivity

The combined trades were re-evaluated with hypothetical round-trip costs deducted in XAUUSD price points. These are sensitivity assumptions, not measured broker spreads or fills.

| Assumed cost | Net expectancy |
|---:|---:|
| 0.00 points | -0.0375R |
| 0.05 points | -0.0512R |
| 0.10 points | -0.0649R |
| 0.20 points | -0.0923R |
| 0.30 points | -0.1197R |
| 0.50 points | -0.1745R |

## Limitations and next checks

- Both samples are BID-only. They do not reconstruct historical ask prices, spread variation, commissions, slippage, or broker execution.
- Zero-cost results are already negative in aggregate; realistic costs would make them worse.
- Six months of data is not enough to claim a durable edge. Additional untouched periods and broker-specific execution validation are required.
- Rule-based zones and triggers are technical candidates, not guaranteed institutional levels.
- AI chart/screenshot interpretation is not implemented in the free GitHub Actions runtime.
- No orders or WhatsApp alerts are sent by this scanner.
- The next untouched validation window is configured as 2026-04-01 to 2026-07-01. Results must be reviewed before any strategy change.

**Do not use these results as a live trading signal or performance promise.**
