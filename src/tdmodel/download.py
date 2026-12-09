import io
import os
import datetime
import requests
import numpy as np
import pandas as pd
# downloads nflverse data and boils each season's play-by-play down to one small file kept in the repo:
#   data/seasons/player_games_{season}.csv   one row per player per game: carries and targets by field zone, touchdowns scored
# plus, refreshed every run: the schedule (with Vegas spread and total), player positions, weekly rosters and the injury report
# finished seasons are only downloaded once, the current season is refreshed every run
DATA = "data/"
RAW = DATA + "raw/"
SEASONS = DATA + "seasons/"
FIRST_PBP_SEASON = 2012
RELEASE = "https://github.com/nflverse/nflverse-data/releases/download/"
GAMES_URL = RELEASE + "schedules/games.csv"
# field zones by yards from the end zone; touchdown odds rise steeply inside the 5
ZONES = [(1, 2, "z2"), (3, 5, "z5"), (6, 10, "z10"), (11, 20, "z20"), (21, 40, "z40"), (41, 99, "z99")]
ZONE_NAMES = [z[2] for z in ZONES]
PBP_COLUMNS = ["game_id", "season", "week", "season_type", "posteam", "defteam", "play_type", "rush", "pass", "yardline_100",
               "rusher_player_id", "rusher_player_name", "receiver_player_id", "receiver_player_name",
               "passer_player_id", "passer_player_name", "qb_dropback", "qb_kneel", "qb_spike", "two_point_attempt",
               "rush_touchdown", "pass_touchdown", "td_player_id", "td_player_name", "td_team", "air_yards", "fixed_drive", "epa", "touchdown",
               # player props (props.py)
               "rush_attempt", "pass_attempt", "complete_pass", "receiving_yards", "rushing_yards", "qb_scramble", "home_team",
               "spread_line", "total_line", "wind", "temp", "roof", "pass_oe"]
def fetch(url):
    for attempt in range(3):
        try:
            response = requests.get(url, timeout=180)
            response.raise_for_status()
            return response.content
        except requests.RequestException as error:
            print("  retrying", url, error)
    raise RuntimeError("Could not download " + url)
def currentSeason():
    # the NFL season starts in September, so January to August still belong to the previous season
    today = datetime.date.today()
    return today.year if today.month >= 9 else today.year - 1
def zoneOf(yardline):
    zone = pd.Series("z99", index=yardline.index)
    for low, high, name in reversed(ZONES):
        zone[yardline.between(low, high)] = name
    return zone
