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
