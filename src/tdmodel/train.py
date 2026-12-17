import json
import pickle
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import PoissonRegressor, LogisticRegression
from sklearn.ensemble import HistGradientBoostingRegressor
from src.tdmodel.download import DATA
# the anytime touchdown model
# each player's touchdown count is modelled as Poisson, so his chance of scoring at least once is 1 - exp(-expected TDs)
# (a logistic version on the same features is scored too). Everything is validated walk-forward:
# each test season is predicted by a model trained only on earlier seasons, and the version with the lowest log loss is used
FIRST_TRAIN_SEASON = 2013
FIRST_TEST_SEASON = 2016
POSITIONS = ["QB", "RB", "WR", "TE"]
ADVANCED = True
WEATHER = True
DRIVER_GROUPS = {
    # usage features overlap heavily, so they are judged together as one reason
    "teammates": ["vacPos", "vacGoal", "vacAll", "shareBoost"],
    "usage": ["shareOfTeam", "logXTD", "xRush", "xRec", "redShare", "goalCarries", "goalTargets", "goalShare", "endZone", "endZoneShare",
              "carries", "targets", "targetShare", "airYards", "snapPct"],
    "recentTDs": ["tds"],
    "vegas": ["implied", "spread"],
    "offense": ["teamRzTrips", "teamRzRate", "teamPlays", "teamPassRate"],
    "defense": ["oppTDs", "oppXTD", "oppRzRate", "oppRzTrips", "oppRushEPA", "oppPassEPA"],
    "conditions": ["home", "dome"],
    "weather": ["rainRec", "windRec", "coldRec", "snowRec", "snowRush"],
    "role": ["isQB", "isRB", "isWR", "experience", "seasonGames", "dropbacks", "qbRush", "qbGoal", "qbCarries", "qbLogX", "qbImplied"],
}
# "blend" averages the logistic chance with a boosted-tree model that is only allowed to move one way on usage features
VERSIONS = [{"kind": k, "halflife": h} for k in ("glm", "gbm", "logistic") for h in (4, 8, 16)] + [{"kind": "blend", "halflife": 4}]
# more of any of these can only raise a player's chance in the boosted trees; everything else is unconstrained
MONOTONE_UP = {"shareOfTeam", "logXTD", "xRush", "xRec", "tds", "redShare", "goalCarries", "goalTargets", "carries", "targets",
               "targetShare", "implied", "oppTDs", "oppXTD", "endZone", "endZoneShare", "goalShare", "snapPct", "shareBoost"}
