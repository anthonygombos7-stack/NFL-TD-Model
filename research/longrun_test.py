# long-run form on top of the short halflife: python -m research.longrun_test
import numpy as np
import src.tdmodel.train as T

BASE = T.features

def longRun(df, h):
    X = BASE(df, h)
    implied = df["implied"].fillna(22.0)
    X["shareOfTeamLong"] = df["xShare16"].fillna(0) * implied / 7
    X["logXTDLong"] = np.log(df["xTD16"].fillna(0) + 0.02)
    X["tdsLong"] = df["tds16"].fillna(0)
    return X

if __name__ == "__main__":
    df = T.loadFeatures()
    for name, fn in (("baseline", BASE), ("long-run", longRun)):
        T.features = fn
        log = T.walkForward(df, {"kind": "logistic", "halflife": 4})
        cur = log[log["season"] == log["season"].max()]
        old = log[log["season"] < log["season"].max()]
        for label, part in (("all", log), ("2016-25", old), ("current", cur)):
            m = T.metrics(part)
            print(f"{name:9s} {label:8s} logloss {m['logLoss']:.5f} brier {m['brier']:.5f} rows {m['rows']}")
        by = {s: T.logLoss(g["anyTD"], g["prob"]) for s, g in log.groupby("season")}
        print(" bySeason", {int(k): round(v, 5) for k, v in by.items()})
