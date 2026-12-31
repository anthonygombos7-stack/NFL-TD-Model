# Model change proposals

Written by the Thursday research run; a separate review decides what ships.

## 2026-12-10: Long-run form on top of the short halflife

- Status: REJECTED (did not improve). No branch.
- What and why: added halflife-16 share of team xTD (x Vegas implied), log xTD and TDs next to the halflife-4 versions, so a steady role could count alongside recent form.
- Command: `python -m research.longrun_test` (walk-forward, logistic, halflife 4, seasons 2016+, on features built 2026-12-10)
- Log loss: 0.47657 -> 0.47660 (2016-25: 0.47697 -> 0.47700; 2026: 0.47077 -> 0.47077)
- Brier: 0.15305 -> 0.15307
- Risks: none, nothing changed. (Baseline differs from model_report.json's 0.47667 because it includes newer games.)

## 2026-12-17: Average the logistic model with monotone boosted trees

- Status: SHIPPED (reviewed by Opus 2026-12-17). Own re-run matched exactly: log loss 0.47659 -> 0.47627, Brier 0.15306 -> 0.15291, 2026 0.47147 -> 0.47114, better in 7 of 11 seasons (worse in 2018, 2019, 2022, 2023). No leakage: same pre-kickoff features, trees fit only on earlier games. Resampling whole games gives a 96% chance the gain is real, so it is small but likely genuine. Simulator re-fit.
- Branch: `proposal/2026-12-17` (merged; safe to delete, the review run was not allowed to delete it)
- What changed: new `blend` version in train.py = 50/50 average of the current logistic chance and a boosted-tree (Poisson) chance in which usage, implied points and opponent TDs allowed can only raise it. `model_report.json` and `backtest.csv` on the branch already choose it (`--daily` reads the choice from there). The "why" drivers still come from the logistic half. app.js got a table label.
- Why: the two model types make different mistakes. Monotone constraints were on the ideas queue; alone they did not help.
- Command: `python -m research.ensemble_test` (on the branch; walk-forward, halflife 4, seasons 2016+, features built 2026-12-17); full retrain `python -m src.tdmodel.train`
- Log loss: 0.47659 -> 0.47627 (2016-25: 0.47698 -> 0.47665; 2026: 0.47147 -> 0.47114). With each model's own band recalibration: 0.47647 -> 0.47614 (2026: 0.47129 -> 0.47086). Better in 7 of 11 seasons.
- Brier: 0.15306 -> 0.15291
- Also tried (same run): boosted trees alone 0.47793, monotone trees alone 0.47793 (both worse), logistic + unconstrained trees 0.47629 (9 of 11 seasons, 2026 0.47139).
- Risks: small gain (0.0003); 50/50 weight not tuned, but the monotone variant was picked over the unconstrained one on a near-tie. Recalibration bands were designed for the logistic model. Refits are slower (trees fit once per week). "Why" reasons explain only half the number. Merging may conflict on model_report.json/backtest.csv; if so rerun `python -m src.tdmodel.train`. Baseline differs from 0.47667 because it includes newer games.

## 2026-12-22: Why Top plays aren't profitable yet (model vs market, weeks 13-15)

- Status: PENDING DATA, not a ship candidate. No branch. Re-run `python -m research.market_check` after week 16 grades (Tue 2026-12-29) to reach the 4 weeks the rules ask for before shipping any market-based change.
- Ran on 981 graded priced player-games (weeks 13-15, `data/price_archive.json`). Bet-all-at-FanDuel ROI is -2.6%, so FanDuel's price is the baseline to beat.
- Log loss: model 0.4378 vs no-vig market 0.4236; market better in every week (0.411/0.421/0.436 vs 0.422/0.435/0.453) and for RB, WR, TE (QB tied). Leave-one-week-out stacking gives the model ~0 weight (coefficients -0.08/-0.09/+0.12 on model, ~1.0 on market) and ties the market alone (0.4241).
- The biggest "edges" are the least reliable: model edge of 5+ pts over FanDuel won 9.0% vs the model's 15.7% claim (n=223, ROI -6%); 2-5 pts won 12.4% vs 14.8% (n=234, ROI -9%). Longshots under 10% were overrated (won 5.2% vs model 8.2%, ROI -40%). Model underrated the 40%+ group (57.9% vs 50.0%) and 20-30% group (29.9% vs 24.1%).
- Subsets that look profitable (20%+ chance with 3+ pt edge: n=72, ROI +40%; QBs +42%; WR/TE at market 30%+: +14%) are tiny and flip sign under small changes (a 25% model weight gives -25%), so treat as noise.
- Popularity ("most bet on") test, 3 weeks, 981 rows: no bucket misses the market by 2+ pts with n >= 300 (shade, line move and favourite rank all near zero correlation). Price moves from open to kickoff are efficient too (shortened 2+ pts: scored 33.9% vs market 33.5%). Stale-line test: 52 stale lines, ROI -1.5%, nothing.
- Read: one bad week is noise (week 13 was 2 wins vs 5.75 expected). Season Top plays ROI -3% on 75 bets is inside the noise, but the model has shown no edge over the market in 3 weeks, so profit cannot be promised.
- Candidate fix to test at 4+ weeks: shrink model toward the market for betting (blend chance = 0.25-0.5 model + market, require the blend to beat FanDuel), or bet only 20%+ chances where the model's underrating shows. Also fixed `research/popularity.py` (crashed on a -100 price).
- Risks: only 3 weeks; selection on 1,000 rows has ~±10 pts of ROI noise per subset.

### 2026-12-22 follow-up: the two candidate fixes, run on weeks 13-15 (`python -m research.fix_test`)

- Status: REJECTED for now (nothing statistically separable from noise); re-run after week 16 grades. No branch, rule unchanged (Top plays: 25% chance, 2-pt edge, 10-pt cap).
- Baseline (current rule, replayed on archive prices): 34 bets, ROI +3%, 90% interval -47% to +52%.
- A) Shrink toward market: results flip sign with the edge bar, so it is noise. 25% model weight: edge 1 pt, blend 20%+ gives 73 bets +21%; edge 2 pts gives 34 bets -25%. 50% weight: +5% / +23% / -6% across settings. Intervals all span zero by +-30 to 60 pts.
- B) Only 20%+ chances, model vs FanDuel: edge 2 pts gives 88 bets, ROI +26% (interval -15% to +66%); with the 10-pt cap 72 bets, +42% (-2% to +91%). Positive in weeks 14-15 (+45..+94%) but -67..-72% in week 13. Mostly comes from the model underrating 20%+ players: simply betting every 20%+ model player returns +8% (343 bets, won 36.7% vs 32.9% predicted), so the "edge" filter adds little.
- Conflict: earlier replays (2025 with estimated prices, 2026 wk 1-12) favoured the 25% bar over 20% in every setting. The 3-week sample does not overturn that.
- Next: re-run on 4 weeks (Tue 2026-12-29), then 2027 preseason; the cleaner fix is a model-side correction for the 20%+ underrating (model 20-30% band won 29.9% vs 24.1% predicted, 40%+ won 57.9% vs 50.0%), testable on the full 2016-26 backtest rather than on 1,000 priced rows.