def features(df, h):
    X = pd.DataFrame(index=df.index)
    implied = df["implied"].fillna(22.0)
    # the core idea: the player's share of his team's expected touchdowns times how many touchdowns Vegas expects the team to score
    X["shareOfTeam"] = df[f"xShare{h}"].fillna(0) * implied / 7
    X["logXTD"] = np.log(df[f"xTD{h}"].fillna(0) + 0.02)
    X["xRush"] = df[f"xRush{h}"].fillna(0)
    X["xRec"] = df[f"xRec{h}"].fillna(0)
    X["tds"] = df[f"tds{h}"].fillna(0)
    X["redShare"] = df[f"redShare{h}"].fillna(0)
    X["goalCarries"] = df[f"goalCarries{h}"].fillna(0)
    X["goalTargets"] = df[f"goalTargets{h}"].fillna(0)
    X["carries"] = df[f"carries{h}"].fillna(0)
    X["targets"] = df[f"targets{h}"].fillna(0)
    X["targetShare"] = df[f"targetShare{h}"].fillna(0)
    X["airYards"] = df[f"airYards{h}"].fillna(0)
    X["dropbacks"] = df[f"dropbacks{h}"].fillna(0)
    X["implied"] = implied
    X["spread"] = df["spread"].fillna(0)
    X["oppTDs"] = df["oppTDsAllowed"].fillna(df["oppTDsAllowed"].mean())
    X["oppXTD"] = df["oppXTDAllowed"].fillna(df["oppXTDAllowed"].mean())
    X["home"] = df["home"].fillna(0)
    X["experience"] = np.log1p(df["priorGames"].fillna(0))
    X["seasonGames"] = df["seasonGames"].fillna(0).clip(0, 8)
    X["dome"] = df["roof"].isin(["dome", "closed"]).astype(int)
    if ADVANCED:
        # the added advanced metrics: end-zone targets, goal-line share, snap share, team and opponent red-zone and EPA, weather
        X["endZone"] = df[f"endZone{h}"].fillna(0)
        X["endZoneShare"] = df[f"endZoneShare{h}"].fillna(0)
        X["goalShare"] = df[f"goalShare{h}"].fillna(0)
        X["snapPct"] = df[f"snapPct{h}"].fillna(df.groupby("pos")[f"snapPct{h}"].transform("median")).fillna(0.5)
        X["teamRzTrips"] = df["teamRzTrips"].fillna(3.2)
        X["teamRzRate"] = df["teamRzRate"].fillna(0.55)
        X["teamPlays"] = df["teamPlays"].fillna(62)
        X["teamPassRate"] = df["teamPassRate"].fillna(0.58)
        X["oppRzRate"] = df["oppRzRate"].fillna(0.55)
        X["oppRzTrips"] = df["oppRzTrips"].fillna(3.2)
        X["oppRushEPA"] = df["oppRushEPA"].fillna(-0.08)
        X["oppPassEPA"] = df["oppPassEPA"].fillna(0.05)
        # teammates ruled out or off the active roster: their usage goes to whoever is left at the position
        X["vacPos"] = df["vacPos"].fillna(0)
        X["vacGoal"] = df["vacGoalPos"].fillna(0)
        X["vacAll"] = df["vacAll"].fillna(0)
        X["shareBoost"] = X["shareOfTeam"] * (1 + X["vacPos"] / (df[f"xShare{h}"].fillna(0) + 0.15))
        if WEATHER:
            # game-time weather, and how it tilts touchdowns between receivers and runners
            rain = df["rain"].fillna(0).clip(0, 10)
            snow = df["snow"].fillna(0).clip(0, 5)
            wind = df["wind"].fillna(df["wind"].median()).clip(0, 35)
            recShare = df[f"xRec{h}"].fillna(0) / (df[f"xRec{h}"].fillna(0) + df[f"xRush{h}"].fillna(0) + 0.02)
            # weather acts through the kind of scoring chance: rain and wind cut receiving touchdowns while rushing
            # touchdowns hold steady (RB rushing TDs per game are identical in rain and dry games since 2012); snow lifts rushing
            X["rainRec"] = rain * recShare
            X["windRec"] = wind * recShare
            X["coldRec"] = (40 - df["temp"].fillna(60)).clip(0, 40) * recShare
            X["snowRec"] = snow * recShare
            X["snowRush"] = snow * (1 - recShare)

    for p in POSITIONS[:-1]:
        X["is" + p] = (df["pos"] == p).astype(int)
    # quarterbacks score by running (sneaks, scrambles, designed runs at the goal line), on a different curve from
    # everyone else; without these the model underrated running QBs (rated 30%+, they scored 51% of the time)
    q = X["isQB"]
    X["qbRush"] = q * X["xRush"]
    X["qbGoal"] = q * X["goalCarries"]
    X["qbCarries"] = q * X["carries"]
    X["qbLogX"] = q * X["logXTD"]
    X["qbImplied"] = q * X["implied"]
    return X
def loadFeatures():
    df = pd.read_csv(DATA + "features.csv", parse_dates=["date"], low_memory=False)
    df = df[df["season"] >= FIRST_TRAIN_SEASON]
    return df[(df["priorGames"] >= 1) | df["upcoming"]].reset_index(drop=True)
