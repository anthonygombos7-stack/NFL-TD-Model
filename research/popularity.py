# "Most bet on" test: do the players the public piles onto actually score as often as their price says?
# No free source publishes bet counts on TD props, so popularity is read from the prices themselves:
#   shade  = FanDuel's implied chance minus the no-vig consensus of all books (FanDuel charging extra = public demand)
#   move   = consensus chance at kickoff minus at the open (price shortened = money came in)
#   favRank= rank of the player's FanDuel price within his game (1 = shortest price, the most-bet name)
# Writes research/popularity.csv (one row per graded player-game, grows every week) and prints the test.
# Run: python -m research.popularity
import json
import numpy as np
import pandas as pd
ARCHIVE = "data/price_archive.json"
OUT = "research/popularity.csv"
def implied(a):
    a = None if a is None else float(a)
    return (100 / (a + 100) if a > 0 else -a / (-a + 100)) if a is not None else np.nan
def build():
    with open(ARCHIVE) as f:
        arc = json.load(f)
    rows = []
    for key, a in arc.items():
        if a.get("td") is None or a.get("fd") is None or a.get("mkt") is None:
            continue
        game, pid = key.split("|")
        op = a.get("open") or []
        openMkt = op[1] if len(op) > 1 and op[1] is not None else None
        fdImp = float(implied(a["fd"]))
        rows.append({"season": a["season"], "week": a["week"], "game": game, "playerId": pid, "pos": a["pos"],
                     "model": a["prob"], "market": a["mkt"], "fdPrice": a["fd"], "fdImplied": round(fdImp, 4), "books": a.get("n"),
                     "shade": round(fdImp - a["mkt"], 4), "move": None if openMkt is None else round(a["mkt"] - openMkt, 4),
                     "scored": int(a["td"] > 0)})
    df = pd.DataFrame(rows)
    if len(df):
        df["favRank"] = df.groupby("game")["fdImplied"].rank(ascending=False, method="first").astype(int)
        df = df.sort_values(["season", "week", "game", "favRank"])
    df.to_csv(OUT, index=False)
    return df
def test(df):
    if len(df) < 50:
        print(f"Only {len(df)} graded player-games so far; need a few weeks before any result means anything.")
        return
    # residual vs the market: positive = scored more often than the market said
    df = df.assign(res=df["scored"] - df["market"], resModel=df["scored"] - df["model"])
    print(f"{len(df)} graded player-games, {df['week'].nunique()} weeks")
    for col, bins, labels in [("favRank", [0, 1, 3, 6, 99], ["#1 in game", "#2-3", "#4-6", "#7+"]),
                              ("shade", [-1, 0, 0.02, 0.05, 1], ["FD cheaper", "0-2 pts", "2-5 pts", "5+ pts"]),
                              ("move", [-1, -0.02, 0.02, 1], ["drifted", "flat", "shortened 2+ pts"])]:
        g = df.dropna(subset=[col]).groupby(pd.cut(df[col], bins, labels=labels), observed=True)
        t = g.agg(n=("scored", "size"), scored=("scored", "mean"), market=("market", "mean"), model=("model", "mean"), vsMarket=("res", "mean"))
        print(f"\nBy {col}:\n{t.round(3).to_string()}")
    for col in ["shade", "move", "favRank"]:
        d = df.dropna(subset=[col])
        print(f"corr({col}, scored - market) = {np.corrcoef(d[col], d['res'])[0, 1]:+.3f}  (n={len(d)})")
if __name__ == "__main__":
    test(build())
