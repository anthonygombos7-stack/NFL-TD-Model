import os
import json
import datetime
import numpy as np
import pandas as pd
from src.tdmodel.download import DATA, RAW
# writes webapp/data.js: a prediction for every player in every game this season (past weeks with results, the next week live,
# later weeks as an early look), each player's game log and advanced stats for the reports, and the backtest report
OUTPUT = "webapp/data.js"
TEAM_NAMES = {
    "ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills", "CAR": "Panthers", "CHI": "Bears", "CIN": "Bengals",
    "CLE": "Browns", "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers", "HOU": "Texans", "IND": "Colts",
    "JAX": "Jaguars", "KC": "Chiefs", "LA": "Rams", "LAC": "Chargers", "LV": "Raiders", "MIA": "Dolphins", "MIN": "Vikings",
    "NE": "Patriots", "NO": "Saints", "NYG": "Giants", "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks",
    "SF": "49ers", "TB": "Buccaneers", "TEN": "Titans", "WAS": "Commanders",
}
# per-prediction numbers the report shows, all as of before that game (recency weighted over the last few games)
METRICS = {"snap": "snapPct", "red": "redShare", "goal": "goalShare", "ez": "endZone", "ezs": "endZoneShare", "tgt": "targetShare",
           "car": "carryShare", "xtd": "xTD", "rtd": "tds", "gc": "goalCarries", "gt": "goalTargets"}
def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return None if np.isnan(value) else round(float(value), 3)
    if isinstance(value, (np.integer, np.bool_)):
        return value.item()
    return value
def text(value):
    return None if pd.isna(value) else str(value)
def advanced(season):
    # season-long Next Gen Stats and Pro Football Reference numbers for each player, when published
    out = {}
    def add(pid, key, value):
        if pd.notna(pid) and pd.notna(value):
            out.setdefault(pid, {})[key] = value
    try:
        rush = pd.read_csv(RAW + "ngs_rushing.csv")
        rush = rush[rush["week"] == 0]
        for _, r in rush.iterrows():
            add(r["player_gsis_id"], "ryoe", r["rush_yards_over_expected_per_att"])
            add(r["player_gsis_id"], "box8", r["percent_attempts_gte_eight_defenders"] / 100)
            add(r["player_gsis_id"], "eff", r["efficiency"])
        rec = pd.read_csv(RAW + "ngs_receiving.csv")
        rec = rec[rec["week"] == 0]
        for _, r in rec.iterrows():
            add(r["player_gsis_id"], "sep", r["avg_separation"])
            add(r["player_gsis_id"], "catch", r["catch_percentage"] / 100)
            add(r["player_gsis_id"], "yacoe", r["avg_yac_above_expectation"])
            add(r["player_gsis_id"], "airShare", r["percent_share_of_intended_air_yards"] / 100)
            add(r["player_gsis_id"], "adot", r["avg_intended_air_yards"])
    except (FileNotFoundError, pd.errors.EmptyDataError, KeyError):
        pass
    try:
        players = pd.read_csv(RAW + "players.csv").dropna(subset=["pfr_id"]).drop_duplicates("pfr_id").set_index("pfr_id")["gsis_id"]
        rush = pd.read_csv(RAW + "pfr_rush.csv")
        g = rush.groupby("pfr_player_id").agg(car=("carries", "sum"), yac=("rushing_yards_after_contact", "sum"), bt=("rushing_broken_tackles", "sum"))
        for pfr, r in g.iterrows():
            if r["car"] >= 10:
                add(players.get(pfr), "yacAtt", r["yac"] / r["car"])
                add(players.get(pfr), "btRate", r["bt"] / r["car"])
        rec = pd.read_csv(RAW + "pfr_rec.csv")
        g = rec.groupby("pfr_player_id").agg(drops=("receiving_drop", "sum"), dropPct=("receiving_drop_pct", "mean"))
        for pfr, r in g.iterrows():
            add(players.get(pfr), "drops", r["drops"])
    except (FileNotFoundError, pd.errors.EmptyDataError, KeyError):
        pass
    return out
