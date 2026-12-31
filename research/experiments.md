# Model experiments log

Every idea tested against the walk-forward backtest (recency 4, seasons 2016+; logistic until 2026-12-17, the logistic + boosted-tree blend since), so nothing is retested by accident.
Metric: log loss (lower is better). Ship only if it improves and the change makes sense.

| Date | Idea | Result (log loss) | Decision |
|---|---|---|---|
| 2026-12-03 | Advanced metrics: end-zone targets, snap share, team/opp red zone, EPA | 0.47802 -> 0.47784 | shipped |
| 2026-12-03 | Teammates out (vacated usage, availability-based) | 0.47784 -> 0.47733 | shipped |
| 2026-12-03 | Calibration layer (Platt on walk-forward) | no gain | rejected |
| 2026-12-03 | Weather (rain/snow/wind/cold from pbp + NWS forecast), receiving-only effects | 0.47729 -> 0.47725 | shipped |
| 2026-12-03 | QB rushing terms (qbRush, qbGoal, qbCarries, qbLogX, qbImplied) | 0.47725 -> 0.47667 | shipped |
| 2026-12-04 | Player's own Questionable/Doubtful tag | 0.47667 -> 0.47670 | rejected (already priced right) |
| 2026-12-04 | Height/weight (x red-zone share, x goal-line carries) | 0.47667 -> 0.47664 | rejected (noise) |
| 2026-12-04 | Draft capital | 0.47667 -> 0.47672 | rejected |
| 2026-12-04 | Richer per-play xTD (air yards, down, goal-to-go) | 0.47667 -> 0.47665 | rejected (noise) |
| 2026-12-05 | Red-zone defense by position (red opps allowed + TD rate per red opp, by position) | 2016-26: 0.47667 -> 0.47668; 2026 only: 0.46972 -> 0.46950 (3,093 rows, within noise) | rejected |
| 2026-12-05 | Starting QB out (qbOut = share of recent dropbacks by QBs ruled out) x receiving/rushing share; backup QB term | 0.47667 -> 0.47667 (-0.000005); starter-out games 0.43451 -> 0.43442 (4,082 rows). Old model overrated WR/TE with a backup by ~1.6/2.7 pts, new one underrates WRs ~0.9 pt | rejected (Vegas line already prices most of it) |
| 2026-12-04 | 10,000 vs 5,000 simulations | sim noise only (~0.1 pt) | rejected |
| 2026-12-10 | Long-run form (halflife 16 share of team xTD, log xTD, TDs) added to halflife 4 | 0.47657 -> 0.47660; 2026 only: 0.47077 -> 0.47077 | rejected |
| 2026-12-15 | Top plays bar 20% -> 25% chance (betting rule, not a model change). Replays with estimated FanDuel prices favoured 25% in every setting (2025: ROI ~+25-44% vs +4-17%; 2026 wk1-12 likewise); real wk13-14 prices: 25% bar 20 bets +$555 vs 20% bar 39 bets -$45; model underrated 25%+ players by 2-4.5 pts in 2023-26. Against: 25%+ logged plays beat close only 5 of 23. | n/a (bet selection) | shipped at user's request; 20-25% plays paper-tracked in track.json `paper` to verify |
| 2026-12-17 | Boosted trees with monotone constraints, alone and averaged 50/50 with logistic | alone 0.47659 -> 0.47793; average 0.47659 -> 0.47627 (2026: 0.47147 -> 0.47114) | alone rejected; average proposed (see proposals.md) |
| 2026-12-17 | Blend: 50/50 average of logistic and monotone boosted trees (review) | 0.47659 -> 0.47627 (2026: 0.47147 -> 0.47114), re-run confirmed, 7 of 11 seasons better | shipped, reviewed by Opus |
| 2026-12-17 | Props: boosted trees on each prop line, averaged 50/50 with the simulator (81,686 lines, 2025-26) | 0.43920 -> 0.43863, but rushing yards worse in both seasons and no gain once recalibrated (0.43829 vs 0.43803) | rejected |
| 2026-12-17 | Props: calibrate percentages on every season since 2022 instead of 2024 only (walk-forward on 2025-26) | 0.43920 -> 0.43803; better for all three props in both seasons; 25-75% lines 3.1 -> 1.6 pts too high | shipped, user approved |
| 2026-12-24 | Receiver-with-this-QB xTD share split (WR/TE, shrunk n/(n+4)) | 0.47642 -> 0.47639 (2026: 0.47335 -> 0.47328), 6 of 11 seasons | rejected (below 0.0001) |
| 2026-12-31 | Model + market blend on 4 graded weeks (1,339 rows) | log loss: model 0.4202, 25% model blend 0.4078, market 0.4064; no blend betting rule beats noise | rejected as betting rule (no edge); recheck at season's end |

## Ideas queue
- Baseline is now the blend (log loss 0.47627): test new ideas with `{"kind": "blend", "halflife": 4}`, not logistic alone. Recheck the blend at season's end; if 2026 turns worse than logistic, go back.
- Bet timing (needs ~4 graded weeks in data/price_archive.json): for Top plays and all flagged edges, compare FanDuel's opening price (`open`, Tuesday) with the last pre-kickoff price (`fd`). If flagged players' prices usually shorten, the advice is bet early (Tue/Fri); if they drift, wait for Sunday. Report the average move in implied points and the share that shortened, by day flagged. Ship as a note on Top plays ("bet early"/"wait").
- Stale-line test (needs ~4 graded weeks): FanDuel is "stale" when its implied chance sits below every other book (`range` min) by 1+ pt. Compare scoring rate vs market, CLV and ROI for stale vs non-stale edges. If stale edges beat the rest with n >= 150, add a "Stale line" tag and rank boost on the board.
- Model + market blend: tested 2026-12-31 (see table); recheck only at season's end
- "Most bet on" test: do popular players (shortest FanDuel price in the game, FanDuel shading above other books, price shortening open->close) score less than their price says? Run `python -m research.popularity` (writes research/popularity.csv, grows weekly). Needs ~4 graded weeks (~1,000 rows). If a bucket misses the market by 2+ pts with n >= 300, test shade/move/favRank as model features or a bet filter.
- Two-minute / garbage-time usage weighting
