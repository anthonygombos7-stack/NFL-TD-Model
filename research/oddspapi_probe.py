# One-off check: can OddsPapi's free tier give us FanDuel anytime-TD prices for past 2026 games?
# Runs only from the manual "OddsPapi probe" workflow, which passes the ODDSPAPI_KEY secret.
# Uses about 4-6 requests of the 250/month free quota. Prints a summary (never the key) and writes
# research/oddspapi_probe/ (summary.json + raw.json) for the workflow to upload as an artifact.
import json, os, sys, time, urllib.error, urllib.parse, urllib.request

BASE = "https://api.oddspapi.io/v4"
KEY = os.environ.get("ODDSPAPI_KEY", "").strip()
OUT = os.path.join(os.path.dirname(__file__), "oddspapi_probe")
FROM, TO = os.environ.get("PROBE_FROM", "2026-10-08"), os.environ.get("PROBE_TO", "2026-10-13")  # 2026 week 5
MAX_FIXTURES = int(os.environ.get("PROBE_FIXTURES", "2"))
calls = []


def get(path, **params):
    params["apiKey"] = KEY
    url = f"{BASE}/{path}?{urllib.parse.urlencode(params)}"
    shown = f"/{path}?" + urllib.parse.urlencode({k: v for k, v in params.items() if k != "apiKey"})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=60) as r:
            body = json.loads(r.read().decode())
            calls.append([shown, r.status])
            return body
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")[:400].replace(KEY, "***") if KEY else ""
        calls.append([shown, e.code, text])
        print(f"{shown} -> HTTP {e.code}: {text}")
        return None


def scrub(node):
    # drops anything that could be the key (the account endpoint may echo it)
    if isinstance(node, dict):
        return {k: scrub(v) for k, v in node.items() if "key" not in k.lower() and "token" not in k.lower()}
    if isinstance(node, list):
        return [scrub(v) for v in node]
    return "***" if KEY and isinstance(node, str) and KEY in node else node


def walkPlayers(node, found, path=()):
    # collects every dict that looks like a player price (has playerName and price), wherever it sits
    if isinstance(node, dict):
        if "playerName" in node and "price" in node:
            found.append({"path": "/".join(map(str, path[-4:])), **{k: node.get(k) for k in ("playerName", "price", "active", "createdAt", "changedAt")}})
        for k, v in node.items():
            walkPlayers(v, found, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walkPlayers(v, found, path + (i,))


def main():
    if not KEY:
        sys.exit("ODDSPAPI_KEY secret is not set")
    os.makedirs(OUT, exist_ok=True)
    summary, raw = {"window": [FROM, TO]}, {}

    account = scrub(get("account"))
    raw["account"] = account
    summary["account"] = account

    fixtures = get("fixtures", tournamentId=31, **{"from": FROM, "to": TO}) or []
    fixtures = fixtures if isinstance(fixtures, list) else fixtures.get("data", fixtures.get("fixtures", []))
    summary["fixturesFound"] = len(fixtures)
    summary["fixtureSample"] = [{k: f.get(k) for k in ("fixtureId", "participant1Name", "participant2Name", "startTime", "statusId", "hasOdds")} for f in fixtures[:16]]

    done = [f for f in fixtures if f.get("statusId") == 2] or fixtures
    summary["fixturesProbed"] = []
    for f in done[:MAX_FIXTURES]:
        time.sleep(3.5)  # free tier: 3s minimum between historical-odds calls
        hist = get("historical-odds", fixtureId=f.get("fixtureId"), bookmakers="fanduel")
        raw[str(f.get("fixtureId"))] = hist
        found = []
        walkPlayers(hist, found)
        named = sorted({p["playerName"] for p in found if p.get("playerName")})
        summary["fixturesProbed"].append({
            "fixture": f"{f.get('participant1Name')} vs {f.get('participant2Name')}",
            "fixtureId": f.get("fixtureId"), "start": f.get("startTime"),
            "priceRows": len(found), "players": len(named), "playerSample": named[:12],
            "rowSample": found[:8],
            "topKeys": list(hist.keys())[:20] if isinstance(hist, dict) else type(hist).__name__,
        })

    summary["calls"] = calls
    ok = any(p["players"] >= 20 for p in summary["fixturesProbed"])
    summary["verdict"] = "USABLE: FanDuel player prices found" if ok else "NOT USABLE YET: no FanDuel player-prop prices in the response"
    text = json.dumps(summary, indent=1, default=str).replace(KEY, "***")
    open(os.path.join(OUT, "summary.json"), "w").write(text)
    open(os.path.join(OUT, "raw.json"), "w").write(json.dumps(raw, default=str).replace(KEY, "***"))
    print(text[:6000])


if __name__ == "__main__":
    main()
