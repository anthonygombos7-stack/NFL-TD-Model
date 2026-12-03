import json
import numpy as np
import pandas as pd
from src.tdmodel.download import DATA
# game simulator: plays each game thousands of times so touchdowns are shared out the way they really are
#  1. a game factor shared by both teams (shootouts lift both offenses, slogs sink both)
#  2. each team's touchdown count, more tightly bunched than a plain Poisson (a team only has so many drives),
#     with the bunching measured from history: the more a team is expected to score, the tighter its count
#  3. each touchdown goes to one of the team's players in proportion to his expected touchdowns from the model, after a
#     per-game shake-up within each position group (backs share the carries, receivers and tight ends share the targets):
#     some games one back or receiver gets the goal-line work, which makes 2+ TD games and same-group competition real
# Teammates therefore compete for a limited number of scores while opponents rise and fall together, which gives
# same-game parlays, 2+ touchdowns, first touchdown scorer and team touchdown totals.
# calibrate() fits the three numbers from the walk-forward backtest; validate() checks the result against what happened.
def lam(prob):
    return -np.log(1 - np.clip(prob, 1e-4, 0.999))
def dispersion(L, params):
    # within-team dispersion (variance / mean of a team's touchdowns once the game factor is fixed)
    return np.clip(params["a"] + params["b"] * L, 0.2, 1.0)
GROUPS = {"RB": 0, "WR": 1, "TE": 1, "QB": 2}
def simulateGame(teams, params, sims=5000, rng=None, groups=None, match=True):
    # match: nudge each player's weight (twice) so his simulated anytime chance equals the model's, since the shake-up
    # and the tighter team counts would otherwise shave a little off everyone
    rng = rng or np.random.default_rng(0)
    target = [1 - np.exp(-np.asarray(t)) for t in teams]
    cur = [np.asarray(t, dtype=float).copy() for t in teams]
    seed = int(rng.integers(1 << 30))
    for it in range(3 if match else 1):
        out, counts = _simulate(cur, params, sims, np.random.default_rng(seed), groups)
        if not match or it == 2:
            return out, counts
        for i, tds in enumerate(out):
            simP = np.clip((tds > 0).mean(0), 1e-4, 0.999)
            cur[i] = cur[i] * np.clip(np.log(1 - target[i]) / np.log(1 - simP), 0.5, 2.0)
def _simulate(teams, params, sims, rng, groups):
    # teams: list of two arrays of player expected touchdowns (lambda); returns a (sims, players) array of touchdowns per
    # player plus the first scorer of each simulated game (-1 when nobody scores)
    s = params["gameSD"]
    g = rng.lognormal(-s * s / 2, s, sims)
    counts, firstTeam = [], []
    out = []
    for lam_ in teams:
        L = lam_.sum()
        mu = np.maximum(L * g, 1e-6)
        phi = dispersion(L, params)
        # binomial with the right mean and variance: n trials of chance mu/n, where variance = mu * (1 - mu/n) = phi * mu
        n = np.maximum(np.ceil(mu / max(1 - phi, 0.05)).astype(int), 1)
        N = rng.binomial(n, np.minimum(mu / n, 1.0))
        grp = np.asarray(groups[len(out)]) if groups is not None else np.zeros(len(lam_), dtype=int)
        # per-sim weights: model expected TDs times a lognormal shake-up, rescaled so each position group keeps its share
        # backs split carries in committees, so their shake-up can be set separately from receivers'
        sd = np.where(grp == 0, params.get("rbSD", params.get("playerSD", 0.0)), params.get("playerSD", 0.0))
        w = np.tile(lam_, (sims, 1)) * np.exp(rng.standard_normal((sims, len(lam_))) * sd - sd * sd / 2)
        for gv in np.unique(grp):
            m = grp == gv
            tot = lam_[m].sum()
            w[:, m] *= (tot / np.maximum(w[:, m].sum(1, keepdims=True), 1e-9))
        cum = np.cumsum(w, 1)
        cum /= cum[:, -1:]
        tds = np.zeros((sims, len(lam_)), dtype=np.int16)
        rows = np.arange(sims)
        for k in range(1, N.max() + 1 if len(N) and N.max() > 0 else 1):
            pick = (rng.random((sims, 1)) > cum).sum(1)
            has = N >= k
            np.add.at(tds, (rows[has], np.minimum(pick[has], len(lam_) - 1)), 1)
        out.append(tds)
        counts.append(N)
    return out, counts
def calibrate(log):
    # fit the game factor and the within-team dispersion line from team touchdown counts in the backtest
    log = log.copy()
    log["lam"] = lam(log["prob"])
    t = log.groupby(["game_id", "team"]).agg(L=("lam", "sum"), N=("tds", "sum")).reset_index()
    pair = t.merge(t, on="game_id")
    pair = pair[pair["team_x"] < pair["team_y"]]
    rx = (pair["N_x"] - pair["L_x"]) / np.sqrt(pair["L_x"])
    ry = (pair["N_y"] - pair["L_y"]) / np.sqrt(pair["L_y"])
    corr = float(np.corrcoef(rx, ry)[0, 1])
    phiObs = ((t["N"] - t["L"]) ** 2) / t["L"]
    slope, intercept = np.polyfit(t["L"], phiObs, 1)
    Lbar = float(t["L"].mean())
    gameVar = max(corr * float(phiObs.mean()) / Lbar, 0.0)
    # observed dispersion = within-team dispersion + L * gameVar, so take the game part out of the fitted line
    return {"gameSD": float(np.sqrt(np.log(1 + gameVar))), "a": float(intercept), "b": float(slope - gameVar), "crossCorr": corr}