def weatherLine(gid):
    # short forecast or recorded conditions for a game card
    from src.tdmodel.weather import loadWeather
    global _wx
    if "_wx" not in globals():
        _wx = loadWeather().drop_duplicates("game_id").set_index("game_id")
    if gid not in _wx.index:
        return None
    w = _wx.loc[gid]
    return {"rain": w.get("rain"), "snow": w.get("snow"), "wind": w.get("wind"), "temp": w.get("temp"),
            "chance": w.get("rainChance"), "text": text(w.get("forecast"))}
def simParams():
    # game simulator settings fitted by simulate.py (the browser runs the 5,000 simulations per game)
    try:
        with open(DATA + "sim_params.json") as f:
            p = json.load(f)
        v = p.get("validation", {})
        return {k: p[k] for k in ("gameSD", "a", "b", "playerSD", "rbSD") if k in p} | {
            "pairCorrection": p.get("pairCorrection", {}),
            "check": {"anytimeGap": v.get("anytimeGap"), "twoPlus": v.get("twoPlus"), "pairs": {k: v["pairs"][k] for k in ("same all", "opp all", "same RB-RB") if k in v.get("pairs", {})}}}
    except FileNotFoundError:
        return None
def defenseTable(season):
    # season-to-date defense: touchdowns and expected touchdowns allowed per game to each position, EPA allowed per run
    # and per pass, red-zone trips and touchdown rate allowed, points allowed; the last 4 games of TDs allowed for form
    feats = pd.read_csv(DATA + "features.csv", low_memory=False)
    f = feats[(feats["season"] == season) & (feats["upcoming"] == False)]
    games = f.groupby("opp")["game_id"].nunique()
    allowed = f.groupby(["opp", "pos"])[["tds", "xTD"]].sum().unstack("pos", fill_value=0).div(games, axis=0)
    last4 = f[f["game_id"].isin(f.sort_values("date").groupby("opp")["game_id"].unique().map(lambda g: list(g)[-4:]).explode())]
    form = last4.groupby("opp")["tds"].sum() / last4.groupby("opp")["game_id"].nunique()
    tg = pd.read_csv(f"data/seasons/team_games_{season}.csv").groupby("opp").sum(numeric_only=True)
    sched = pd.read_csv(RAW + "games.csv")
    sched = sched[(sched["season"] == season) & sched["home_score"].notna()]
    pa = pd.concat([sched[["home_team", "away_score"]].set_axis(["team", "pts"], axis=1), sched[["away_team", "home_score"]].set_axis(["team", "pts"], axis=1)]).groupby("team")["pts"].mean()
    rows = []
    for t in sorted(games.index):
        g = tg.loc[t] if t in tg.index else None
        row = {"team": t, "games": int(games[t]), "pts": pa.get(t), "form": form.get(t),
               "rushEPA": g["rushEPA"] / g["rushPlays"] if g is not None and g["rushPlays"] else None,
               "passEPA": g["passEPA"] / g["passPlays"] if g is not None and g["passPlays"] else None,
               "rzTrips": g["rzTrips"] / games[t] if g is not None else None,
               "rzRate": g["rzTDs"] / g["rzTrips"] if g is not None and g["rzTrips"] else None}
        for p in ("RB", "WR", "TE", "QB"):
            row[p] = allowed[("tds", p)].get(t, 0.0) if ("tds", p) in allowed.columns else 0.0
            row["x" + p] = allowed[("xTD", p)].get(t, 0.0) if ("xTD", p) in allowed.columns else 0.0
        rows.append(row)
    return rows