def reduceSeason(pbp):
    plays = pbp[(pbp["two_point_attempt"] != 1) & (pbp["qb_kneel"] != 1) & (pbp["qb_spike"] != 1) & pbp["yardline_100"].notna()].copy()
    plays["zone"] = zoneOf(plays["yardline_100"])
    # carries (designed runs and scrambles) and targets (every pass thrown at a receiver, caught or not)
    carries = plays[(plays["rush"] == 1) & plays["rusher_player_id"].notna()]
    targets = plays[(plays["pass"] == 1) & plays["receiver_player_id"].notna()]
    rows = []
    for frame, idCol, nameCol, kind, tdCol in ((carries, "rusher_player_id", "rusher_player_name", "c", "rush_touchdown"),
                                               (targets, "receiver_player_id", "receiver_player_name", "t", "pass_touchdown")):
        counts = frame.pivot_table(index=["game_id", "posteam", "defteam", idCol], columns="zone", values="play_type",
                                   aggfunc="size", fill_value=0)
        counts = counts.reindex(columns=ZONE_NAMES, fill_value=0)
        counts.columns = [kind + "_" + z for z in counts.columns]
        names = frame.groupby(["game_id", "posteam", "defteam", idCol])[nameCol].last().rename("name")
        airYards = frame.groupby(["game_id", "posteam", "defteam", idCol])["air_yards"].sum().rename(kind + "_air")
        counts = counts.join(names).join(airYards)
        if kind == "t":
            # end-zone targets: the pass was thrown at or past the goal line
            endZone = (frame["air_yards"] >= frame["yardline_100"]).groupby([frame["game_id"], frame["posteam"], frame["defteam"], frame[idCol]]).sum()
            counts = counts.join(endZone.rename("t_ez"))
        counts.index = counts.index.set_names(["game_id", "team", "opp", "playerId"])
        rows.append(counts)
    # dropbacks, so a starting QB with no runs still counts as playing
    drops = plays[(plays["qb_dropback"] == 1) & plays["passer_player_id"].notna()]
    dropbacks = drops.groupby(["game_id", "posteam", "defteam", "passer_player_id"]).size().rename("dropbacks")
    dropbacks.index = dropbacks.index.set_names(["game_id", "team", "opp", "playerId"])
    dropNames = drops.groupby(["game_id", "posteam", "defteam", "passer_player_id"])["passer_player_name"].last().rename("name")
    dropNames.index = dropbacks.index
    player = rows[0].join(rows[1], how="outer", lsuffix="", rsuffix="_t")
    player["name"] = player["name"].fillna(player.pop("name_t"))
    player = player.join(dropbacks, how="outer")
    player["name"] = player["name"].fillna(dropNames.reindex(player.index))
    # touchdowns: anything the player scored himself (rushing, receiving, returns, fumble recoveries), passing TDs do not count
    tds = pbp[pbp["td_player_id"].notna() & (pbp["two_point_attempt"] != 1)]
    tds = tds[tds["td_team"] == tds["posteam"]]
    scored = tds.groupby(["game_id", "td_player_id"]).size().rename("tds")
    scored.index = scored.index.set_names(["game_id", "playerId"])
    player = player.reset_index()
    player = player.merge(scored.reset_index(), on=["game_id", "playerId"], how="left")
    numeric = [c for c in player.columns if c not in ("game_id", "team", "opp", "playerId", "name")]
    player[numeric] = player[numeric].fillna(0)
    # league touchdown rate by zone this season, the base rate behind expected touchdowns (xTD)
    league = []
    for frame, kind, tdCol in ((carries, "c", "rush_touchdown"), (targets, "t", "pass_touchdown")):
        g = frame.groupby("zone")[tdCol].agg(["size", "sum"]).reindex(ZONE_NAMES, fill_value=0)
        for zone, r in g.iterrows():
            league.append({"kind": kind, "zone": zone, "opps": int(r["size"]), "tds": int(r["sum"])})
    meta = pbp.groupby("game_id")[["season", "week", "season_type"]].first().reset_index()
    player = player.merge(meta, on="game_id")
    return player, pd.DataFrame(league), reduceTeams(plays)
def reduceTeams(plays):
    # per team per game: pace, red-zone trips and how many became touchdowns, and EPA per run and pass
    plays = plays[(plays["rush"] == 1) | (plays["pass"] == 1)].copy()
    plays["rushEPA"] = plays["epa"] * plays["rush"]
    plays["passEPA"] = plays["epa"] * plays["pass"]
    team = plays.groupby(["game_id", "posteam", "defteam"]).agg(plays=("epa", "size"), rushPlays=("rush", "sum"), passPlays=("pass", "sum"),
                                                              rushEPA=("rushEPA", "sum"), passEPA=("passEPA", "sum"))
    drives = plays.groupby(["game_id", "posteam", "defteam", "fixed_drive"]).agg(minYard=("yardline_100", "min"), td=("touchdown", "max"))
    red = drives[drives["minYard"] <= 20].groupby(level=[0, 1, 2]).agg(rzTrips=("td", "size"), rzTDs=("td", "sum"))
    team = team.join(red).fillna({"rzTrips": 0, "rzTDs": 0})
    team.index = team.index.set_names(["game_id", "team", "opp"])
    return team.reset_index()
def downloadSeason(season):
    os.makedirs(SEASONS, exist_ok=True)
    pbp = pd.read_parquet(io.BytesIO(fetch(f"{RELEASE}pbp/play_by_play_{season}.parquet")), columns=PBP_COLUMNS)
    player, league, team = reduceSeason(pbp)
    from src.tdmodel.props import reduceProps
    reduceProps(pbp, season)
    player.round(2).to_csv(f"{SEASONS}player_games_{season}.csv", index=False)
    team.round(3).to_csv(f"{SEASONS}team_games_{season}.csv", index=False)
    downloadSnaps(season)
    downloadStatus(season)
    league.assign(season=season).to_csv(f"{SEASONS}zone_rates_{season}.csv", index=False)
    print(f"Play-by-play {season}: {player['game_id'].nunique()} games, {len(player)} player games")
