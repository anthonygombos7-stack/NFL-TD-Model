import os
import re
import json
import datetime
import requests
import pandas as pd
from zoneinfo import ZoneInfo
# live anytime and first touchdown prices from The Odds API (the-odds-api.com): FanDuel plus every other US sportsbook,
# matched to the model's players. Asking for all US books costs the same as FanDuel alone (credits count markets x regions,
# not books), which gives a market consensus, the best price and line movement for free.
#
# Refreshes run on a fixed schedule (Eastern time) so the free 500-credit plan goes where it matters:
#   Tuesday 7 AM    opening prices, every game in the next 8 days            anytime            ~1 credit a game
#   Friday 10 AM    every game still to come                                 anytime            ~1 credit a game
#   Sunday 11 AM    Sunday and Sunday night games (the near-kickoff price)   anytime + first TD + 2+ TD ~3 credits a game
#   Thu, Sat, Mon 5 PM  that night's games                                   anytime + first TD + 2+ TD ~3 credits a game
# About 75-90 credits a week. A missed hourly run catches up within 6 hours. Self-heal: if no stored price belongs to a
# game still to come, a fetch is forced (at most once every 3 hours), so the board is never left unpriced for long. Setting ODDS_REFRESH_HOURS (for example 1
# on a paid plan) switches back to refreshing every N hours. Between refreshes the previous prices are reused from the
# live site's odds.json, so the hourly site updates cost nothing.
API = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
LIVE_ODDS = "https://anthonygombos7-stack.github.io/NFL-TD-Model/odds.json"
OUTPUT = "webapp/odds.json"
ANYTIME = "player_anytime_td"
FIRST = "player_1st_td"
# 2+ touchdowns: the Over 1.5 line of the TD scorer over/under market (added Dec 2026 with the near-kickoff first-TD pulls, ~1 credit a game)
TWO = "player_tds_over"
EASTERN = ZoneInfo("America/New_York")
# (weekday Mon=0, hour ET, name, window in days ahead, include first TD)
SLOTS = [(1, 7, "open", 8, False), (4, 10, "midweek", 5, False), (6, 11, "sunday", 1.1, True),
         (3, 17, "thursday", 0.4, True), (5, 17, "saturday", 0.4, True), (0, 17, "monday", 0.4, True)]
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
def implied(price):
    price = float(price)
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)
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
def dueSlot(now, done):
    # the most recent scheduled refresh in the last 6 hours that hasn't run yet (keyed by its date, so each runs once)
    local = now.astimezone(EASTERN)
    for back in range(0, 7):
        t = local - datetime.timedelta(hours=back)
        for wd, hour, name, days, first in SLOTS:
            if t.weekday() == wd and t.hour == hour:
                key = f"{t.date()}-{name}"
                if key not in done:
                    return key, days, first
    return None
def started(p, now):
    return bool(p.get("start")) and datetime.datetime.fromisoformat(p["start"].replace("Z", "+00:00")) <= now
def upcomingPriced(odds, now):
    return any(not started(p, now) for p in odds.get("prices", []) if p.get("start"))
def fetchBooks(key, days, withFirst):
    now = datetime.datetime.now(datetime.timezone.utc)
    events = requests.get(f"{API}/events", params={"apiKey": key}, timeout=60)
    events.raise_for_status()
    prices, remaining, games = [], None, []
    markets = f"{ANYTIME},{FIRST},{TWO}" if withFirst else ANYTIME
    for ev in events.json():
        start = datetime.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
        # only games still to start within the window, so credits aren't spent on finished or far-off games
        if not (now < start < now + datetime.timedelta(days=days)):
            continue
        r = requests.get(f"{API}/events/{ev['id']}/odds", params={"apiKey": key, "regions": "us", "markets": markets,
                                                                     "oddsFormat": "american"}, timeout=60)
        remaining = r.headers.get("x-requests-remaining", remaining)
        if r.status_code in (401, 429):
            print("  odds stopped:", r.status_code, r.text[:200])
            break
        if not r.ok:
            continue
        home, away = teamAbbr(ev["home_team"]), teamAbbr(ev["away_team"])
        games.append(f"{away}@{home}")
        for book in r.json().get("bookmakers", []):
            for market in book.get("markets", []):
                if market.get("key") not in (ANYTIME, FIRST, TWO):
                    continue
                for o in market.get("outcomes", []):
                    # touchdown scorer outcomes carry the player in "description" (name is "Yes"); some feeds put him in "name"
                    player = o.get("description") or o.get("name")
                    if not player or str(o.get("name", "")).lower() in ("no", "under"):
                        continue
                    # 2+ TDs is the Over 1.5 line only
                    if market["key"] == TWO and float(o.get("point") or 0) != 1.5:
                        continue
                    prices.append({"player": player, "price": o.get("price"), "book": book.get("key"), "bookName": book.get("title"),
                                   "market": market["key"], "home": home, "away": away, "start": ev["commence_time"],
                                   "updated": market.get("last_update")})
    return prices, remaining, games
