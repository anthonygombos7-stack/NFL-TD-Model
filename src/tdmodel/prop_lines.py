import os
import json
import datetime
import requests
# Logs FanDuel's receptions, receiving-yards and rushing-yards lines (main over/under, with prices) just before kickoff,
# so the props model can be graded against real lines. Runs inside the near-kickoff odds slots (Sunday 11 AM, Thu/Sat/
# Mon 5 PM ET). Cost: 3 markets x 1 region = 3 credits a game, about 48 a week.
# The TD odds always come first: if fewer than PROPS_CREDIT_FLOOR credits (default 150) are left, the pull is skipped.
# The log accumulates on the live site (prop_lines.json), the same way odds.json does, so nothing is committed.
API = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
LIVE = "https://anthonygombos7-stack.github.io/NFL-TD-Model/prop_lines.json"
OUTPUT = "webapp/prop_lines.json"
MARKETS = {"player_receptions": "receptions", "player_reception_yds": "rec_yards", "player_rush_yds": "rush_yards"}
def previous():
    try:
        r = requests.get(LIVE, timeout=30)
        if r.ok:
            return r.json()
    except (requests.RequestException, ValueError):
        pass
    if os.path.exists(OUTPUT):
        with open(OUTPUT) as f:
            return json.load(f)
    return {"lines": []}
def parse(ev, body, fetched, teamAbbr):
    # one row per player and market: the line, the over price and the under price
    rows = {}
    for book in body.get("bookmakers", []):
        if book.get("key") != "fanduel":
            continue
        for market in book.get("markets", []):
            mkt = MARKETS.get(market.get("key"))
            if not mkt:
                continue
            for o in market.get("outcomes", []):
                player, side = o.get("description"), str(o.get("name", "")).lower()
                if not player or side not in ("over", "under") or o.get("point") is None:
                    continue
                r = rows.setdefault((player, mkt), {"player": player, "market": mkt, "line": float(o["point"]),
                                                    "home": teamAbbr(ev["home_team"]), "away": teamAbbr(ev["away_team"]),
                                                    "start": ev["commence_time"], "fetched": fetched, "event": ev["id"]})
                r[side] = o.get("price")
    return list(rows.values())
def logLines(key, days, remaining, teamAbbr, now=None):
    if os.environ.get("PROPS_LINES", "1").strip() == "0":
        return remaining
    floor = int(os.environ.get("PROPS_CREDIT_FLOOR", "150") or 150)
    if remaining is not None and int(float(remaining)) < floor:
        print(f"Prop lines: skipped, {remaining} credits left (floor {floor})")
        return remaining
    now = now or datetime.datetime.now(datetime.timezone.utc)
    fetched = now.isoformat(timespec="seconds")
    log = previous()
    seen = {(r["event"], r["player"], r["market"]) for r in log.get("lines", [])}
    events = requests.get(f"{API}/events", params={"apiKey": key}, timeout=60)  # the events list costs no credits
    events.raise_for_status()
    new, games = [], 0
    for ev in events.json():
        start = datetime.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
        if not (now < start < now + datetime.timedelta(days=days)):
            continue
        if remaining is not None and int(float(remaining)) < floor:
            print(f"Prop lines: stopped at the credit floor ({remaining} left)")
            break
        r = requests.get(f"{API}/events/{ev['id']}/odds", params={"apiKey": key, "regions": "us", "bookmakers": "fanduel",
                         "markets": ",".join(MARKETS), "oddsFormat": "american"}, timeout=60)
        remaining = r.headers.get("x-requests-remaining", remaining)
        if r.status_code in (401, 429):
            print("Prop lines stopped:", r.status_code, r.text[:200])
            break
        if not r.ok:
            continue
        games += 1
        # keep the latest pull per player and market (closest to kickoff)
        for row in parse(ev, r.json(), fetched, teamAbbr):
            k = (row["event"], row["player"], row["market"])
            if k in seen:
                log["lines"] = [x for x in log["lines"] if (x["event"], x["player"], x["market"]) != k]
            new.append(row)
    log["lines"] = log.get("lines", []) + new
    log["updated"] = fetched
    with open(OUTPUT, "w") as f:
        json.dump(log, f)
    print(f"Prop lines: {len(new)} lines from {games} games, {remaining} credits left, {len(log['lines'])} in the log")
    return remaining
