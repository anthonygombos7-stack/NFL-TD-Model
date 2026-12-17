# props: boosted trees on each ladder line, alone and averaged 50/50 with the simulator: python -m research.props_ensemble_test
# trees for a test season are trained only on earlier seasons; every feature uses games before that week
import sys, json
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
import src.tdmodel.props as P
COL = {"receptions": "rec", "rec_yards": "recy", "rush_yards": "ry"}
VOL = {"receptions": "tgt", "rec_yards": "tgt", "rush_yards": "car"}
UP = {"et", "ed", "avg20", "ew3", "ew10", "med10", "vol3", "vol10"}
def seasonRows(y):
    P.CAL = y
    out, H, _ = P.simulate(calibrate=True)
    G = P.loadSeasons("games", y).drop_duplicates("game_id").set_index("game_id")
    cal = json.load(open(P.CALIB))
    rows = []
    for o in out:
        k = o["mkt"]
        # strictly earlier games only
        h = [d for d in H[o["pid"]] if (d["se"], d["wk"]) < (o["season"], o["week"])][-20:]
        v = [d[COL[k]] - (d["kn"] if k == "rush_yards" else 0) for d in h]
        vol = [d[VOL[k]] for d in h]
        sn = [d["snp"] for d in h if d["snp"] == d["snp"]]
        s = o["sims"]
        if k != "receptions":
            s = np.round(s * cal["mean_" + k])
        if k == "rec_yards" and o["qc"]:
            s = np.round(s * cal["qb_change_rec_yards"])
        X, Y = cal["iso_" + k]
        g = G.loc[o["gid"]]
        sp = g["spread_line"] * (1 if g["home_team"] == o["team"] else -1)
        f = dict(season=o["season"], week=o["week"], gid=o["gid"], pid=o["pid"], mkt=k, actual=o["actual"], qc=int(o["qc"]),
                 pos=["QB", "RB", "WR", "TE"].index(o["pos"]), et=o["et"], ed=o["ed"], tt=o["tt"], tr=o["tr"], wind=o["wind"],
                 spread=sp, total=g["total_line"], n=len(h), avg20=np.mean(v), ew3=P.ew(v[-3:], .3), ew10=P.ew(v[-10:], .1),
                 med10=np.median(v[-10:]), sd10=np.std(v[-10:]), vol3=np.mean(vol[-3:]), vol10=np.mean(vol[-10:]),
                 perVol=sum(v) / max(sum(vol), 1), snp3=np.mean(sn[-3:]) if sn else np.nan,
                 adot=sum(d["air"] for d in h) / max(sum(d["tgt"] for d in h), 1))
        for l in P.LADDER[k]:
            raw = (s > l).mean()
            rows.append(f | dict(line=l, raw=raw, sim=float(np.interp(raw, X, Y)), y=int(o["actual"] > l)))
    return pd.DataFrame(rows)
KEYS = ["season", "week", "gid", "pid", "mkt", "actual", "raw", "sim", "y"]
def trees(tr, te):
    F = [c for c in tr.columns if c not in KEYS]
    cst = [-1 if c == "line" else int(c in UP) for c in F]
    m = HistGradientBoostingClassifier(max_iter=200, learning_rate=.05, max_leaf_nodes=15, min_samples_leaf=200,
                                       l2_regularization=1.0, random_state=0, early_stopping=False, monotonic_cst=cst)
    return m.fit(tr[F], tr["y"]).predict_proba(te[F])[:, 1]
ll = lambda y, p: -(y * np.log(p.clip(1e-4, 1 - 1e-4)) + (1 - y) * np.log(1 - p.clip(1e-4, 1 - 1e-4)))
if __name__ == "__main__":
    if len(sys.argv) > 2:
        seasonRows(int(sys.argv[2])).to_pickle(f"{sys.argv[1]}/props_{sys.argv[2]}.pkl"); sys.exit()
    d = pd.concat([pd.read_pickle(f"{sys.argv[1]}/props_{y}.pkl") for y in range(2022, 2027)], ignore_index=True)
    parts = []
    for y in (2025, 2026):
        for k in COL:
            te = d[(d.season == y) & (d.mkt == k)].copy()
            te["tree"] = trees(d[(d.season < y) & (d.mkt == k)], te)
            parts.append(te)
    t = pd.concat(parts); t["avg"] = (t.sim + t.tree) / 2
    t.to_pickle(f"{sys.argv[1]}/props_test.pkl")
    for c in ("sim", "tree", "avg"):
        t["l_" + c] = ll(t.y, t[c]); t["b_" + c] = (t[c] - t.y) ** 2
    L = ["l_sim", "l_tree", "l_avg", "b_sim", "b_avg"]
    print(t[L].mean().round(5).to_dict(), len(t))
    print(t.groupby("season")[L].mean().round(5)); print(t.groupby(["mkt", "season"])[L].mean().round(5))
    r = np.random.default_rng(0)
    for k in list(COL) + ["all"]:
        g = (t if k == "all" else t[t.mkt == k]).assign(d=lambda x: x.l_avg - x.l_sim).groupby("gid").d.agg(["sum", "size"]).values
        b = [(lambda s: s[:, 0].sum() / s[:, 1].sum())(g[r.integers(0, len(g), len(g))]) for _ in range(1000)]
        print(k, "avg - sim 95% range", np.percentile(b, [2.5, 97.5]).round(5), "P(better)", np.mean(np.array(b) < 0))
    for c in ("sim", "avg"):
        print(c); print(t.groupby(pd.cut(t[c], [0, .1, .25, .4, .5, .6, .75, .9, 1])).agg(n=("y", "size"), said=(c, "mean"), hit=("y", "mean")).round(3))