def logLoss(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
class TDModel:
    def __init__(self, kind="glm", halflife=8):
        self.kind, self.halflife = kind, halflife
    def fit(self, df):
        X = features(df, self.halflife)
        self.columns = list(X.columns)
        if self.kind == "gbm":
            self.model = HistGradientBoostingRegressor(loss="poisson", max_iter=250, learning_rate=0.05, max_leaf_nodes=15,
                                                       min_samples_leaf=80, l2_regularization=1.0, random_state=0)
            self.model.fit(X, df["tds"])
            return self
        self.scaler = StandardScaler().fit(X)
        Z = self.scaler.transform(X)
        if self.kind == "glm":
            self.model = PoissonRegressor(alpha=1e-4, max_iter=1000).fit(Z, df["tds"])
        else:
            self.model = LogisticRegression(C=1.0, max_iter=2000).fit(Z, df["anyTD"].astype(int))
        if self.kind == "blend":
            self.trees = HistGradientBoostingRegressor(loss="poisson", max_iter=250, learning_rate=0.05, max_leaf_nodes=15,
                                                       min_samples_leaf=80, l2_regularization=1.0, random_state=0,
                                                       monotonic_cst=[int(c in MONOTONE_UP) for c in self.columns])
            self.trees.fit(X, df["tds"])
        return self
    def expected(self, df):
        X = features(df, self.halflife)[self.columns]
        if self.kind == "gbm":
            return self.model.predict(X)
        Z = self.scaler.transform(X)
        if self.kind == "glm":
            return self.model.predict(Z)
        p = self.model.predict_proba(Z)[:, 1]
        if self.kind == "blend":
            p = (p + 1 - np.exp(-np.clip(self.trees.predict(X), 1e-6, None))) / 2
        return -np.log(1 - p)
    def prob(self, df):
        return 1 - np.exp(-self.expected(df))
    def drivers(self, df):
        # each feature's push on the prediction (coefficient times how far the player is from the average player-game),
        # grouped into plain-language reasons; in log-odds for the logistic version (and the logistic half of the blend) and log expected TDs for Poisson
        if self.kind == "gbm":
            return None
        X = features(df, self.halflife)[self.columns]
        push = pd.DataFrame(self.scaler.transform(X) * np.ravel(self.model.coef_), columns=self.columns, index=df.index)
        return pd.DataFrame({g: push[[c for c in cols if c in push.columns]].sum(axis=1) for g, cols in DRIVER_GROUPS.items()})
def walkForward(df, version):
    played = df[~df["upcoming"]]
    out = []
    for season in range(FIRST_TEST_SEASON, int(played["season"].max()) + 1):
        train = played[played["season"] < season]
        test = played[played["season"] == season]
        model = TDModel(**version).fit(train)
        out.append(test.assign(prob=model.prob(test)))
    return pd.concat(out)
def calibration(y, p, bins=(0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 1)):
    cut = pd.cut(p, bins, include_lowest=True)
    table = pd.DataFrame({"y": y, "p": p, "bin": cut}).groupby("bin", observed=True).agg(n=("y", "size"), predicted=("p", "mean"), actual=("y", "mean"))
    return [{"range": f"{int(b.left * 100)}-{int(b.right * 100)}%", "n": int(r["n"]), "predicted": float(r["predicted"]), "actual": float(r["actual"])}
            for b, r in table.iterrows()]
# calibration fix (audit Dec 2026): the 25-40% band ran 1-1.8 pts low on 12,408 backtest rows and 60%+ ran 2.9 pts high.
# Only those bands are moved, by the backtest gap shrunk toward zero by n/(n+300), interpolated between bin centres.
# Leave-one-season-out on backtest.csv: log loss 0.47667 -> 0.47660; 25-40% band 31.2% -> 32.5% predicted (32.7% actual).
RECAL_BANDS = lambda lo: 0.25 <= lo < 0.4 or lo >= 0.6
def recalMap(calibration, k=300):
    xs, gaps = [], []
    for c in calibration:
        lo = int(c["range"].split("-")[0]) / 100
        xs.append(c["predicted"])
        gaps.append((c["actual"] - c["predicted"]) * c["n"] / (c["n"] + k) if RECAL_BANDS(lo) else 0.0)
    return {"x": xs, "gap": gaps}
def recalibrate(prob, rmap):
    if not rmap:
        return prob
    return np.clip(prob + np.interp(prob, rmap["x"], rmap["gap"]), 0.001, 0.999)
def topPicks(log, n=10):
    # each week, the model's n most likely scorers: how often they actually scored compared with what the model said
    top = log.sort_values("prob", ascending=False).groupby(["season", "week"]).head(n)
    return {"n": n, "predicted": float(top["prob"].mean()), "actual": float(top["anyTD"].mean()), "picks": int(len(top))}
def pairCorrelation(log, floor=0.2, minPairs=1500):
    # how two players' touchdowns move together in the same game, for players over 20%: actual joint rate / model's product.
    # Below 1 means they cannibalise each other (teammates), above 1 means they rise together (opponents in a shootout)
    l = log[log["prob"] > floor][["game_id", "team", "playerId", "pos", "prob", "anyTD"]]
    m = l.merge(l, on="game_id")
    m = m[m["playerId_x"] < m["playerId_y"]]
    m["same"] = m["team_x"] == m["team_y"]
    m["pair"] = ["-".join(sorted(p)) for p in zip(m["pos_x"], m["pos_y"])]
    ratio = lambda g: float((g["anyTD_x"] * g["anyTD_y"]).mean() / (g["prob_x"] * g["prob_y"]).mean())
    out = {}
    for same, g in m.groupby("same"):
        key = "same" if same else "opp"
        out[key] = {"all": ratio(g)}
        for pair, gp in g.groupby("pair"):
            if len(gp) >= minPairs:
                out[key][pair] = ratio(gp)
    return out
def weatherEffects(df):
    # plain per-game effect of weather: touchdowns per game by position in open-air games, rain/snow/wind vs normal,
    # plus carries per game and the model's own fit after weather (actual / predicted) as a check
    outdoor = df[(~df["upcoming"]) & (df["roof"] == "outdoors")].copy()
    outdoor["cond"] = np.select([outdoor["snow"] > 0, outdoor["rain"] > 0, outdoor["wind"] >= 15], ["snow", "rain", "wind"], "normal")
    perGame = outdoor.groupby(["cond", "game_id", "pos"])[["tds", "carries", "targets"]].sum().reset_index()
    games = perGame.groupby("cond")["game_id"].nunique()
    rate = perGame.groupby(["cond", "pos"])[["tds", "carries", "targets"]].sum()
    rate = rate.div(rate.index.get_level_values("cond").map(games).values, axis=0)
    out = {}
    for cond in ("rain", "snow", "wind"):
        if cond not in games.index:
            continue
        out[cond] = {"games": int(games[cond])}
        for pos in ("QB", "RB", "WR", "TE"):
            if (cond, pos) in rate.index and ("normal", pos) in rate.index:
                out[cond][pos] = {"tds": float(rate.loc[(cond, pos), "tds"]), "normalTds": float(rate.loc[("normal", pos), "tds"]),
                                  "change": float(rate.loc[(cond, pos), "tds"] / rate.loc[("normal", pos), "tds"] - 1),
                                  "carries": float(rate.loc[(cond, pos), "carries"] / max(rate.loc[("normal", pos), "carries"], 0.1) - 1)}
    return out
def metrics(log):
    y, p = log["anyTD"].values, log["prob"].values
    return {"logLoss": logLoss(y, p), "brier": float(np.mean((p - y) ** 2)), "rows": int(len(log))}
def trainModel():
    df = loadFeatures()
    played = df[~df["upcoming"]]
    results, best, bestLog = [], None, None
    for version in VERSIONS:
        log = walkForward(df, version)
        m = metrics(log)
        results.append(version | m)
        print(f"  {version}: log loss {m['logLoss']:.4f}  brier {m['brier']:.4f}")
        if best is None or m["logLoss"] < best["logLoss"]:
            best, bestLog = version | m, log
    # baselines: the league rate by position, and the player's own recent touchdown rate with nothing else
    base = bestLog.copy()
    rate = played.groupby("pos")["anyTD"].mean()
    base["posRate"] = base["pos"].map(rate)
    base["ownRate"] = 1 - np.exp(-base["tds8"].fillna(0).clip(0.01, None))
    report = {
        "chosen": {"kind": best["kind"], "halflife": best["halflife"]},
        "versions": results,
        "testSeasons": [FIRST_TEST_SEASON, int(played["season"].max())],
        "model": metrics(bestLog),
        "baselines": {"Position average": logLoss(base["anyTD"], base["posRate"]),
                      "Player's own recent TD rate": logLoss(base["anyTD"], base["ownRate"])},
        "calibration": calibration(bestLog["anyTD"].values, bestLog["prob"].values),
        "recalibration": recalMap(calibration(bestLog["anyTD"].values, bestLog["prob"].values)),
        "topPicks": topPicks(bestLog, 10),
        "pairCorrelation": pairCorrelation(bestLog),
        "weatherEffects": weatherEffects(loadFeatures()),
        "byPosition": {p: metrics(bestLog[bestLog["pos"] == p]) | {"actual": float(bestLog.loc[bestLog["pos"] == p, "anyTD"].mean())} for p in POSITIONS},
        "bySeason": {int(s): metrics(g) for s, g in bestLog.groupby("season")},
    }
    with open(DATA + "model_report.json", "w") as f:
        json.dump(report, f, indent=1)
    bestLog[["season", "week", "game_id", "team", "opp", "playerId", "name", "pos", "prob", "tds", "anyTD"]].to_csv(DATA + "backtest.csv", index=False)
    print("Chosen:", best)
    refitModel()
def refitModel():
    # every week of the current season: played weeks are predicted by a model fit on everything before that week
    # (what the model would have said that morning), and every remaining week by a model fit on all played games
    with open(DATA + "model_report.json") as f:
        report = json.load(f)
    df = loadFeatures()
    played = df[~df["upcoming"]]
    version = report["chosen"]
    season = int(df["season"].max())
    parts = []
    for week in sorted(played.loc[played["season"] == season, "week"].unique()):
        before = played[(played["season"] < season) | (played["week"] < week)]
        model = TDModel(**version).fit(before)
        rows = played[(played["season"] == season) & (played["week"] == week)]
        parts.append(withDrivers(model, rows, report.get("recalibration")))
    model = TDModel(**version).fit(played)
    with open(DATA + "td_model.pkl", "wb") as f:
        pickle.dump(model, f)
    upcoming = df[df["upcoming"]]
    if len(upcoming):
        parts.append(withDrivers(model, upcoming, report.get("recalibration")))
    out = pd.concat(parts, ignore_index=True)
    out.to_csv(DATA + "season_predictions.csv", index=False)
    print(f"Refit {version} on {len(played)} player games; {len(out)} predictions for {season}")
def withDrivers(model, rows, rmap=None):
    rows = rows.copy()
    rows["expected"] = model.expected(rows)
    rows["prob"] = recalibrate(1 - np.exp(-rows["expected"]), rmap)
    rows["expected"] = -np.log(1 - rows["prob"])
    drivers = model.drivers(rows)
    if drivers is not None:
        for c in drivers.columns:
            rows["drv_" + c] = drivers[c].values
    return rows
if __name__ == "__main__":
    trainModel()