### 2026-12-22 follow-up 2: model-side fix for under-rated 20%+ chances (full backtest)

- Status: REJECTED. No branch. Command: `python -m research.calib_test` (leave-one-season-out on data/backtest.csv, 56,738 walk-forward rows, 2016-26; each season corrected using only the other seasons).
- The gap is real but small: actual minus predicted is +0.95 pts (20-30%), +1.2 (30-40%), +2.0 (40-60%) over 11 years, positive in most seasons (20-40% band: +1.2 pts in 2026, +1.5 in 2025, +2.7 in 2024). By position (20%+ rows): QB +3.8, RB +1.8, WR +0.9, TE +0.1. The 10-20% band runs 0.8 pts high. The +6 pt gap in the 3-week priced sample was mostly noise.
- Corrections tried (log loss 0.47627 baseline): isotonic 0.47665 (worse); logit slope/intercept on all rows 0.47611; same fit on 20%+ only 0.47616 (2026: 0.47114 -> 0.47065, 6 of 11 seasons better); band shift 20%+ 0.47620.
- Against the pipeline's existing recalibration (already moves 25-40% and 60%+): current recal alone 0.47618; plus the 20%+ fit 0.47617, so the extra gain is 0.00001, below the 0.0001 bar. Existing recalibration already captures this.
- Takeaway: the model's probabilities are well calibrated on the long history; the Top plays shortfall is not a calibration bug. Profit depends on beating FanDuel's price, which the 3-week sample says the model does not yet do.

## 2026-12-24: Receiver-with-this-QB split

- Status: REJECTED (gain below the 0.0001 bar). No branch.
- What and why: WR/TE recency-weighted (halflife 8) xTD share in earlier games with this game's QB minus the same over all his games on the team, shrunk by n/(n+4), plus that x implied points. Meant to catch a receiver who does better or worse with a particular QB.
- Command: `python -m research.qbsplit_test` (walk-forward blend, halflife 4, seasons 2016+, features built 2026-12-24)
- Log loss: 0.47642 -> 0.47639 (2016-25: 0.47666 -> 0.47664; 2026: 0.47335 -> 0.47328; rows with split of 2+ pts, n=2,353: 0.52762 -> 0.52695). Better in 6 of 11 seasons.
- Brier: 0.15297 -> 0.15295
- Risks: none, nothing changed. The test even flatters the idea (played games use the QB who took most dropbacks). Baseline differs from model_report.json's 0.47627 because it includes newer games.

## 2026-12-31: Model + market blend (planned re-run on 4 graded weeks)

- Status: REJECTED as a betting rule. No branch, nothing changed.
- What and why: the re-run promised on 2026-12-22, now with weeks 13-16 (1,339 graded priced player-games). Blend chance = w x model + (1-w) x no-vig market; test whether it is more accurate and whether betting on it beats FanDuel.
- Commands: `python -m research.market_check` and `python -m research.fix_test` (price archive; the walk-forward backtest has no historical prices, so it cannot test this and its 0.47627 baseline is unchanged).
- Log loss: model 0.4202 -> 25% model blend 0.4078, market alone 0.4064, leave-one-week-out stack 0.4076. The market beat the model in all 4 weeks and at RB, WR and TE (not QB). Stacking gives the model about no weight (-0.02 to 0.17).
- Brier: model 0.1315 -> 25% blend 0.1285, market 0.1285.
- Betting: no setting is separable from noise. Current rule replayed: 50 bets, ROI -8% (90% interval -45% to +27%). Blend rules at 20%+ chance run from -52% to +1%, flipping with the edge bar. Model-only 20%+ with a 3-pt edge shows +20% (n=93), interval -17% to +65%, negative in weeks 13 and 16.
- Read: blending would make the shown chances more accurate on priced players, but by copying the market, so it creates no betting edge over FanDuel. Showing blended chances would change what the site is; not proposed. Re-check at season's end.
- Risks: none, nothing changed.
