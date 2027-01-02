# F.R.I.D.A.Y. Market Radar — Jarvis Command Centre Design

## Product direction
A premium, Tony-Stark-inspired market intelligence workspace. The visual language is a restrained holographic command centre, not a game HUD. Clarity, evidence and speed take priority over decoration.

## Visual system
- Canvas: near-black graphite/navy (#080d17), layered deep-blue surfaces, subtle radial illumination.
- Primary signal colour: electric cyan / ice blue for verified structure and navigation.
- Secondary: muted violet for scenario overlays; amber for warnings and unverified gates; restrained green only for verified healthy states.
- Typography: compact technical labels with generous, readable headline/body hierarchy.
- Surfaces: fine cool-blue borders, restrained glass blur, soft depth, minimal glow.
- Motion: optional slow radar sweep and short state transitions; respect reduced-motion preferences. No perpetual distracting animations.

## Main command-centre layout
1. **Top command bar** — F.R.I.D.A.Y. identity, instrument/timeframe selector, workspace navigation, explicit RESEARCH MODE status.
2. **System integrity rail** — market feed, session, news, timestamp freshness and execution boundaries. Each gate shows VERIFIED / UNAVAILABLE / STALE with source and last checked time; never green by default.
3. **Market canvas** — verified OHLC chart only, confirmed swing structure, liquidity pools, EQH/EQL, PDH/PDL, OB/FVG zones and event markers. Every layer can be toggled independently.
4. **Intelligence column** — regime, liquidity state, BOS/CHoCH, sweep/reclaim, trap hypotheses, multi-timeframe disagreement and evidence arbitration.
5. **Opportunity theatre** — bullish and bearish conditional scenarios side-by-side; aggressive and confirmed models kept distinct; no probability unless empirically calibrated.
6. **Evidence drawer** — event timestamp, exact source candles, level lifecycle, rule explanation, invalidation, data provenance and audit history.
7. **Research ledger** — replay outcomes, MFE/MAE, no-fill, costs, drawdown and holdout separation. Unknown values render as unavailable, never zero.

## Liquidity & Structure visual grammar
- Buy-side liquidity: cyan horizontal level with compact BSL tag.
- Sell-side liquidity: violet horizontal level with SSL tag.
- EQH/EQL: paired/clustered thin lines with cluster count and tolerance.
- PDH/PDL: amber dashed session levels, only when source session is present.
- BOS: solid directional marker after a closed-candle break.
- CHoCH: outlined shift marker; descriptive, not a forecast.
- Sweep/reclaim: wick marker plus close-back arrow and exact timestamp.
- OB/FVG: translucent bounded zones with formation, confirmation, mitigation and invalidation states.
- Traps: amber hypothesis badge with the precise wick/close evidence; never label intent or institutional positioning as fact.

## Responsive behaviour
- Desktop: 12-column command desk; chart gets the largest share; intelligence/evidence in a persistent right rail.
- Tablet: chart and intelligence stack; integrity rail wraps without hiding states.
- Mobile: single-column cards, sticky compact header, horizontal timeframe controls, chart first, evidence in expandable sections. No horizontal page overflow.

## Accessibility and performance
- WCAG-conscious contrast, keyboard navigation, visible focus, semantic landmarks and accessible names.
- Reduced-motion support; no information conveyed by colour alone.
- Lazy-load noncritical panels; avoid heavy chart effects and large animation libraries.
- User can export/import research artifacts locally; never silently upload private files.

## Truth and safety rules
- Research-only until each required gate is independently attested.
- No simulated prices, invented live status, fake accuracy, fake confidence or placeholder signal.
- Every insight has provenance, timeframe, closed-candle timestamp and limitations.
- Conflicting/missing/stale data is shown as UNAVAILABLE / WAIT.
- This interface is a research intelligence console, not broker execution software.

## Screenshot acceptance checklist
- Real running UI, not a static mockup.
- Real validated research artifact loaded, or an honest empty/unavailable state.
- No sample numbers presented as live market values.
- Desktop and mobile layout verified.
- Accessibility and JavaScript checks pass.
- Screenshot captured from the implemented build after CI verification.