def updateOdds():
    key = os.environ.get("ODDS_API_KEY", "").strip()
    every = os.environ.get("ODDS_REFRESH_HOURS", "").strip()
    old = previous() or {}
    if old.get("version") != 3:
        old = {"prices": [p | {"market": p.get("market", ANYTIME)} for p in old.get("prices", [])], "history": old.get("history", {}),
               "fetched": old.get("fetched"), "remaining": old.get("remaining"), "slots": {}}
    if not key:
        print("Odds: no ODDS_API_KEY set, FanDuel prices are typed in by hand")
        return old if old.get("prices") else None
    now = datetime.datetime.now(datetime.timezone.utc)
    done = old.get("slots", {})
    if every and every not in ("0", "24"):
        age = now - datetime.datetime.fromisoformat(old["fetched"]) if old.get("fetched") else datetime.timedelta(days=99)
        slot = (f"every-{now.isoformat(timespec='minutes')}", 8, True) if age >= datetime.timedelta(hours=float(every)) - datetime.timedelta(minutes=10) else None
    else:
        slot = dueSlot(now, done) or (("first-fetch", 8, False) if not old.get("prices") else None)
        if not slot and not upcomingPriced(old, now):
            age = now - datetime.datetime.fromisoformat(old["fetched"]) if old.get("fetched") else datetime.timedelta(days=99)
            if age >= datetime.timedelta(hours=3):
                slot = (f"{now.astimezone(EASTERN).date()}-selfheal-{now.hour}", 8, False)
                print("Odds: no prices for any game still to come, forcing a refresh")
    if not slot:
        # drop prices for games that have kicked off, so they can never attach to a later game
        old["prices"] = [p for p in old.get("prices", []) if not started(p, now)]
        print(f"Odds: no refresh due, reusing prices from {old.get('fetched')}")
        with open(OUTPUT, "w") as f:
            json.dump(old, f)
        return old
    name, days, withFirst = slot
    try:
        prices, remaining, games = fetchBooks(key, days, withFirst)
    except requests.RequestException as error:
        print("Odds: fetch failed, keeping previous prices", error)
        return old
    if withFirst:  # near-kickoff slots: also log FanDuel's prop lines for grading the props model (prop_lines.py)
        try:
            from .prop_lines import logLines
            remaining = logLines(key, days, remaining, teamAbbr, now)
        except (requests.RequestException, ValueError, OSError) as error:
            print("Prop lines: failed, TD odds unaffected", error)
    fetched = now.isoformat(timespec="seconds")
    # replace prices only for the games just fetched (and drop games that have started); keep the rest
    refreshed = {(g, m) for g in games for m in ([ANYTIME, FIRST, TWO] if withFirst else [ANYTIME])}
    keep = [p for p in old.get("prices", []) if (f"{p['away']}@{p['home']}", p.get("market", ANYTIME)) not in refreshed
            and (not p.get("start") or datetime.datetime.fromisoformat(p["start"].replace("Z", "+00:00")) > now)]
    data = {"version": 3, "fetched": fetched, "remaining": remaining, "prices": keep + prices,
            "history": addHistory(old.get("history", {}), [p for p in prices if p["market"] == ANYTIME], fetched),
            "slots": {k: v for k, v in list({**done, name: fetched}.items())[-40:]}}
    with open(OUTPUT, "w") as f:
        json.dump(data, f)
    books = len({p["book"] for p in prices})
    first = sum(p["market"] == FIRST for p in prices)
    print(f"Odds ({name}): {len(prices)} prices for {len(games)} games from {books} books ({first} first-TD), {remaining} credits left")
    return data
