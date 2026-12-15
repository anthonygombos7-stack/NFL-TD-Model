import os
import json
import datetime
import pandas as pd
from src.tdmodel.download import DATA, RAW
from src.tdmodel.odds import implied
# Top plays track record, kept in data/track.json and committed by the hourly GitHub run so it survives between runs.
# A player is logged the first time he qualifies as a Top play (the same rules as the site: 25%+ chance, FanDuel price at
# least 2 points under the model, not on the injury report or just back, other books no more than 10 points below the
# model), at FanDuel's price at that moment. Until kickoff his latest FanDuel price is kept as the closing price.
# After the game the play is graded: profit on a $100 bet, and closing-line value (did the price move toward the model?).
# A player who doesn't play is void, as FanDuel voids it.
TRACK = DATA + "track.json"
# every priced player's last price before kickoff (FanDuel, the other books' median, the model's chance), graded after the
# game: our own odds history, built for free, for testing later whether blending the model with the market beats it alone
ARCHIVE = DATA + "price_archive.json"
STAKE = 100
RULES = {"minChance": 0.25, "minEdge": 0.02, "maxModelOverMarket": 0.10}
# The bar was 20% until 2026-12-15. Since then, players who pass every rule but sit at 20-25% are logged on paper in
# track["paper"] (graded the same way, never part of the Top plays record), so the 25% bar can be checked against the old one.
PAPER_MIN = 0.20
def load():
    if os.path.exists(TRACK):
        with open(TRACK) as f:
            return json.load(f)
    return {"stake": STAKE, "rules": RULES, "plays": {}}
def qualifies(r, m, minChance=None):
    fd = m.get("fd")
    if fd is None or r["prob"] < (RULES["minChance"] if minChance is None else minChance):
        return False
    if isinstance(r.get("injury"), str) or r.get("returning") == True:
        return False
    if m.get("mkt") is not None and r["prob"] - m["mkt"] > RULES["maxModelOverMarket"]:
        return False
    return r["prob"] - implied(fd) >= RULES["minEdge"]
def profit(price, won):
    dec = 1 + price / 100 if price > 0 else 1 + 100 / -price
    return round(STAKE * (dec - 1), 2) if won else -STAKE
def snapInfo(pred):
    # snap counts tell apart a player who sat out (void) from one who played without a touch (a loss)
    snapFile = DATA + f"seasons/snaps_{int(pred['season'].max())}.csv"
    snaps = pd.read_csv(snapFile) if os.path.exists(snapFile) else pd.DataFrame(columns=["game_id", "pfr_player_id", "offense_snaps"])
    pfr = pd.read_csv(RAW + "players.csv", low_memory=False).set_index("gsis_id")["pfr_id"].to_dict()
    on = snaps[snaps["offense_snaps"] > 0]
    return set(snaps["game_id"]), set(zip(on["game_id"], on["pfr_player_id"])), pfr