def transparency(pred, odds):
    # Model report transparency: data freshness, change log, what drives the picks, model vs market accuracy
    stamp = lambda f: datetime.datetime.fromtimestamp(os.path.getmtime(f), datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if os.path.exists(f) else None
    health = None
    if os.path.exists(DATA + "health.json"):
        with open(DATA + "health.json") as f:
            health = json.load(f)
    fresh = {"injuries": stamp(RAW + "espn_injuries.csv"), "weather": stamp(RAW + "forecast.csv"),
             "odds": odds.get("fetched") if odds else None,
             "defenseThrough": pd.to_datetime(pred.loc[pred["upcoming"] != True, "date"]).max().strftime("%b %-d") if (pred["upcoming"] != True).any() else None, "healthy": health.get("healthy") if health else None,
             "problems": [v["detail"] for v in (health or {}).get("checks", {}).values() if not v["ok"]]}
    changes = []
    if os.path.exists("research/experiments.md"):
        for line in open("research/experiments.md"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("| 20") and len(cells) >= 4:
                changes.append({"date": cells[0], "idea": cells[1], "result": cells[2], "decision": cells[3]})
    changes.sort(key=lambda c: c["date"], reverse=True)
    up = pred[pred["upcoming"] == True]
    up = up[up["week"] == up["week"].min()] if len(up) else pred[pred["week"] == pred["week"].max()]
    cols = [c for c in pred.columns if c.startswith("drv_")]
    drivers = None
    if cols and len(up):
        size = up[cols].abs().mean()
        drivers = {c[4:]: round(float(v / size.sum()), 4) for c, v in size.sort_values(ascending=False).items()}
    market = None
    if os.path.exists(DATA + "price_archive.json"):
        with open(DATA + "price_archive.json") as f:
            raw = json.load(f)
        arch = pd.DataFrame(list(raw.values())).assign(key=list(raw.keys()))
        played = pred.loc[pred["upcoming"] != True, ["game_id", "playerId", "tds"]]
        played = played.assign(key=played["game_id"] + "|" + played["playerId"])[["key", "tds"]]
        m = arch.merge(played, on="key").dropna(subset=["mkt", "prob", "tds"])
        if len(m):
            y = (m["tds"] > 0).astype(float)
            ll = lambda p: float(-(y * np.log(p.clip(0.001, 0.999)) + (1 - y) * np.log(1 - p.clip(0.001, 0.999))).mean())
            market = {"rows": len(m), "weeks": int(m["week"].nunique()), "model": ll(m["prob"]), "market": ll(m["mkt"]),
                      "blend": ll((m["prob"] + m["mkt"]) / 2)}
    return {"fresh": fresh, "changes": changes, "drivers": drivers, "market": market}
def proof(pred):
    # the evidence a skeptic asks for: (1) every backtest season scored out of sample against a position-average baseline
    # fitted only on earlier seasons, (2) every archived closing price: model chance vs the books' chance vs what happened
    out = {"seasons": [], "market": []}
    if os.path.exists(DATA + "backtest.csv"):
        b = pd.read_csv(DATA + "backtest.csv")
        ll = lambda y, p: float(-(y * np.log(np.clip(p, 0.001, 0.999)) + (1 - y) * np.log(1 - np.clip(p, 0.001, 0.999))).mean())
        for s, g in b.groupby("season"):
            prior = b[b["season"] < s]
            if prior.empty:
                continue
            base = g["pos"].map(prior.groupby("pos")["anyTD"].mean()).fillna(prior["anyTD"].mean())
            top = g.sort_values("prob", ascending=False).groupby("week").head(10)
            out["seasons"].append({"season": int(s), "rows": int(len(g)), "model": ll(g["anyTD"], g["prob"]), "base": ll(g["anyTD"], base),
                                   "predicted": float(g["prob"].mean()), "actual": float(g["anyTD"].mean()),
                                   "topPred": float(top["prob"].mean()), "topHit": float(top["anyTD"].mean())})
    if os.path.exists(DATA + "price_archive.json"):
        with open(DATA + "price_archive.json") as f:
            arc = [v for v in json.load(f).values() if v.get("td") is not None and v.get("mkt") is not None and not v.get("void")]
        if arc:
            a = pd.DataFrame(arc)
            a["bin"] = pd.cut(a["prob"], [0, 0.1, 0.2, 0.3, 0.4, 0.5, 1], include_lowest=True)
            for b_, g in a.groupby("bin", observed=True):
                out["market"].append({"range": f"{int(b_.left * 100)}-{int(b_.right * 100)}%", "n": int(len(g)), "model": float(g["prob"].mean()),
                                      "book": float(g["mkt"].mean()), "actual": float((g["td"] > 0).mean())})
    return out
def exportSite():
    with open(DATA + "model_report.json") as f:
        report = json.load(f)
    pred = pd.read_csv(DATA + "season_predictions.csv", low_memory=False)
    from src.tdmodel.odds import updateOdds, matchOdds
    odds = updateOdds()
    fanduel = matchOdds(pred, odds)
    from src.tdmodel.track import updateTrack, top10, summary as trackSummary
    track = trackSummary(updateTrack(pred, fanduel))
    track["top10"] = top10(pred)
    # FanDuel's last price before kickoff for every priced player (saved archive, plus any typed in by hand), shown beside results
    closing = {}
    if os.path.exists(DATA + "price_archive.json"):
        with open(DATA + "price_archive.json") as f:
            closing = {k: v["fd"] for k, v in json.load(f).items() if v.get("fd") is not None}
    if os.path.exists(DATA + "manual_prices.json"):
        with open(DATA + "manual_prices.json") as f:
            closing |= {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    games = pd.read_csv(RAW + "games.csv")
    h = report["chosen"]["halflife"]
    season = int(pred["season"].max())
    upcoming = pred[pred["upcoming"] == True]
    nextWeek = int(upcoming["week"].min()) if len(upcoming) else None
    # games for every week of the season
    sched = games[(games["season"] == season)].sort_values(["week", "gameday", "gametime"])
    lines = pred.drop_duplicates(["game_id", "team"]).set_index(["game_id", "team"])[["implied", "lineEstimated"]]
    gameList = []
    for _, g in sched.iterrows():
        imp = lambda t: lines["implied"].get((g["game_id"], t), np.nan)
        est = bool(lines["lineEstimated"].get((g["game_id"], g["home_team"]), False) == True)
        gameList.append({"id": g["game_id"], "week": int(g["week"]), "type": g["game_type"], "away": g["away_team"], "home": g["home_team"],
                         "day": text(g["gameday"]), "time": text(g["gametime"]), "spread": g["spread_line"], "total": g["total_line"],
                         "awayImplied": imp(g["away_team"]), "homeImplied": imp(g["home_team"]), "estimated": est,
                         "awayScore": g["away_score"], "homeScore": g["home_score"], "roof": text(g["roof"]),
                         "wx": weatherLine(g["game_id"])})
    driverCols = [c for c in pred.columns if c.startswith("drv_")]
    rows = []
    # deep backups under 4% are left out to keep the page light on phones (scorers in played weeks stay)
    keep = (pred["prob"] >= 0.04) | (pred["tds"].fillna(0) > 0)
    for _, r in pred[keep].sort_values(["week", "prob"], ascending=[True, False]).iterrows():
        row = {"w": int(r["week"]), "id": r["playerId"], "g": r["game_id"], "t": r["team"], "o": r["opp"], "h": int(r["home"]),
               "p": r["prob"], "x": r["expected"], "imp": r["implied"], "inj": text(r.get("injury")), "injn": text(r.get("injuryNote")),
               **({"fd": (m := fanduel.get((r["game_id"], r["playerId"]), {})).get("fd"), "mk": m} if fanduel.get((r["game_id"], r["playerId"])) else {}),
               "td": None if pd.isna(r["tds"]) or r["upcoming"] == True else r["tds"],
               "stds": r["seasonTDs"], "sg": r["seasonGames"],
               "oppTD": r["oppTDsAllowed"], "oppRz": r["oppRzRate"], "vac": r["vacPos"], "ret": bool(r.get("returning") == True),
               "teamRz": r["teamRzRate"], "teamTrips": r["teamRzTrips"],
               "wx": None if pd.isna(r.get("rain")) or (r.get("roof") in ("dome", "closed")) else [r["rain"], r["snow"], r["wind"], r["temp"]],
               "d": {c[4:]: r[c] for c in driverCols}}
        for k, c in METRICS.items():
            row[k] = r[f"{c}{h}"]
        rows.append(row)
    # for each upcoming game: teammates ruled out or off the active roster who had a real role in the last three games
    missing = {}
    try:
        status = pd.read_csv(f"data/seasons/status_{season}.csv")
        lastWeekOut = int(status["week"].max())
        played = pred[pred["upcoming"] != True]
        for (gid, t), g in pred[pred["upcoming"] == True].groupby(["game_id", "team"]):
            wk = min(int(g["week"].iloc[0]), lastWeekOut)
            outIds = set(status.loc[status["week"] == wk, "gsis_id"])
            recent = played[(played["team"] == t)]
            recent = recent[recent["week"] >= recent["week"].max() - 2]
            gone = recent[~recent["playerId"].isin(g["playerId"]) & recent["playerId"].isin(outIds)]
            if len(gone):
                missing[f"{gid}|{t}"] = sorted(set(gone["playerId"]))
    except FileNotFoundError:
        pass
    # player directory: names, positions and this season's game log
    feats = pd.read_csv(DATA + "features.csv", low_memory=False)
    feats = feats[(feats["season"] == season) & (feats["upcoming"] == False)].sort_values("week")
    names = pred.drop_duplicates("playerId", keep="last").set_index("playerId")
    display = pd.read_csv(RAW + "players.csv").drop_duplicates("gsis_id").set_index("gsis_id")["display_name"]
    adv = advanced(season)
    # earlier seasons against each opponent: [games, games with a touchdown]
    past = pd.read_csv(DATA + "features.csv", usecols=["season", "upcoming", "playerId", "opp", "tds"], low_memory=False)
    past = past[(past["season"] < season) & (past["upcoming"] == False) & past["playerId"].isin(names.index)]
    vs = {}
    for (pid, opp), g in past.groupby(["playerId", "opp"]):
        vs.setdefault(pid, {})[opp] = [int(len(g)), int((g["tds"] > 0).sum())]
    players = {}
    for pid, n in names.iterrows():
        log = feats[feats["playerId"] == pid]
        players[pid] = {"name": text(n.get("fullName")) or text(display.get(pid)) or n["name"], "short": n["name"], "pos": n["pos"], "team": n["team"], "adv": adv.get(pid, {}), "vs": vs.get(pid, {}),
                        "log": [[int(g["week"]), g["opp"], g["snapPct"], int(g["carries"]), int(g["targets"]), int(g["redCarries"] + g["redTargets"]),
                                 int(g["goalCarries"] + g["goalTargets"]), int(g["endZone"]), g["xTD"], int(g["tds"])] for _, g in log.iterrows()]}
    weeks = []
    for w, g in pred.groupby("week"):
        status = "played" if (g["upcoming"] != True).all() else ("next" if w == nextWeek else "future")
        item = {"week": int(w), "status": status}
        if status == "played":
            top = g.nlargest(10, "prob")
            item.update({"topPredicted": top["prob"].mean(), "topHits": int((top["tds"] > 0).sum()),
                         "predicted": g["prob"].sum(), "scorers": int((g["tds"] > 0).sum()),
                         "logLoss": float(-(np.where(g["tds"] > 0, np.log(g["prob"].clip(0.001, 0.999)), np.log(1 - g["prob"].clip(0.001, 0.999)))).mean())})
        elif (g["upcoming"] != True).any():
            # a week still in progress: score the games already played so Results can show the week so far
            done = g[g["upcoming"] != True]
            top = g.nlargest(10, "prob")
            topDone = top[top["upcoming"] != True]
            item.update({"partial": True, "topGraded": int(len(topDone)), "topPredicted": float(topDone["prob"].mean()) if len(topDone) else 0.0,
                         "topHits": int((topDone["tds"] > 0).sum()), "predicted": float(done["prob"].sum()), "scorers": int((done["tds"] > 0).sum()), "logLoss": None})
        weeks.append(item)
    data = {"updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "season": season, "nextWeek": nextWeek,
            "teamNames": TEAM_NAMES, "missing": missing, "sim": simParams(), "track": track, "closing": closing, "defense": defenseTable(season),
            "odds": {"fetched": odds.get("fetched"), "remaining": odds.get("remaining"), "matched": sum(v.get("fd") is not None for v in fanduel.values()),
                     "books": len({p.get("book", "fanduel") for p in odds.get("prices", [])})} if odds else None, "games": gameList, "preds": rows, "players": players, "weeks": weeks, "report": report, "transparency": transparency(pred, odds), "proof": proof(pred)}
    with open(OUTPUT, "w") as f:
        f.write("window.TD_DATA = " + json.dumps(clean(data), separators=(",", ":")) + ";\n")
    print(f"Exported {len(rows)} predictions, {len(players)} players, weeks {weeks[0]['week']}-{weeks[-1]['week']}")
if __name__ == "__main__":
    exportSite()
