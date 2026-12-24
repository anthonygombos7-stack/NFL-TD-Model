# receiver-with-this-QB split added to the blend: python -m research.qbsplit_test
# split = a WR/TE's recency-weighted xTD share in earlier games on this team with this game's QB, minus the same over
# all his earlier games there, shrunk by n/(n+4) (n = games with that QB)
import numpy as np
import pandas as pd
import src.tdmodel.train as T

HL, K = 8, 4

def addSplit(df):
    df = df.copy()
    # each team-game's QB: most dropbacks (played games) or the QB with a row (upcoming). For played games this is
    # known only afterwards when a starter is hurt early, which flatters the idea slightly
    q = df[df["pos"] == "QB"].assign(db=lambda d: d["dropbacks"].fillna(0)).sort_values("db")
    qb = q.groupby(["game_id", "team"])["playerId"].last()
    df["gameQB"] = pd.Series(list(zip(df["game_id"], df["team"])), index=df.index).map(qb.to_dict())
    split = np.zeros(len(df))
    rec = df[df["pos"].isin(["WR", "TE"])].sort_values("date")
    for _, g in rec.groupby(["playerId", "team"]):
        share, qbs, up = g["xShare"].to_numpy(float), g["gameQB"].to_numpy(object), g["upcoming"].to_numpy(bool)
        past = []
        for i, idx in enumerate(g.index):
            if past and isinstance(qbs[i], str):
                j = np.array(past)
                w = 0.5 ** (np.arange(len(j))[::-1] / HL)
                same = qbs[j] == qbs[i]
                if same.any():
                    n = same.sum()
                    split[idx] = (np.average(share[j][same], weights=w[same]) - np.average(share[j], weights=w)) * n / (n + K)
            if not up[i]:
                past.append(i)
    df["qbSplit"] = split
    return df

base = T.features

def withSplit(df, h):
    X = base(df, h)
    X["qbSplit"] = df["qbSplit"]
    X["qbSplitImp"] = df["qbSplit"] * X["implied"] / 7
    return X

if __name__ == "__main__":
    df = addSplit(T.loadFeatures())
    v = {"kind": "blend", "halflife": 4}
    logs = {"baseline": T.walkForward(df, v)}
    T.features = withSplit
    T.MONOTONE_UP |= {"qbSplit", "qbSplitImp"}
    logs["qb split"] = T.walkForward(df, v)
    b = logs["baseline"]
    season, y = b["season"].values, b["anyTD"].values
    cur = season == season.max()
    moved = (b["qbSplit"].abs() >= 0.02).values
    for name, log in logs.items():
        p = log["prob"].values
        rc = T.recalibrate(p, T.recalMap(T.calibration(y, p)))
        for label, m in (("all", np.ones(len(y), bool)), ("2016-25", ~cur), ("current", cur), ("|split|>=.02", moved)):
            print(f"{name:10s} {label:13s} logloss {T.logLoss(y[m], p[m]):.5f} brier {np.mean((p[m] - y[m]) ** 2):.5f} "
                  f"recal {T.logLoss(y[m], rc[m]):.5f} rows {m.sum()}")
    print("seasons better:", sum(T.logLoss(y[season == s], logs["qb split"]["prob"].values[season == s]) <
          T.logLoss(y[season == s], b["prob"].values[season == s]) for s in np.unique(season)), "of", len(np.unique(season)))