def updateTrack(pred, prices):
    track = load()
    track["rules"] = RULES
    plays = track["plays"]
    paper = track.setdefault("paper", {})
    games = pd.read_csv(RAW + "games.csv").set_index("game_id")
    now = datetime.datetime.now(datetime.timezone.utc)
    def started(gid):
        g = games.loc[gid] if gid in games.index else None
        if g is None or pd.isna(g["gameday"]):
            return False
        from zoneinfo import ZoneInfo
        kick = datetime.datetime.fromisoformat(f"{g['gameday']}T{g['gametime'] if isinstance(g['gametime'], str) else '13:00'}").replace(tzinfo=ZoneInfo("America/New_York"))
        return kick <= now
    stamp = now.isoformat(timespec="minutes")
    # log new plays and keep closing prices current for games not yet started
    for _, r in pred[pred["upcoming"] == True].iterrows():
        key = f"{r['game_id']}|{r['playerId']}"
        m = prices.get((r["game_id"], r["playerId"]))
        if not m or started(r["game_id"]):
            continue
        book = plays if key in plays else paper if key in paper else None
        if book is not None:
            if m.get("fd") is not None:
                book[key]["close"] = m["fd"]
                book[key]["closeAt"] = stamp
                book[key]["closeProb"] = round(float(r["prob"]), 4)
        elif (target := plays if qualifies(r, m) else paper if qualifies(r, m, PAPER_MIN) else None) is not None:
            target[key] = {"season": int(r["season"]), "week": int(r["week"]), "game": r["game_id"], "playerId": r["playerId"],
                          "name": r["fullName"] if isinstance(r.get("fullName"), str) else r["name"], "team": r["team"], "opp": r["opp"],
                          "pos": r["pos"], "prob": round(float(r["prob"]), 4), "price": int(m["fd"]), "flaggedAt": stamp,
                          "market": round(m["mkt"], 4) if m.get("mkt") is not None else None, "close": int(m["fd"]), "closeAt": stamp}
    # grade finished games
    played = pred[pred["upcoming"] != True].set_index(["game_id", "playerId"])
    # nflverse posts each game's player stats a while after the final score; until a game has any player rows, don't grade it
    # (a play marked void by mistake while the stats were missing is graded again once they arrive)
    loaded = set(played.index.get_level_values(0))
    snapGames, snapped, pfr = snapInfo(pred)
    for key, p in [*plays.items(), *paper.items()]:
        if p.get("result") == "void":  # re-decided every run, so an early call never sticks
            p.pop("result"); p.pop("profit", None); p.pop("clv", None)
        if p.get("result") or p["game"] not in games.index or pd.isna(games.loc[p["game"], "home_score"]) or p["game"] not in loaded:
            continue
        if (p["game"], p["playerId"]) not in played.index and p["game"] not in snapGames:
            p.pop("result", None)
            continue
        if (p["game"], p["playerId"]) in played.index:
            won = float(played.loc[(p["game"], p["playerId"]), "tds"]) > 0
            p["result"] = "won" if won else "lost"
            p["profit"] = profit(p["price"], won)
        elif (p["game"], pfr.get(p["playerId"])) in snapped:
            p["result"], p["profit"] = "lost", -STAKE
        else:
            p["result"], p["profit"] = "void", 0.0
        p["clv"] = round(implied(p["close"]) - implied(p["price"]), 4)
    track["updated"] = stamp
    with open(TRACK, "w") as f:
        json.dump(track, f, indent=1, sort_keys=True)
    archivePrices(pred, prices, started, stamp, games)
    return track
def archivePrices(pred, prices, started, stamp, games):
    arc = {}
    if os.path.exists(ARCHIVE):
        with open(ARCHIVE) as f:
            arc = json.load(f)
    # keep overwriting each player's snapshot until kickoff, so what remains is the last pre-game price
    for _, r in pred[pred["upcoming"] == True].iterrows():
        m = prices.get((r["game_id"], r["playerId"]))
        if not m or started(r["game_id"]):
            continue
        arc[f"{r['game_id']}|{r['playerId']}"] = {"season": int(r["season"]), "week": int(r["week"]), "pos": r["pos"], "prob": round(float(r["prob"]), 4),
                                                  "fd": m.get("fd"), "mkt": None if m.get("mkt") is None else round(m["mkt"], 4), "n": m.get("n"),
                                                  "fd1": m.get("fd1"), "open": m.get("open"), "range": m.get("range"), "best": m.get("best"), "at": stamp}
    played = pred[pred["upcoming"] != True].set_index(["game_id", "playerId"])
    loaded = set(played.index.get_level_values(0))
    snapGames, snapped, pfr = snapInfo(pred)
    for key, a in arc.items():
        if a.get("td") is not None or a.get("void"):
            continue
        gid, pid = key.split("|")
        if gid not in games.index or pd.isna(games.loc[gid, "home_score"]) or gid not in loaded:
            continue
        if (gid, pid) in played.index:
            a["td"] = int(played.loc[(gid, pid), "tds"])
            a.pop("void", None)
        elif (gid, pfr.get(pid)) in snapped:
            a["td"] = 0
        elif gid in snapGames:
            a["void"] = True
    with open(ARCHIVE, "w") as f:
        json.dump(arc, f, separators=(",", ":"), sort_keys=True)
