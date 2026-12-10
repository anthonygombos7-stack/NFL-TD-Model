import os
import re
import numpy as np
import pandas as pd
from src.tdmodel.download import DATA, RAW, SEASONS, ZONE_NAMES, loadSeasons, loadGames, currentSeason
# builds one row per player per game with pregame features only, plus one row per player for every game left this season
# every usage feature is recency weighted over the player's previous games (carried across seasons), so a row never sees its own game
POSITIONS = {"QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "WR": "WR", "TE": "TE"}
HALFLIVES = [4, 8, 16]
DEF_HALFLIFE = 10
TEAM_HALFLIFE = 8
RED = ["z2", "z5", "z10", "z20"]
# what is averaged over each player's previous games
USAGE = ["carries", "targets", "redCarries", "redTargets", "goalCarries", "goalTargets", "xRush", "xRec", "xTD", "tds",
         "airYards", "xShare", "redShare", "goalShare", "targetShare", "carryShare", "dropbacks", "teamXTD", "endZone", "endZoneShare", "snapPct"]
def zoneRates():
    # touchdown rate by zone and play kind, pooled over every season (a field-position base rate, not a player skill)
    rates = loadSeasons("zone_rates").groupby(["kind", "zone"])[["opps", "tds"]].sum()
    return (rates["tds"] / rates["opps"]).to_dict()
def gameTable():
    games = loadGames()
    games = games[games["season"] >= 2012].copy()
    # implied points from the Vegas line: spread_line is how many points the home team is favored by
    games["homeImplied"] = (games["total_line"] + games["spread_line"]) / 2
    games["awayImplied"] = (games["total_line"] - games["spread_line"]) / 2
    rows = []
    for side, other in (("home", "away"), ("away", "home")):
        part = games[["game_id", "season", "week", "game_type", "gameday", "gametime", "roof", "total_line", "spread_line", "temp", "wind"]].copy()
        part["team"] = games[side + "_team"]
        part["opp"] = games[other + "_team"]
        part["home"] = int(side == "home")
        part["implied"] = games[side + "Implied"]
        part["oppImplied"] = games[other + "Implied"]
        part["pointsFor"] = games[side + "_score"]
        part["spread"] = games["spread_line"] * (1 if side == "home" else -1)
        rows.append(part)
    table = pd.concat(rows, ignore_index=True)
    table["played"] = table["pointsFor"].notna()
    table["date"] = pd.to_datetime(table["gameday"])
    # game-time weather (Open-Meteo, see weather.py); domes and retractable roofs count as calm, dry and 70 degrees
    from src.tdmodel.weather import loadWeather, STADIUMS
    w = loadWeather().reindex(columns=["game_id", "rain", "snow", "wind", "temp", "rainChance", "forecast"])
    table = table.drop(columns=["temp", "wind"]).merge(w, on="game_id", how="left")
    stadium = table["game_id"].map(games.set_index("game_id")["stadium_id"])
    indoor = ~stadium.isin(STADIUMS) | table["roof"].isin(["dome", "closed", "open"])
    table.loc[indoor, ["rain", "snow", "wind", "rainChance"]] = 0
    table.loc[indoor, "temp"] = 70
    return table
def estimateLines(games):
    # weeks without a Vegas line yet: estimate each team's points from its implied points this season
    # and the implied points its opponent's defense has allowed, so future weeks still reflect who is good
    games = games.copy()
    games["lineEstimated"] = games["implied"].isna()
    season = games["season"].max()
    current = games[(games["season"] == season) & games["implied"].notna()]
    offense = current.groupby("team")["implied"].mean()
    allows = current.groupby("opp")["implied"].mean()
    league = current["implied"].mean() if len(current) else 22.0
    miss = games["implied"].isna() & (games["season"] == season)
    est = (games.loc[miss, "team"].map(offense).fillna(league) + games.loc[miss, "opp"].map(allows).fillna(league)) / 2
    estOpp = (games.loc[miss, "opp"].map(offense).fillna(league) + games.loc[miss, "team"].map(allows).fillna(league)) / 2
    home = games.loc[miss, "home"] * 0.8 - (1 - games.loc[miss, "home"]) * 0.8
    games.loc[miss, "implied"] = est + home
    games.loc[miss, "oppImplied"] = estOpp - home
    games.loc[miss, "spread"] = games.loc[miss, "implied"] - games.loc[miss, "oppImplied"]
    games.loc[miss, "total_line"] = games.loc[miss, "implied"] + games.loc[miss, "oppImplied"]
    return games
def positions():
    players = pd.read_csv(RAW + "players.csv")
    players["pos"] = players["position"].map(POSITIONS)
    return players.set_index("gsis_id")
def snapShares():
    pos = positions()
    pfr = pos["pfr_id"].dropna()
    toGsis = pd.Series(pfr.index, index=pfr.values)
    toGsis = toGsis[~toGsis.index.duplicated()]
    snaps = loadSeasons("snaps")
    snaps["playerId"] = snaps["pfr_player_id"].map(toGsis)
    return snaps.dropna(subset=["playerId"]).groupby(["game_id", "playerId"])["offense_pct"].max().rename("snapPct")
def playerGames():
    df = loadSeasons("player_games").drop(columns=["c_air"], errors="ignore")
    rates = zoneRates()
    df["carries"] = df[["c_" + z for z in ZONE_NAMES]].sum(axis=1)
    df["targets"] = df[["t_" + z for z in ZONE_NAMES]].sum(axis=1)
    df["redCarries"] = df[["c_" + z for z in RED]].sum(axis=1)
    df["redTargets"] = df[["t_" + z for z in RED]].sum(axis=1)
    df["goalCarries"] = df["c_z2"] + df["c_z5"]
    df["goalTargets"] = df["t_z2"] + df["t_z5"]
    df["endZone"] = df["t_ez"].fillna(0)
    df["xRush"] = sum(df["c_" + z] * rates[("c", z)] for z in ZONE_NAMES)
    df["xRec"] = sum(df["t_" + z] * rates[("t", z)] for z in ZONE_NAMES)
    df["xTD"] = df["xRush"] + df["xRec"]
    df["airYards"] = df["t_air"]
    pos = positions()
    df["pos"] = df["playerId"].map(pos["pos"])
    # QBs count only when they dropped back or ran; everyone else needs a carry or a target
    df = df[df["pos"].notna()]
    df = df[(df["carries"] + df["targets"] > 0) | ((df["pos"] == "QB") & (df["dropbacks"] > 0))]
    team = df.groupby(["game_id", "team"])[["xTD", "redCarries", "redTargets", "goalCarries", "goalTargets", "targets", "carries", "tds", "endZone"]].sum()
    team.columns = ["teamXTD", "teamRedC", "teamRedT", "teamGoalC", "teamGoalT", "teamTargets", "teamCarries", "teamTDs", "teamEndZone"]
    df = df.join(team, on=["game_id", "team"])
    share = lambda a, b: a / b.replace(0, np.nan)
    df["xShare"] = share(df["xTD"], df["teamXTD"])
    df["redShare"] = share(df["redCarries"] + df["redTargets"], df["teamRedC"] + df["teamRedT"])
    df["goalShare"] = share(df["goalCarries"] + df["goalTargets"], df["teamGoalC"] + df["teamGoalT"])
    df["targetShare"] = share(df["targets"], df["teamTargets"])
    df["carryShare"] = share(df["carries"], df["teamCarries"])
    df["endZoneShare"] = share(df["endZone"], df["teamEndZone"])
    df = df.fillna({c: 0 for c in ["xShare", "redShare", "goalShare", "targetShare", "carryShare", "endZoneShare"]})
    df = df.join(snapShares(), on=["game_id", "playerId"])
    return df
def recency(sched, columns, halflife):
    # recency-weighted average of each team's earlier games; unplayed games carry the latest value forward
    sched = sched.sort_values(["team", "date"])
    out = sched[["game_id", "team"]].copy()
    for c in columns:
        out[c] = sched.groupby("team")[c].transform(lambda s: s.ewm(halflife=halflife, ignore_na=True).mean().shift(1))
    out[columns] = out.groupby("team")[columns].ffill()
    return out
def teamState(games):
    # offense: pace, red-zone trips and touchdown rate; defense: the same allowed, plus EPA per run and per pass allowed
    tg = loadSeasons("team_games")
    sched = games[["game_id", "team", "opp", "date"]]
    off = sched.merge(tg.drop(columns="opp"), on=["game_id", "team"], how="left")
    off = recency(off, ["plays", "rzTrips", "rzTDs", "rushEPA", "passEPA", "rushPlays", "passPlays"], TEAM_HALFLIFE)
    off["teamRzRate"] = off["rzTDs"] / off["rzTrips"]
    off["teamPassRate"] = off["passPlays"] / off["plays"]
    off = off.rename(columns={"plays": "teamPlays", "rzTrips": "teamRzTrips"})[["game_id", "team", "teamPlays", "teamRzTrips", "teamRzRate", "teamPassRate"]]
    allowed = tg.drop(columns="team").rename(columns={"opp": "team"})
    de = sched.merge(allowed, on=["game_id", "team"], how="left")
    de = recency(de, ["rzTrips", "rzTDs", "rushEPA", "passEPA", "rushPlays", "passPlays"], DEF_HALFLIFE)
    de["oppRzRate"] = de["rzTDs"] / de["rzTrips"]
    de["oppRzTrips"] = de["rzTrips"]
    de["oppRushEPA"] = de["rushEPA"] / de["rushPlays"]
    de["oppPassEPA"] = de["passEPA"] / de["passPlays"]
    de = de.rename(columns={"team": "opp"})[["game_id", "opp", "oppRzRate", "oppRzTrips", "oppRushEPA", "oppPassEPA"]]
    return off, de
def defenseState(df, games):
    # touchdowns and xTD each defense allowed per game to each position, recency weighted over its previous games
    allowed = df.groupby(["game_id", "opp", "pos"])[["tds", "xTD"]].sum().unstack("pos", fill_value=0)
    allowed.columns = [f"{a}_{p}" for a, p in allowed.columns]
    allowed = allowed.reset_index().rename(columns={"opp": "team"})
    sched = games[["game_id", "team", "date"]]
    allowed = sched.merge(allowed, on=["game_id", "team"], how="left")
    value = [c for c in allowed.columns if c.split("_")[0] in ("tds", "xTD")]
    out = recency(allowed, value, DEF_HALFLIFE)
    return out.rename(columns={c: "def_" + c for c in value})
def vacated(df, games):
    # usage left behind by teammates who are not playing: for each team-game, players who appeared in the team's
    # previous three games but have no row in this one (injured, inactive, released). Their average share of the
    # team's expected touchdowns is "vacated", by position, and goes to whoever is left.
    df = df[["game_id", "team", "playerId", "pos", "xShare", "goalShare", "dropbacks", "upcoming", "season", "week"]].assign(dropbacks=lambda d: d["dropbacks"].fillna(0))
    outSet = set()
    for f in sorted(os.listdir(SEASONS)):
        if f.startswith("status_"):
            st = pd.read_csv(SEASONS + f)
            outSet |= set(zip([int(f[7:11])] * len(st), st["week"], st["gsis_id"]))
            lastStatusWeek = {**locals().get("lastStatusWeek", {}), int(f[7:11]): int(st["week"].max())}
    sched = games[["game_id", "team", "date", "season"]].sort_values(["team", "date"])
    sched["n"] = sched.groupby(["team", "season"]).cumcount()
    rows = df.merge(sched[["game_id", "team", "n"]], on=["game_id", "team"])
    played = rows[~rows["upcoming"]]
    out = []
    for (team, season), g in rows.groupby(["team", "season"]):
        hist = played[(played["team"] == team) & (played["season"] == season)]
        for n, game in g.groupby("n"):
            prev = hist[hist["n"].between(n - 3, n - 1)] if not game["upcoming"].any() else hist[hist["n"] >= hist["n"].max() - 2]
            if prev.empty:
                continue
            per = prev.groupby(["playerId", "pos"])[["xShare", "goalShare", "dropbacks"]].sum() / prev["n"].nunique()
            # only teammates who were actually unavailable that week count, the same rule the live board uses
            wk = int(game["week"].iloc[0])
            ids = per.index.get_level_values(0)
            if game["upcoming"].any() and wk > NEXT_WEEK.get(season, wk):
                # weeks after next: injured players may be back, so only season-ending injuries leave usage behind
                out_ = [pid in SEASON_OUT for pid in ids]
            else:
                wk = min(wk, lastStatusWeek.get(season, wk))
                out_ = [(season, wk, pid) in outSet for pid in ids]
            gone = per[(~ids.isin(game["playerId"])) & np.array(out_, dtype=bool)]
            byPos = gone.groupby(level=1)[["xShare", "goalShare"]].sum()
            # share of the team's recent dropbacks taken by quarterbacks who are out: about 1 when the starter is out
            qbOut = gone["dropbacks"].sum() / max(per["dropbacks"].sum(), 1)
            out.append({"game_id": game["game_id"].iloc[0], "team": team, "vacAll": gone["xShare"].sum(), "qbOut": qbOut,
                        **{f"vac_{p}": byPos["xShare"].get(p, 0.0) for p in ("QB", "RB", "WR", "TE")},
                        **{f"vacGoal_{p}": byPos["goalShare"].get(p, 0.0) for p in ("QB", "RB", "WR", "TE")}})
    return pd.DataFrame(out)
ESPN_OUT = {"Out", "Injured Reserve", "Suspension", "Physically Unable to Perform", "Reserve"}
# only a report that says the season is over takes a player off every remaining week; IR and Out are next week only
SEASON_OVER = re.compile(r"season[- ]ending|(rest|remainder) of the (season|year)|out for the (season|year)|for the season", re.I)
SEASON_OUT = set()
NEXT_WEEK = {}
def espnStatus():
    # ESPN injury report matched to nflverse player ids by team and normalised name: {playerId: (status, note)}
    try:
        e = pd.read_csv(RAW + "espn_injuries.csv")
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return {}
    from src.tdmodel.odds import normName, teamAbbr
    e = e[e["status"].notna() & (e["status"] != "Active")]
    e["abbr"] = e["team"].map(teamAbbr)
    e["key"] = e["name"].map(normName)
    names = []
    try:
        r = pd.read_csv(RAW + "weekly_rosters.csv")
        r = r[r["week"] == r["week"].max()]
        names.append(pd.DataFrame({"id": r["gsis_id"], "team": r["team"], "key": r["full_name"].map(normName)}))
    except (FileNotFoundError, pd.errors.EmptyDataError, KeyError):
        pass
    p = pd.read_csv(RAW + "players.csv")
    names.append(pd.DataFrame({"id": p["gsis_id"], "team": p["latest_team"], "key": p["display_name"].map(normName)}))
    lookup = pd.concat(names).dropna().drop_duplicates(["team", "key"])
    m = e.merge(lookup, left_on=["abbr", "key"], right_on=["team", "key"], how="inner")
    return {row["id"]: (row["status"], row["comment"] if isinstance(row["comment"], str) else None, row["date"], row["abbr"]) for _, row in m.iterrows()}
GAME_STATUS = {"Out", "Questionable", "Doubtful"}
def freshESPN(espn, games, season):
    # an Out / Questionable / Doubtful entry posted before the team's last kickoff was about that game, not the next one:
    # ESPN often leaves it up after the player is cleared, so it is dropped (IR, PUP and suspensions are kept)
    last = games[games["played"] & (games["season"] == season)].copy()
    last["kick"] = pd.to_datetime(last["gameday"] + " " + last["gametime"].fillna("13:00"), errors="coerce").dt.tz_localize("America/New_York")
    lastKick = last.groupby("team")["kick"].max()
    keep = {}
    for pid, (st, note, date, team) in espn.items():
        posted = pd.to_datetime(date, utc=True, errors="coerce")
        k = lastKick.get(team)
        if st in GAME_STATUS and k is not None and posted == posted and posted < k:
            continue
        keep[pid] = (st, note)
    return keep
def starterQBs(recent, lastGames, unavailable=()):
    # each team's starting QB: most dropbacks in its latest game among QBs not ruled out; if none of them is available,
    # most dropbacks over the last four games. Backups get no row, so a benched or reserve QB never shows on the board.
    q = recent[recent["pos"] == "QB"].merge(lastGames[["game_id", "team"]], on=["game_id", "team"])
    q = q.assign(db=q["dropbacks"].fillna(0))
    latest = lastGames.sort_values("date").groupby("team")["game_id"].last()
    st = {}
    for team, g in q.groupby("team"):
        g = g[~g["playerId"].isin(unavailable)]
        if g.empty:
            continue
        last = g[g["game_id"] == latest.get(team)]
        pick = last if last["db"].sum() > 0 else g
        st[team] = pick.groupby("playerId")["db"].sum().idxmax()
    return st
def addESPNOuts(espn, season, week):
    # players ESPN has Out or on IR count as unavailable this week, so their usage goes to teammates (see vacated)
    path = f"{SEASONS}status_{season}.csv"
    outs = [pid for pid, (st, _) in espn.items() if st in ESPN_OUT]
    if not outs or not os.path.exists(path):
        return
    st = pd.read_csv(path)
    add = pd.DataFrame({"week": week, "gsis_id": outs, "why": "ESPN"})
    pd.concat([st, add]).drop_duplicates(["week", "gsis_id"]).to_csv(path, index=False)
def upcomingPlayers(df, games):
    # who gets a row for each game left this season: on the latest weekly roster, active, a skill position,
    # with a carry, target or dropback in one of his team's last four games, and not ruled out for next week
    season = currentSeason()
    upcoming = games[(~games["played"]) & (games["season"] == season)]
    if upcoming.empty:
        return pd.DataFrame(), None
    week = int(upcoming["week"].min())
    recent = df[df["season"] == season]
    lastGames = games[games["played"] & (games["season"] == season)].sort_values("date").groupby("team").tail(4)
    inLast4 = set(recent.merge(lastGames[["game_id", "team"]], on=["game_id", "team"])["playerId"])
    pool = recent.sort_values("date").groupby("playerId").agg(name=("name", "last"), team=("team", "last"), pos=("pos", "last")).reset_index()
    # players who missed the last four games only count if the roster says they're active again
    pool["returning"] = ~pool["playerId"].isin(inLast4)
    status = {}
    try:
        rosters = pd.read_csv(RAW + "weekly_rosters.csv")
        rosters = rosters[rosters["week"] == rosters["week"].max()]
        r = rosters.set_index("gsis_id")
        r = r[~r.index.duplicated(keep="last")]
        pool["team"] = pool["playerId"].map(r["team"]).fillna(pool["team"])
        status_ = pool["playerId"].map(r["status"])
        # active players, plus injured-reserve players (RES), who may come back in a later week
        pool["reserve"] = status_ == "RES"
        pool = pool[(status_ == "ACT") | pool["reserve"] | (status_.isna() & ~pool["returning"])]
        pool["fullName"] = pool["playerId"].map(r["full_name"])
    except (pd.errors.EmptyDataError, KeyError):
        pool = pool[~pool["returning"]]
    try:
        injuries = pd.read_csv(RAW + "injuries.csv")
        injuries = injuries[injuries["week"] == week]
        status = injuries.drop_duplicates("gsis_id", keep="last").set_index("gsis_id")["report_status"].to_dict()
    except (pd.errors.EmptyDataError, KeyError):
        pass
    # ESPN's report is fresher than the nflverse file, so it wins for next week; Out, IR and suspensions come off the board
    espn = freshESPN(espnStatus(), games, season)
    for pid, (st, _) in espn.items():
        status[pid] = "Out" if st in ESPN_OUT else st
    addESPNOuts(espn, season, week)
    rows = upcoming.merge(pool, on="team")
    if "reserve" not in rows.columns:
        rows["reserve"] = False
    nextWeek = rows["week"] == week
    rows.loc[nextWeek, "injury"] = rows.loc[nextWeek, "playerId"].map(status)
    rows.loc[nextWeek & rows["reserve"].fillna(False), "injury"] = "Out"
    rows.loc[nextWeek, "injuryNote"] = rows.loc[nextWeek, "playerId"].map(lambda pid: espn.get(pid, (None, None))[1])
    # later weeks: anyone on IR or out now may be back, flagged; only season-ending reports remove a player for good
    later = ~nextWeek
    hurt = {pid for pid, (st, _) in espn.items() if st in ESPN_OUT} | set(rows.loc[rows["reserve"].fillna(False), "playerId"])
    rows.loc[later & rows["playerId"].isin(hurt), "injury"] = "May return"
    SEASON_OUT.clear()
    SEASON_OUT.update(pid for pid, (st, note) in espn.items() if st in ESPN_OUT and isinstance(note, str) and SEASON_OVER.search(note))
    NEXT_WEEK[season] = week
    # backup QBs come off: next week's starter skips anyone ruled out; later weeks assume the healthy starter
    outNow = {pid for pid, s_ in status.items() if s_ == "Out"} | set(rows.loc[rows["reserve"].fillna(False), "playerId"]) | SEASON_OUT
    startNext, startLater = starterQBs(recent, lastGames, outNow), starterQBs(recent, lastGames, SEASON_OUT)
    starter = np.where(nextWeek, rows["team"].map(startNext), rows["team"].map(startLater))
    rows = rows[(rows["pos"] != "QB") | (rows["playerId"] == starter)]
    rows = rows[(rows["injury"] != "Out") & ~rows["playerId"].isin(SEASON_OUT)]
    return rows, week
def buildFeatures():
    games = gameTable()
    df = playerGames()
    meta = games[["game_id", "team", "date", "home", "implied", "oppImplied", "spread", "total_line", "roof", "game_type", "temp", "wind", "rain", "snow", "rainChance", "forecast"]]
    df = df.merge(meta, on=["game_id", "team"], how="left")
    df["upcoming"] = False
    games = estimateLines(games)
    meta = games[["game_id", "team", "date", "home", "implied", "oppImplied", "spread", "total_line", "roof", "game_type", "temp", "wind", "rain", "snow", "rainChance", "forecast", "lineEstimated"]]
    nextRows, week = upcomingPlayers(df, games)
    if len(nextRows):
        nextRows = nextRows.assign(upcoming=True)
        df = pd.concat([df, nextRows[["game_id", "team", "opp", "playerId", "name", "pos", "season", "week", "date", "home", "implied", "oppImplied",
                                      "spread", "total_line", "roof", "game_type", "temp", "wind", "rain", "snow", "rainChance", "forecast", "lineEstimated", "upcoming", "injury", "injuryNote", "fullName", "returning"]]], ignore_index=True)
    df = df.sort_values(["playerId", "date"]).reset_index(drop=True)
    # each upcoming game reads the player's state after his last played game, so future weeks share the same usage averages
    df["anchor"] = (~df["upcoming"]).astype(int).groupby(df["playerId"]).cumsum()
    played = df[~df["upcoming"]]
    grouped = played.groupby("playerId")
    new = {"priorGames": grouped.cumcount()}
    for h in HALFLIVES:
        for c in USAGE:
            new[f"{c}{h}"] = grouped[c].transform(lambda s: s.ewm(halflife=h, ignore_na=True).mean())
    seasonGroup = played.groupby(["playerId", "season"])
    new["seasonTDs"] = seasonGroup["tds"].cumsum()
    new["seasonGames"] = seasonGroup.cumcount() + 1
    after = pd.DataFrame(new, index=played.index)
    after["priorGames"] += 1
    after[["playerId", "anchor", "season"]] = played[["playerId", "anchor", "season"]]
    # a row's features are the state after the player's previous game: anchor - 1 for played rows, anchor for upcoming rows
    key = df[["playerId", "anchor"]].copy()
    key["anchor"] = np.where(df["upcoming"], df["anchor"], df["anchor"] - 1)
    state = key.merge(after, on=["playerId", "anchor"], how="left", suffixes=("", "_s"))
    state.index = df.index
    for c in after.columns:
        if c not in ("playerId", "anchor", "season"):
            df[c] = state[c]
    # season-to-date numbers reset when the season turns over
    newSeason = state["season"] != df["season"]
    df.loc[newSeason, ["seasonTDs", "seasonGames"]] = 0
    df[["priorGames", "seasonTDs", "seasonGames"]] = df[["priorGames", "seasonTDs", "seasonGames"]].fillna(0)
    defense = defenseState(df[~df["upcoming"]], games).rename(columns={"team": "opp"})
    df = df.merge(defense, on=["game_id", "opp"], how="left")
    for p in ("QB", "RB", "WR", "TE"):
        mask = df["pos"] == p
        df.loc[mask, "oppTDsAllowed"] = df.loc[mask, f"def_tds_{p}"]
        df.loc[mask, "oppXTDAllowed"] = df.loc[mask, f"def_xTD_{p}"]
    df = df.drop(columns=[c for c in df.columns if c.startswith("def_")])
    vac = vacated(df, games)
    df = df.merge(vac, on=["game_id", "team"], how="left")
    for p in ("QB", "RB", "WR", "TE"):
        mask = df["pos"] == p
        df.loc[mask, "vacPos"] = df.loc[mask, f"vac_{p}"]
        df.loc[mask, "vacGoalPos"] = df.loc[mask, f"vacGoal_{p}"]
    # who left: names of the biggest absent teammates are worked out at export time
    df = df.drop(columns=[c for c in df.columns if c.startswith("vac_") or c.startswith("vacGoal_")])
    off, de = teamState(games)
    df = df.merge(off, on=["game_id", "team"], how="left").merge(de, on=["game_id", "opp"], how="left")
    df["anyTD"] = (df["tds"] > 0).astype(float).where(~df["upcoming"])
    df = df.copy()
    df.to_csv(DATA + "features.csv", index=False)
    print(f"Features: {len(df)} player games, {int(df['upcoming'].sum())} upcoming rows from week {week}")
    return df
if __name__ == "__main__":
    buildFeatures()