def validate(log, params, sims=2000, seed=1):
    # replay every backtest game: does the simulator reproduce anytime %, 2+ TDs, teammates and opponents together?
    rng = np.random.default_rng(seed)
    log = log.copy()
    log["lam"] = lam(log["prob"])
    rows = []
    for gid, g in log.groupby("game_id"):
        teams = [t for _, t in g.groupby("team")]
        if len(teams) != 2:
            continue
        sim, _ = simulateGame([t["lam"].values for t in teams], params, sims, rng, [t["pos"].map(GROUPS).fillna(1).astype(int).values for t in teams])
        for t, tds in zip(teams, sim):
            any_ = (tds > 0)
            two = (tds > 1).mean(0)
            for j, (_, r) in enumerate(t.iterrows()):
                rows.append({"game_id": gid, "team": r["team"], "playerId": r["playerId"], "pos": r["pos"], "prob": r["prob"],
                             "sim": any_[:, j].mean(), "sim2": two[j], "actual": r["anyTD"], "actual2": float(r["tds"] >= 2)})
        # pair rates for players over 20%: simulated joint vs actual joint
        both = pd.concat([t.assign(k=i) for i, t in enumerate(teams)])
        idx = [(i, j) for i, t in enumerate(teams) for j in range(len(t))]
        anyAll = np.concatenate([(s > 0) for s in sim], axis=1)
        keep = [n for n, (i, j) in enumerate(idx) if teams[i]["prob"].iloc[j] > 0.2]
        for a in range(len(keep)):
            for b_ in range(a + 1, len(keep)):
                ia, ja = idx[keep[a]]
                ib, jb = idx[keep[b_]]
                ra, rb = teams[ia].iloc[ja], teams[ib].iloc[jb]
                rows.append({"pair": True, "same": ia == ib, "posPair": "-".join(sorted([ra["pos"], rb["pos"]])),
                             "simJoint": float((anyAll[:, keep[a]] & anyAll[:, keep[b_]]).mean()),
                             "actualJoint": float(ra["anyTD"] * rb["anyTD"]), "product": float(ra["prob"] * rb["prob"])})
    return pd.DataFrame(rows)
def summary(v):
    players = v[v.get("pair") != True].dropna(subset=["sim"])
    pairs = v[v.get("pair") == True]
    out = {"anytimeGap": float((players["sim"] - players["prob"]).abs().mean()),
           "twoPlus": [], "pairs": {}}
    players = players.assign(bin=pd.cut(players["sim2"], [0, 0.02, 0.05, 0.1, 0.15, 0.25, 1]))
    for b, g in players.groupby("bin", observed=True):
        out["twoPlus"].append({"range": str(b), "n": int(len(g)), "sim": float(g["sim2"].mean()), "actual": float(g["actual2"].mean())})
    for (same, pp), g in pairs.groupby(["same", "posPair"]):
        if len(g) >= 1000:
            out["pairs"][f"{'same' if same else 'opp'} {pp}"] = {"n": int(len(g)), "sim": float(g["simJoint"].sum() / g["product"].sum()),
                                                                 "actual": float(g["actualJoint"].sum() / g["product"].sum())}
    for same, g in pairs.groupby("same"):
        out["pairs"]["same all" if same else "opp all"] = {"n": int(len(g)), "sim": float(g["simJoint"].sum() / g["product"].sum()),
                                                           "actual": float(g["actualJoint"].sum() / g["product"].sum())}
    return out
def calibrateAndValidate(gameSD=0.42, playerSD=0.4, rbSD=0.8):
    # the team dispersion line comes straight from the backtest; the game factor and the position-group shake-up were
    # tuned on 2020-25 games so the simulator reproduces how often opponents and teammates score together (1.10 / 0.98
    # times their odds multiplied) and how often players score twice. The full 2016-25 check is saved with the parameters.
    log = pd.read_csv(DATA + "backtest.csv")
    params = calibrate(log) | {"gameSD": gameSD, "playerSD": playerSD, "rbSD": rbSD}
    params["validation"] = summary(validate(log, params))
    # where the simulator still misses how often a pair scores together (5%+ off, 1,000+ pairs), keep the measured
    # correction so the parlay slip can apply it
    params["pairCorrection"] = {k: v["actual"] / v["sim"] for k, v in params["validation"]["pairs"].items()
                                if v["n"] >= 1000 and "all" not in k and abs(v["actual"] / v["sim"] - 1) >= 0.05}
    with open(DATA + "sim_params.json", "w") as f:
        json.dump(params, f, indent=1)
    return params
if __name__ == "__main__":
    print(json.dumps(calibrateAndValidate(), indent=1))
