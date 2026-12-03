import os
import re
import json
import datetime
import requests
import pandas as pd
from src.tdmodel.download import RAW
# live FanDuel anytime touchdown prices from The Odds API (the-odds-api.com), matched to the model's players
# needs the ODDS_API_KEY secret. Each game costs 1 credit per refresh (one market, one region, FanDuel only), so the
# refresh interval is set by ODDS_REFRESH_HOURS (default 24, which fits the free 500-credit plan; 1 needs a paid plan).
# Between refreshes the previous prices are reused from the live site's odds.json, so hourly site updates cost nothing.
API = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
LIVE_ODDS = "https://anthonygombos7-stack.github.io/NFL-TD-Model/odds.json"
OUTPUT = "webapp/odds.json"
MARKET = "player_anytime_td"
NICKNAMES = {
    "Cardinals": "ARI", "Falcons": "ATL", "Ravens": "BAL", "Bills": "BUF", "Panthers": "CAR", "Bears": "CHI", "Bengals": "CIN",
    "Browns": "CLE", "Cowboys": "DAL", "Broncos": "DEN", "Lions": "DET", "Packers": "GB", "Texans": "HOU", "Colts": "IND",
    "Jaguars": "JAX", "Chiefs": "KC", "Rams": "LA", "Chargers": "LAC", "Raiders": "LV", "Dolphins": "MIA", "Vikings": "MIN",
    "Patriots": "NE", "Saints": "NO", "Giants": "NYG", "Jets": "NYJ", "Eagles": "PHI", "Steelers": "PIT", "Seahawks": "SEA",
    "49ers": "SF", "Buccaneers": "TB", "Titans": "TEN", "Commanders": "WAS",
}
def teamAbbr(full):
    return NICKNAMES.get(str(full).split()[-1])
def normName(name):
    # "Kenneth Walker III" / "Kenneth Walker" / "K. Walker" all become comparable keys
    n = re.sub(r"[.'’\-]", " ", str(name).lower())
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", n)
    return " ".join(n.split())
def previous():
    try:
        r = requests.get(LIVE_ODDS, timeout=30)
        if r.ok:
            return r.json()
    except (requests.RequestException, ValueError):
        pass
    if os.path.exists(OUTPUT):
        with open(OUTPUT) as f:
            return json.load(f)
    return None
def fetchFanDuel(key, days=8):
    now = datetime.datetime.now(datetime.timezone.utc)
    events = requests.get(f"{API}/events", params={"apiKey": key}, timeout=60)
    events.raise_for_status()
    prices, remaining = [], None
    for ev in events.json():
        start = datetime.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
        # only games still to start within the window, so credits aren't spent on finished or far-off games
        if not (now < start < now + datetime.timedelta(days=days)):
            continue
        r = requests.get(f"{API}/events/{ev['id']}/odds", params={"apiKey": key, "regions": "us", "markets": MARKET,
                                                                     "bookmakers": "fanduel", "oddsFormat": "american"}, timeout=60)
        remaining = r.headers.get("x-requests-remaining", remaining)
        if r.status_code in (401, 429):
            print("  odds stopped:", r.status_code, r.text[:200])
            break
        if not r.ok:
            continue
        home, away = teamAbbr(ev["home_team"]), teamAbbr(ev["away_team"])
        for book in r.json().get("bookmakers", []):
            for market in book.get("markets", []):
                if market.get("key") != MARKET:
                    continue
                for o in market.get("outcomes", []):
                    # anytime TD outcomes carry the player in "description" (name is "Yes"); some feeds put the player in "name"
                    player = o.get("description") or o.get("name")
                    if not player or str(o.get("name", "")).lower() == "no":
                        continue
                    prices.append({"player": player, "price": o.get("price"), "home": home, "away": away, "updated": market.get("last_update")})
    return prices, remaining
def updateOdds():
    key = os.environ.get("ODDS_API_KEY", "").strip()
    hours = float(os.environ.get("ODDS_REFRESH_HOURS", "24") or 24)
    old = previous()
    if not key:
        print("Odds: no ODDS_API_KEY set, FanDuel prices are typed in by hand")
        return old
    if old and old.get("fetched"):
        age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(old["fetched"])
        if age < datetime.timedelta(hours=hours) - datetime.timedelta(minutes=10):
            print(f"Odds: reusing FanDuel prices from {old['fetched']} (refresh every {hours:g}h)")
            with open(OUTPUT, "w") as f:
                json.dump(old, f)
            return old
    try:
        prices, remaining = fetchFanDuel(key)
    except requests.RequestException as error:
        print("Odds: fetch failed, keeping previous prices", error)
        return old
    data = {"fetched": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "remaining": remaining, "prices": prices}
    with open(OUTPUT, "w") as f:
        json.dump(data, f)
    print(f"Odds: {len(prices)} FanDuel anytime TD prices, {remaining} credits left")
    return data
def matchOdds(pred, odds):
    # attach a FanDuel price to each prediction row by team + normalised name (falls back to last name + first initial)
    if not odds or not odds.get("prices"):
        return {}
    table = pd.DataFrame(odds["prices"])
    table["key"] = table["player"].map(normName)
    out = {}
    rows = pred[pred["upcoming"] == True]
    for _, r in rows.iterrows():
        # the same matchup, so a player's price only lands on the game it was posted for
        g = table[((table["home"] == r["team"]) & (table["away"] == r["opp"])) | ((table["home"] == r["opp"]) & (table["away"] == r["team"]))]
        if g.empty:
            continue
        full = normName(r.get("fullName") if isinstance(r.get("fullName"), str) else r["name"])
        hit = g[g["key"] == full]
        if hit.empty:
            parts = full.split()
            if len(parts) >= 2:
                hit = g[g["key"].map(lambda k: k.split()[-1:] == parts[-1:] and k[:1] == parts[0][:1])]
        if len(hit) == 1 or (len(hit) > 1 and hit["price"].nunique() == 1):
            out[(r["game_id"], r["playerId"])] = int(hit["price"].iloc[0])
    return out
if __name__ == "__main__":
    updateOdds()
