import os
import json
import datetime
import pandas as pd
from src.tdmodel.download import DATA, RAW
# hourly watchdog: checks that this run produced a healthy site and writes data/health.json (committed by the workflow).
# The workflow fails after deploying when a check fails, so GitHub emails the repo owner, and the scheduled Claude agent
# reads health.json on its next run.
def check():
    now = datetime.datetime.now(datetime.timezone.utc)
    checks = {}
    def ok(name, passed, detail):
        checks[name] = {"ok": bool(passed), "detail": detail}
    pred = pd.read_csv(DATA + "season_predictions.csv", low_memory=False)
    up = pred[pred["upcoming"] == True]
    nxt = int(up["week"].min()) if len(up) else None
    n = int((up["week"] == nxt).sum()) if nxt else 0
    # games already played drop off the board during the week, so judge by players per game still to come (about 26 normally)
    g = int(up.loc[up["week"] == nxt, "game_id"].nunique()) if nxt else 0
    ok("predictions", nxt is None or (g > 0 and n >= 20 * g), f"{n} players priced for week {nxt} ({g} games left)")
    try:
        e = pd.read_csv(RAW + "espn_injuries.csv")
        ok("injuries", len(e) >= 100, f"{len(e)} players on ESPN's injury report")
    except (FileNotFoundError, pd.errors.EmptyDataError):
        ok("injuries", False, "ESPN injury report missing")
    try:
        with open("webapp/odds.json") as f:
            odds = json.load(f)
        fetched = odds.get("fetched")
        age = (now - datetime.datetime.fromisoformat(fetched)).total_seconds() / 3600 if fetched else None
        left = int(odds.get("remaining") or 0) if str(odds.get("remaining") or "").isdigit() else None
        ok("odds", fetched is not None and (age is None or age < 120), f"prices from {fetched} ({age:.0f}h old)" if age is not None else "no prices yet")
        ok("oddsCredits", left is None or left >= 40, f"{left} credits left" if left is not None else "unknown")
    except FileNotFoundError:
        ok("odds", False, "odds.json missing")
    try:
        with open("webapp/data.js") as f:
            head = f.read(400)
        ok("site", "window.TD_DATA" in head, "data.js written")
    except FileNotFoundError:
        ok("site", False, "data.js missing")
    ok("simulator", os.path.exists(DATA + "sim_params.json"), "simulator settings present")
    report = {"checked": now.isoformat(timespec="minutes"), "healthy": all(c["ok"] for c in checks.values()), "checks": checks}
    with open(DATA + "health.json", "w") as f:
        json.dump(report, f, indent=1)
    print("Health:", "OK" if report["healthy"] else "PROBLEM", {k: v["detail"] for k, v in checks.items() if not v["ok"]})
    return report
if __name__ == "__main__":
    check()