def summarise(rows):
    # one player's anytime prices across books: FanDuel's, the market median chance of the other books (book margin
    # included) and the best price on offer
    fd = rows.loc[rows["book"] == "fanduel", "price"]
    others = rows[rows["book"] != "fanduel"]
    best = rows.loc[rows["price"].astype(float).idxmax()]
    # every book's price, best first
    books = sorted(((str(b.get("bookName") or b["book"]), int(b["price"])) for _, b in rows.drop_duplicates("book").iterrows()), key=lambda x: -x[1])
    return {"fd": int(fd.iloc[0]) if len(fd) else None,
            "books": books,
            "mkt": float(others["price"].map(implied).median()) if len(others) else None,
            "n": int(rows["book"].nunique()),
            "best": [int(best["price"]), str(best.get("bookName") or best["book"])],
            # spread of the other books' implied chances, to spot a stale FanDuel line sitting outside all of them
            "range": [round(float(others["price"].map(implied).min()), 4), round(float(others["price"].map(implied).max()), 4)] if len(others) else None}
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
    return {k: v[-keep:] for k, v in history.items()}
def findPlayer(g, r):
    full = normName(r.get("fullName") if isinstance(r.get("fullName"), str) else r["name"])
    hit = g[g["key"] == full]
    if hit.empty:
        parts = full.split()
        if len(parts) >= 2:
            hit = g[g["key"].map(lambda k: k.split()[-1:] == parts[-1:] and k[:1] == parts[0][:1])]
    return hit if not hit.empty and hit["key"].nunique() == 1 else None
def matchOdds(pred, odds):
    # attach prices to each upcoming prediction row by matchup + normalised name (falls back to last name + first initial)
    if not odds or not odds.get("prices"):
        return {}
    table = pd.DataFrame(odds["prices"])
    for col, default in (("book", "fanduel"), ("market", ANYTIME)):
        if col not in table.columns:
            table[col] = default
    table["key"] = table["player"].map(normName)
    history = odds.get("history", {})
    out = {}
    up = pred[pred["upcoming"] == True]
    # teams that meet twice (division rivals): prices belong to their next meeting only
    pair = up.apply(lambda r: "-".join(sorted([r["team"], r["opp"]])), axis=1)
    up = up[up["week"] == up.groupby(pair)["week"].transform("min")]
    # kickoff date in Eastern time, so a price only lands on the game played that day (audit Dec 2026: Week 13 CIN@CLE
    # prices were landing on Week 18 CLE@CIN because the join used the team pair alone)
    if "start" in table.columns:
        table["day"] = pd.to_datetime(table["start"], utc=True, errors="coerce").dt.tz_convert(EASTERN).dt.strftime("%Y-%m-%d")
    else:
        table["day"] = None
    for _, r in up.iterrows():
        # the same matchup on the same day, so a player's price only lands on the game it was posted for
        g = table[(((table["home"] == r["team"]) & (table["away"] == r["opp"])) | ((table["home"] == r["opp"]) & (table["away"] == r["team"])))
                  & (table["day"] == str(r.get("date"))[:10])]
        if g.empty:
            continue
        hit = findPlayer(g[g["market"] == ANYTIME], r)
        sm = summarise(hit) if hit is not None else {}
        if hit is not None:
            first = hit.iloc[0]
            hist = history.get(f"{first['away']}@{first['home']}|{first['key']}", [])
            if len(hist) > 1:
                sm["open"] = hist[0][1:]
                sm["openAt"] = hist[0][0]
                sm["hist"] = hist[-12:]
        f1 = findPlayer(g[(g["market"] == FIRST) & (g["book"] == "fanduel")], r)
        if f1 is not None:
            sm["fd1"] = int(f1["price"].iloc[0])
        # 2+ TDs: FanDuel's price and the best across books
        t2 = findPlayer(g[g["market"] == TWO], r)
        if t2 is not None:
            fd2 = t2.loc[t2["book"] == "fanduel", "price"]
            if len(fd2):
                sm["fd2"] = int(fd2.iloc[0])
            b2 = t2.loc[t2["price"].astype(float).idxmax()]
            sm["best2"] = [int(b2["price"]), str(b2.get("bookName") or b2["book"])]
        if sm:
            out[(r["game_id"], r["playerId"])] = sm
    return out
if __name__ == "__main__":
    updateOdds()
