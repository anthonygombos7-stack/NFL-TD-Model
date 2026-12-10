# Model change proposals

Written by the Thursday research run; a separate review decides what ships.

## 2026-12-10: Long-run form on top of the short halflife

- Status: REJECTED (did not improve). No branch.
- What and why: added halflife-16 share of team xTD (x Vegas implied), log xTD and TDs next to the halflife-4 versions, so a steady role could count alongside recent form.
- Command: `python -m research.longrun_test` (walk-forward, logistic, halflife 4, seasons 2016+, on features built 2026-12-10)
- Log loss: 0.47657 -> 0.47660 (2016-25: 0.47697 -> 0.47700; 2026: 0.47077 -> 0.47077)
- Brier: 0.15305 -> 0.15307
- Risks: none, nothing changed. (Baseline differs from model_report.json's 0.47667 because it includes newer games.)
