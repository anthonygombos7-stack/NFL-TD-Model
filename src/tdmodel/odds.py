import os
import re
import json
import datetime
import requests
import pandas as pd
from src.tdmodel.download import RAW
# live anytime touchdown prices from The Odds API (the-odds-api.com): FanDuel plus every other US sportsbook, matched to
# the model's players. Asking for all US books costs the same 1 credit per game as FanDuel alone (credits count markets x
# regions, not books), which gives a market consensus, the best price and line movement for free.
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
def fetchBooks(key, days=8):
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
                                                                     "oddsFormat": "american"}, timeout=60)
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
                    prices.append({"player": player, "price": o.get("price"), "book": book.get("key"), "bookName": book.get("title"),
                                   "home": home, "away": away, "updated": market.get("last_update")})
    return prices, remaining
def updateOdds():
    key = os.environ.get("ODDS_API_KEY", "").strip()
    hours = float(os.environ.get("ODDS_REFRESH_HOURS", "24") or 24)
    old = previous()
    if not key:
        print("Odds: no ODDS_API_KEY set, FanDuel prices are typed in by hand")
        return old
    if old and old.get("fetched") and old.get("version") == 2:
        age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(old["fetched"])
        if age < datetime.timedelta(hours=hours) - datetime.timedelta(minutes=10):
            print(f"Odds: reusing FanDuel prices from {old['fetched']} (refresh every {hours:g}h)")
            with open(OUTPUT, "w") as f:
                json.dump(old, f)
            return old
    try:
        prices, remaining = fetchBooks(key)
    except requests.RequestException as error:
        print("Odds: fetch failed, keeping previous prices", error)
        return old
    fetched = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    data = {"version": 2, "fetched": fetched, "remaining": remaining, "prices": prices,
            "history": addHistory(old.get("history", {}) if old else {}, prices, fetched)}
    with open(OUTPUT, "w") as f:
        json.dump(data, f)
    books = len({p["book"] for p in prices})
    print(f"Odds: {len(prices)} anytime TD prices from {books} books ({sum(p['book'] == 'fanduel' for p in prices)} FanDuel), {remaining} credits left")
    return data
def implied(price):
    price = float(price)
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)
def summarise(rows):
    # one player's prices across books: FanDuel's, the market median chance of the other books (book margin included),
    # and the best price on offer
    fd = rows.loc[rows["book"] == "fanduel", "price"]
    others = rows[rows["book"] != "fanduel"]
    best = rows.loc[rows["price"].astype(float).idxmax()]
    return {"fd": int(fd.iloc[0]) if len(fd) else None,
            "mkt": float(others["price"].map(implied).median()) if len(others) else None,
            "n": int(rows["book"].nunique()),
            "best": [int(best["price"]), str(best.get("bookName") or best["book"])]}
def addHistory(history, prices, fetched, keep=30):
    # each refresh adds FanDuel's price and the market chance per player, so the site can show how prices moved
    table = pd.DataFrame(prices)
    if table.empty:
        return history
    table["key"] = table["away"].astype(str) + "@" + table["home"].astype(str) + "|" + table["player"].map(normName)
    for key, rows in table.groupby("key"):
        sm = summarise(rows)
        history.setdefault(key, []).append([fetched, sm["fd"], None if sm["mkt"] is None else round(sm["mkt"], 4)])
        history[key] = history[key][-keep:]
    # drop players whose games are no longer listed
    live = set(table["key"])
    return {k: v for k, v in history.items() if k in live}
def matchOdds(pred, odds):
    # attach prices to each upcoming prediction row by matchup + normalised name (falls back to last name + first initial)
    if not odds or not odds.get("prices"):
        return {}
    table = pd.DataFrame(odds["prices"])
    if "book" not in table.columns:
        table["book"] = "fanduel"
    table["key"] = table["player"].map(normName)
    history = odds.get("history", {})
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
        if hit.empty or hit["key"].nunique() > 1:
            continue
        sm = summarise(hit)
        first = hit.iloc[0]
        hist = history.get(f"{first['away']}@{first['home']}|{first['key']}", [])
        if len(hist) > 1:
            sm["open"] = hist[0][1:]
            sm["openAt"] = hist[0][0]
        out[(r["game_id"], r["playerId"])] = sm
    return out
if __name__ == "__main__":
    updateOdds()