def top10(pred):
    # the model's ten most likely scorers each week (the same list the Results tab uses), $100 on each at FanDuel's last price
    # before kickoff. Wins and losses count every pick; profit counts only picks that had a FanDuel price.
    if not os.path.exists(ARCHIVE):
        return None
    with open(ARCHIVE) as f:
        arc = json.load(f)
    manual = {}
    if os.path.exists(DATA + "manual_prices.json"):
        with open(DATA + "manual_prices.json") as f:
            manual = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    weeks = sorted({a["week"] for a in arc.values()})
    out, allBets = {}, []
    for w in weeks:
        g = pred[pred["week"] == w]
        bets = []
        for _, r in g.nlargest(10, "prob").iterrows():
            key = f"{r['game_id']}|{r['playerId']}"
            a = arc.get(key) or {}
            done = r["upcoming"] != True
            bets.append({"prob": float(r["prob"]), "price": a.get("fd") if a.get("fd") is not None else manual.get(key), "won": bool(r["tds"] > 0) if done else None})
        done = [b for b in bets if b["won"] is not None]
        priced = [b for b in done if b["price"] is not None]
        prof = sum(profit(b["price"], b["won"]) for b in priced)
        out[int(w)] = {"picked": len(bets), "graded": len(done), "won": sum(b["won"] for b in done), "priced": len(priced), "profit": round(prof, 2),
                       "roi": round(prof / (STAKE * len(priced)), 4) if priced else None, "expected": round(sum(b["prob"] for b in done), 2)}
        allBets += done
    priced = [b for b in allBets if b["price"] is not None]
    prof = sum(profit(b["price"], b["won"]) for b in priced)
    tot = {"bets": len(allBets), "won": sum(b["won"] for b in allBets), "priced": len(priced), "profit": round(prof, 2),
           "roi": round(prof / (STAKE * len(priced)), 4) if priced else None, "expected": round(sum(b["prob"] for b in allBets), 2)}
    return {"overall": tot, "weeks": out}
def summary(track):
    plays = list(track["plays"].values())
    graded = [p for p in plays if p.get("result") in ("won", "lost")]
    def block(ps):
        won = sum(p["result"] == "won" for p in ps)
        prof = sum(p["profit"] for p in ps)
        return {"bets": len(ps), "won": won, "lost": len(ps) - won, "profit": round(prof, 2),
                "roi": round(prof / (STAKE * len(ps)), 4) if ps else None,
                "clv": round(sum(p["clv"] for p in ps) / len(ps), 4) if ps else None,
                "beatClose": sum(p["clv"] > 0 for p in ps), "expected": round(sum(p["prob"] for p in ps), 2)}
    weeks = {}
    for p in graded:
        weeks.setdefault(p["week"], []).append(p)
    def split(label, groups):
        return [{"label": name, **block(ps)} for name in groups if (ps := [p for p in graded if label(p) == name])]
    def edgeBand(p):
        e = p["prob"] - implied(p["price"])
        return "2-5 pts" if e < 0.05 else "5-10 pts" if e < 0.10 else "10+ pts"
    return {"byPos": split(lambda p: p["pos"], ["RB", "WR", "TE", "QB"]), "byEdge": split(edgeBand, ["2-5 pts", "5-10 pts", "10+ pts"]),
            "stake": STAKE, "overall": block(graded), "weeks": {w: block(ps) for w, ps in sorted(weeks.items())},
            "plays": sorted(plays, key=lambda p: (p["week"], p.get("result") is None, -p["prob"] + implied(p["price"]))),
            "rules": track.get("rules", RULES),
            # paper list: plays at 20-25% logged since the bar moved to 25% on 2026-12-15 (not bet, not in the record above)
            "paper": block([p for p in track.get("paper", {}).values() if p.get("result") in ("won", "lost")]) | {"pending": sum(not p.get("result") for p in track.get("paper", {}).values())}}
