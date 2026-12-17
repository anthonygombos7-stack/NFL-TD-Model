# gradient boosting with monotone constraints, alone and averaged with the logistic model: python -m research.ensemble_test
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
import src.tdmodel.train as T

# more of any of these can only raise a player's chance; everything else is unconstrained
UP = {"shareOfTeam", "logXTD", "xRush", "xRec", "tds", "redShare", "goalCarries", "goalTargets", "carries", "targets",
      "targetShare", "implied", "oppTDs", "oppXTD", "endZone", "endZoneShare", "goalShare", "snapPct", "shareBoost"}

class Monotone(T.TDModel):
    def fit(self, df):
        X = T.features(df, self.halflife)
        self.columns = list(X.columns)
        self.model = HistGradientBoostingRegressor(loss="poisson", max_iter=250, learning_rate=0.05, max_leaf_nodes=15,
                                                   min_samples_leaf=80, l2_regularization=1.0, random_state=0,
                                                   monotonic_cst=[int(c in UP) for c in self.columns])
        self.model.fit(X, df["tds"])
        return self

    def expected(self, df):
        return np.clip(self.model.predict(T.features(df, self.halflife)[self.columns]), 1e-6, None)

def walk(df, cls, kind):
    played = df[~df["upcoming"]]
    probs = []
    for season in range(T.FIRST_TEST_SEASON, int(played["season"].max()) + 1):
        model = cls(kind, 4).fit(played[played["season"] < season])
        probs.append(model.prob(played[played["season"] == season]))
    return np.concatenate(probs)

if __name__ == "__main__":
    df = T.loadFeatures()
    logistic = walk(df, T.TDModel, "logistic")
    gbm = walk(df, T.TDModel, "gbm")
    mono = walk(df, Monotone, "gbm")
    log = T.walkForward(df, {"kind": "logistic", "halflife": 4})
    assert np.allclose(log["prob"].values, logistic)
    season, y = log["season"].values, log["anyTD"].values
    cur = season == season.max()
    tries = {"logistic (baseline)": logistic, "gbm": gbm, "monotone gbm": mono,
             "avg logistic+gbm": (logistic + gbm) / 2, "avg logistic+monotone": (logistic + mono) / 2}
    for name, p in tries.items():
        # also score each one with the site's band recalibration fit to its own backtest
        rc = T.recalibrate(p, T.recalMap(T.calibration(y, p)))
        for label, m in (("all", np.ones(len(y), bool)), ("2016-25", ~cur), ("current", cur)):
            print(f"{name:22s} {label:8s} logloss {T.logLoss(y[m], p[m]):.5f} brier {np.mean((p[m] - y[m]) ** 2):.5f} "
                  f"recal {T.logLoss(y[m], rc[m]):.5f} rows {m.sum()}")
        print("  seasons better than baseline:", sum(T.logLoss(y[season == s], p[season == s]) < T.logLoss(y[season == s], logistic[season == s])
              for s in np.unique(season)), "of", len(np.unique(season)))
