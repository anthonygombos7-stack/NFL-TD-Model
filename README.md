# NFL TD PowerScore

Anytime touchdown chances for every NFL skill player, built the same way as NFL PowerScore.

The model is trained on every regular and postseason game since 2012 using [nflverse](https://github.com/nflverse) play-by-play, schedules, Vegas lines, rosters and injury reports.
Each player's chance of scoring is predicted from pregame information only:

- **expected touchdowns (xTD)**: every carry and target valued by the league touchdown rate from that spot on the field (a carry from the 2 scores about half the time), recency weighted over the player's recent games
- his **share of his team's xTD** times the **touchdowns Vegas expects his team to score** (implied points from the spread and total)
- red-zone share, goal-line carries and targets (inside the 5), target share, air yards, his actual recent touchdowns
- end-zone targets (passes thrown at or past the goal line), goal-line share and offensive snap share
- **quarterback rushing**: QBs score mostly by running (sneaks, scrambles, designed runs at the goal line), so they get their own rushing and goal-line terms
- his team's red-zone trips per game and red-zone touchdown rate, pace and pass rate
- how many touchdowns the opponent allows to his position, its red-zone touchdown rate allowed and EPA allowed per run and per pass
- **teammates who are out**: usage left by teammates ruled Out or off the active roster is credited to whoever is left at the position (learned from every week's injury report and roster since 2012)
- **game-time weather**: rain, snow, wind and cold. History comes from the conditions recorded in the play-by-play; upcoming games use the National Weather Service hourly forecast (Open-Meteo for international games), refreshed every run
- home field, dome, position and experience

Touchdowns are anything the player scores himself (rushing, receiving, returns, fumble recoveries), which is how FanDuel settles anytime TD bets. Passing TDs don't count.

Poisson, logistic, boosted-tree and blended versions with different recency windows are all scored with a walk-forward backtest
(each season from 2016 is predicted by a model trained only on earlier seasons), and the version with the lowest log loss is used.
The version in use is a blend: the average of the logistic model and boosted trees in which more usage can only raise a player's chance. The "why" reasons come from the logistic half.
Current backtest: log loss 0.4763 against 0.511 for the best simple baseline, and the model is well calibrated from 5% to 50%.

## The site

- **Week picker**: every week of the season. Played weeks show what the model said that morning (fit only on earlier games) and who scored; the next week is live; later weeks are an early look with estimated team totals until Vegas posts lines.
- **Player report** (click any player): a letter grade from his chance to score, the reasons ranked by how much each moves the model, opportunity metrics with percentiles against his position, Next Gen Stats and PFR advanced stats, and his game log with xTD.
- **Search**: type a player, team, position or matchup ("Gibbs", "Lions", "KC RB") to filter the board for the selected week.
- **Top plays** (one tap from the board, which opens sorted by chance to score): players with a 25%+ chance (20%+ until 2026-12-15) whose FanDuel price is at least 2 points under the model's chance, ranked by Kelly score: edge ÷ (1 − FanDuel's implied chance), which weights the edge by how likely he is to score. Anyone on the injury report, just back from an absence, or priced 10+ points lower by the other books than by the model is left out.
- **Top plays record** (Results tab): every Top play is logged automatically at FanDuel's price when it first qualifies, its closing price is kept until kickoff, and it's graded after the game at $100 a bet, with profit, ROI and how often it beat the closing price. Since the bar moved to 25% (2026-12-15), plays that pass every rule at 20-25% are logged on paper (`paper` in the same file, shown as one row on the Results tab, never counted in the record) to check the change. Stored in `data/track.json`, which the hourly run commits.
- **Defense**: every defense ranked (1 = softest, 32 = toughest) on touchdowns and expected touchdowns allowed per game to RBs, WRs, TEs and QBs, EPA allowed per run and per pass, red-zone trips and TD rate allowed, points allowed and last-4-games form, with each team's next opponent. Tap a column to sort.
- **Ask**: an expert assistant (Google Gemini, free tier) that answers questions like "Olave or Kupp?" or "build me a 3-leg parlay" from this week's numbers only. Each person pastes their own free key from aistudio.google.com/apikey into the app; it stays in that browser.
- **Price archive**: every priced player's last pre-kickoff price (FanDuel, other books' median, model chance) and result, saved in `data/price_archive.json` by the hourly run, to test model-plus-market blending once enough weeks build up.
- **My bets**: log a single from a player's report or a parlay from the slip; bets are graded automatically and totalled. Saved in the browser, with a backup/restore box to move them between devices.
- **5,000 simulated games per game** (run in the browser, settings fitted in `src/tdmodel/simulate.py` on 2016-25): a shared game script lifts or sinks both offenses, each team's touchdown count is drawn (tighter than a plain Poisson, since a team only has so many drives), and each touchdown goes to a player by his expected TDs after a per-game shake-up within his position group. Gives each player's **first TD** chance (with FanDuel's first-TD price when it's pulled), each team's touchdown distribution on the game cards, and same-game parlays straight from the simulated games. Checked against 2016-25: anytime chances within 0.2 pts of the model, 2+ TD rates within about half a point, opponents scoring together 1.10× their odds multiplied (actual 1.09), two RBs on one team 0.89× (actual 0.86).
- **This week**: every player's chance, the fair American price, a box for the FanDuel price and the edge (model chance minus FanDuel's implied chance). Tap + to build a slip; it shows the combined chance, fair parlay price and expected return. Same-game legs are adjusted by how often those positions actually score together in the backtest (teammates cannibalise, opponents in a shootout rise together).
- **By game**: up to 4 top plays per upcoming game (real Top plays first, then the closest misses by the same rules, never logged in the record), and each team's likeliest scorers with Vegas implied points.
- **Results**: what the model said before kickoff and who scored, plus every week this season.
- **Model report**: calibration, versions tested and baselines.