def downloadStatus(season):
    # who was unavailable each week: ruled Out on the injury report, or not on the active roster (IR, practice squad, cut)
    rows = []
    try:
        r = pd.read_parquet(io.BytesIO(fetch(f"{RELEASE}weekly_rosters/roster_weekly_{season}.parquet")), columns=["week", "gsis_id", "status"])
        r = r[r["status"] != "ACT"].dropna(subset=["gsis_id"])
        rows.append(r.rename(columns={"status": "why"}))
    except RuntimeError:
        pass
    try:
        i = pd.read_parquet(io.BytesIO(fetch(f"{RELEASE}injuries/injuries_{season}.parquet")), columns=["week", "gsis_id", "report_status"])
        i = i[i["report_status"] == "Out"].dropna(subset=["gsis_id"])
        rows.append(i.rename(columns={"report_status": "why"}))
    except RuntimeError:
        pass
    if rows:
        pd.concat(rows).drop_duplicates(["week", "gsis_id"]).to_csv(f"{SEASONS}status_{season}.csv", index=False)
def downloadSnaps(season):
    # offensive snap share per player per game (Pro Football Reference ids, matched to nflverse ids through the players file)
    try:
        snaps = pd.read_parquet(io.BytesIO(fetch(f"{RELEASE}snap_counts/snap_counts_{season}.parquet")),
                                columns=["game_id", "pfr_player_id", "offense_pct", "offense_snaps"])
        snaps[snaps["offense_snaps"] > 0].to_csv(f"{SEASONS}snaps_{season}.csv", index=False)
    except RuntimeError:
        print("  no snap counts for", season)
ESPN_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries"
def downloadESPNInjuries():
    # ESPN's league-wide injury report: updated within minutes of team reports and beat-writer news, unlike the
    # nflverse injury file, which lags by up to a day. Saved as one row per listed player.
    import json as _json
    try:
        data = _json.loads(fetch(ESPN_INJURIES))
    except (RuntimeError, ValueError) as error:
        print("  ESPN injuries unavailable", error)
        return
    rows = []
    for team in data.get("injuries", []):
        for i in team.get("injuries", []):
            a = i.get("athlete", {})
            rows.append({"team": team.get("displayName"), "name": a.get("displayName"), "position": (a.get("position") or {}).get("abbreviation"),
                         "status": i.get("status"), "date": i.get("date"), "comment": i.get("shortComment")})
    pd.DataFrame(rows).to_csv(RAW + "espn_injuries.csv", index=False)
    print(f"ESPN injuries: {len(rows)} players listed")
def downloadSupport(season):
    os.makedirs(RAW, exist_ok=True)
    open(RAW + "games.csv", "wb").write(fetch(GAMES_URL))
    players = pd.read_parquet(io.BytesIO(fetch(RELEASE + "players/players.parquet")))
    players[["gsis_id", "pfr_id", "display_name", "position", "latest_team", "status", "years_of_experience", "draft_round", "draft_pick"]].to_csv(RAW + "players.csv", index=False)
    # the current season's advanced stats, for the player reports: Next Gen Stats, PFR contact and drop stats, FTN charting
    for name, url in (("weekly_rosters", f"weekly_rosters/roster_weekly_{season}.parquet"), ("injuries", f"injuries/injuries_{season}.parquet"),
                      ("ngs_rushing", "nextgen_stats/ngs_rushing.parquet"), ("ngs_receiving", "nextgen_stats/ngs_receiving.parquet"),
                      ("pfr_rush", f"pfr_advstats/advstats_week_rush_{season}.parquet"), ("pfr_rec", f"pfr_advstats/advstats_week_rec_{season}.parquet")):
        try:
            frame = pd.read_parquet(io.BytesIO(fetch(RELEASE + url)))
            if "season" in frame.columns:
                frame = frame[frame["season"] == season]
            frame.to_csv(RAW + name + ".csv", index=False)
        except RuntimeError:
            # early in the season these files may not exist yet
            pd.DataFrame().to_csv(RAW + name + ".csv", index=False)
    downloadESPNInjuries()
    print("Downloaded schedule, players, rosters and injuries")
def loadGames():
    return pd.read_csv(RAW + "games.csv")
def downloadAll(refreshAll=False):
    season = currentSeason()
    downloadSupport(season)
    games = loadGames()
    played = games[games["home_score"].notna()]
    latest = int(played["season"].max()) if len(played) else season - 1
    for year in range(FIRST_PBP_SEASON, latest + 1):
        if refreshAll or year >= latest or not os.path.exists(f"{SEASONS}team_games_{year}.csv"):
            downloadSeason(year)
        elif not os.path.exists(f"{SEASONS}status_{year}.csv"):
            downloadStatus(year)
def loadSeasons(kind):
    files = sorted(f for f in os.listdir(SEASONS) if f.startswith(kind + "_"))
    return pd.concat([pd.read_csv(SEASONS + f) for f in files], ignore_index=True)
if __name__ == "__main__":
    downloadAll()
