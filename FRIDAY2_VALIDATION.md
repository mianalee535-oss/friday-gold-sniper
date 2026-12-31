# F.R.I.D.A.Y. 2.0 validation notes

**Current decision: research only. Live trading is not approved.**

## Method

- Free Dukascopy XAUUSD BID candles, M5/M15/H1.
- Walk-forward evaluation; higher-timeframe candles are admitted only after their close.
- 120 M5 candles of warm-up and 48 M5 candles (four hours) of exit look-ahead.
- Non-overlapping simulated trades; same-candle stop/target ambiguity is resolved stop-first.
- All completed samples use zero assumed spread/slippage cost. These are gross BID-side simulations, not broker-fill results. The backtest report now also emits an automatic six-point cost-sensitivity grid (0.00, 0.05, 0.10, 0.20, 0.30 and 0.50 XAUUSD points), recalculated from each trade's gross R and actual simulated stop distance.
- OPEN trades are excluded from closed-trade win rate and expectancy.

## Completed samples

| UTC window (end exclusive) | M5 / M15 / H1 candles | Candidates | Closed | Wins | Losses | Win rate | Expectancy | Total R | Max drawdown | Actions run |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-01-01 to 2026-04-01 | 21,828 / 7,276 / 2,108 | 101 | 100 | 41 | 59 | 41.00% | +0.0812R | +8.1190R | 8.3410R | `52895592890` |
| 2026-04-01 to 2026-07-01 | 21,660 / 7,220 / 2,184 | 138 | 138 | 62 | 76 | 44.93% | +0.1757R | +24.2400R | 8.7423R | `52895388777` |
| 2026-07-01 to 2026-10-01 | 22,236 / 7,412 / 2,205 | 149 | 146 | 58 | 88 | 39.73% | -0.0071R | -1.0347R | 13.6377R | `52895155542` |
| 2026-10-01 to 2026-12-31 | 21,738 / 7,246 / 2,157 | 157 | 157 | 58 | 99 | 36.94% | -0.0658R | -10.3364R | 24.3608R | `52895013228` |

January-March has 1 OPEN/unresolved trade; July-September has 3. The other samples have none.

Across all four samples: **541 closed trades, 219 wins, 322 losses, 40.48% win rate, +0.0388R expectancy, +20.9879R total, and 35.1716R maximum drawdown** (chronologically combined; zero assumed costs). Four OPEN trades are excluded.

The two earlier quarters were positive; July-September was close to flat and October-December was negative. The aggregate is positive but the edge is thin and the recent deterioration is material. This is not evidence of a stable, durable edge.

## Combined trigger breakdown

| Trigger | Closed trades | Win rate | Total R | Expectancy |
|---|---:|---:|---:|---:|
| BEAR_BREAK_RETEST | 177 | 44.07% | +26.0916R | +0.1474R |
| BULL_BREAK_RETEST | 176 | 41.48% | +10.2813R | +0.0584R |
| BUY_SIDE_SWEEP | 103 | 39.81% | +1.9976R | +0.0194R |
| SELL_SIDE_SWEEP | 85 | 31.76% | -17.3826R | -0.2045R |

Trigger performance varies by period. This is a warning about regime instability, not enough evidence to remove a trigger or tune thresholds on these same samples.

## Assumed-cost sensitivity

The combined trades were re-evaluated with hypothetical round-trip costs deducted in XAUUSD price points. These are sensitivity assumptions, not measured broker spreads or fills.

| Assumed cost | Net expectancy |
|---:|---:|
| 0.00 points | +0.0388R |
| 0.05 points | +0.0262R |
| 0.10 points | +0.0137R |
| 0.20 points | -0.0115R |
| 0.30 points | -0.0366R |
| 0.50 points | -0.0868R |

An assumed 0.20-point round-trip cost makes the combined expectancy negative. Actual broker costs have not been measured. The automatic per-run grid is a diagnostic only; it does not estimate the broker's actual spread, commissions or slippage.

## Limitations and next checks

- All samples are BID-only. They do not reconstruct historical ask prices, spread variation, commissions, slippage, or broker execution.
- Four quarters are not enough to claim a durable edge. Recent-period deterioration and cost sensitivity require more validation.
- Rule-based zones and triggers are technical candidates, not guaranteed institutional levels.
- AI chart/screenshot interpretation is not implemented in the free GitHub Actions runtime.
- No orders or WhatsApp alerts are sent by this scanner.
- The next genuinely forward validation window is 2027-01-01 to 2027-04-01, once those candles are available.

**Do not use these results as a live trading signal or performance promise.**