Injuries come from ESPN's league-wide injury report (updated within minutes of team reports and beat-writer news) on top of the nflverse injury file, checked every hour. Players ESPN lists as Out, on IR or suspended come off next week's board and their recent usage is credited to teammates at their position. In later weeks they stay on, tagged "IR?" (may return), with no teammate boost; only a report of a season-ending injury removes a player for every remaining week. Questionable (Q) and Doubtful (D) players stay on, marked, with ESPN's latest note in their report.

## Running it

```
pip install -r requirements.txt
python -m src.tdmodel.run            # download data, build features, backtest every version, train, export the site
python -m src.tdmodel.run --daily    # sync new games, rosters and injuries, refit the chosen version, export (what the GitHub Action runs)
python -m http.server 5002 --directory webapp
```

The website in `webapp/` is static: `data.js` holds this week's predictions, last week's results and the backtest report.

## Putting it on GitHub Pages

1. Create a new repo (for example `NFL-TD-Model`) and push this folder to `main`.
2. In the repo, Settings → Pages → Source: **GitHub Actions**.
3. The workflow in `.github/workflows/pages.yml` runs on every push, every hour (at 17 past), and every 15 minutes before kickoffs on game days (Sunday morning and early afternoon, Thursday/Sunday/Monday evenings, late-season Saturdays) so late scratches and inactives reach the board fast.

## Live FanDuel prices

FanDuel has no public API, so prices come from [The Odds API](https://the-odds-api.com), which carries FanDuel's anytime TD lines.

1. Sign up at the-odds-api.com and copy your API key.
2. In this repo: Settings → Secrets and variables → Actions → **New repository secret**, name `ODDS_API_KEY`, paste the key.
3. Prices refresh on a fixed Eastern-time schedule built for the free 500-credit plan: Tuesday 10 AM (opening prices), Friday 10 AM, Sunday 11 AM (near-kickoff prices plus FanDuel first-TD prices) and 5 PM on Thursday, Saturday and Monday for that night's game (also with first TD). About 60-75 credits a week. On a paid plan, add the repo variable `ODDS_REFRESH_HOURS` (for example `1`) to refresh every N hours instead.

Prices show in green on the board and feed the edge, "Best edges" sort, player report and parlay slip. A price you type always overrides FanDuel's.

Every US sportsbook's anytime TD price comes back in the same request at no extra credit cost (credits count markets × regions, not books), so the site also shows:
- **market**: the median chance across the other books, and a **FD beats market** tag (and filter) when FanDuel's price is at least 2 points longer
- **best price** and which book has it
- **line movement** since the price was first seen: **▲ money in** when the market chance rises 3+ points, **▼ drifting** when it falls

Not betting advice.
