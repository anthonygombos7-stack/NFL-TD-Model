import os
import json
import zlib
import datetime
import numpy as np
import pandas as pd
from collections import defaultdict
from sklearn.linear_model import Ridge
from sklearn.isotonic import IsotonicRegression
# Player props: receptions, receiving yards and rushing yards for next week's games.
#
# A game simulator, 4,000 runs per player: team play volume from the spread, total, pace and pass rate over expected,
# each player's share of targets and designed runs (recent games weighted most, games with a different QB or team
# weighted less), catches and yards per target from his aDOT bucket, yards per carry, the opponent's yards allowed over
# expectation, wind and cold, scrambles and kneel-downs for QBs. Average yards are corrected on the 2024 season; percentages
# are calibrated on every season since 2022 (2024 alone left 25-75% lines about 3 points too high). Tested on 2025-26 (beats a shrunk last-5-games average by 4-6% on CRPS). Players listed Out are removed using the same
# ESPN/nflverse report as the touchdown board; numbers assume the player plays, matching how FanDuel voids props.
#
# Data: data/seasons/props_{players,teams,games}_{season}.csv (reduced from play-by-play by reduceProps, current season
# rebuilt daily), data/props_static.npz (per-play pools from 2021-23) and data/props_calibration.json (fit on 2022 onwards
# by `python -m src.tdmodel.props --calibrate`). Output: webapp/props.json.
SEASONS = "data/seasons/"
RAW = "data/raw/"
STATIC = "data/props_static.npz"
CALIB = "data/props_calibration.json"
OUTPUT = "webapp/props.json"
FIRST, CAL, CAL_FIRST, N = 2021, 2024, 2022, 4000
PA = dict(A_SH=.08, k_share=.2, k_cr=40, k_ypt=60, k_ypc_rb=20, k_ypc_qb=30, k_adot=100, dk=1000, dp=.7, rush_d=4.3,
          nbd=30, zd=80, yg=60, nbr=8, snap_lo=.8, snap_hi=1.25, wq=.75, wtm=.5)
LADDER = {"receptions": [1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5],
          "rec_yards": [14.5, 24.5, 39.5, 49.5, 59.5, 69.5, 79.5, 99.5],
          "rush_yards": [14.5, 24.5, 39.5, 49.5, 59.5, 69.5, 79.5, 99.5]}
BK = [2, 5, 8, 11, 14]
# share of Questionable skill players who took a snap, by that week's practice status (snap counts, 2021-26)
PLAY_RATE = {"dnp": .43, "lim": .64, "full": .69, "na": .69}
def crn(*k):
    # one random stream per player-game, so reruns give identical numbers
    return np.random.default_rng([7] + [zlib.crc32(str(x).encode()) for x in k])
def reduceProps(pbp, season, outdir=SEASONS):
    # per player-game volume and yards, per team-game QB and pass rate over expected, per game line and weather
    p = pbp[(pbp["two_point_attempt"] != 1) & (pbp["play_type"] != "no_play")]
    r = p[(p["rush_attempt"] == 1) & p["rusher_player_id"].notna()].assign(yd=lambda d: d["rushing_yards"].fillna(0))
    t = p[(p["pass_attempt"] == 1) & p["receiver_player_id"].notna()].assign(yd=lambda d: d["receiving_yards"].fillna(0),
                                                                            air=lambda d: d["air_yards"].fillna(0))
    K = ["game_id", "posteam", "defteam"]
    ra = r.groupby(K + ["rusher_player_id"]).agg(car=("yd", "size"), ry=("yd", "sum"), kn=("qb_kneel", "sum"),
                                                 scr=("qb_scramble", "sum")).reset_index().rename(columns={"rusher_player_id": "pid"})
    ta = t.groupby(K + ["receiver_player_id"]).agg(tgt=("yd", "size"), rec=("complete_pass", "sum"), recy=("yd", "sum"),
                                                   air=("air", "sum")).reset_index().rename(columns={"receiver_player_id": "pid"})
    pg = ra.merge(ta, on=K + ["pid"], how="outer").fillna(0)
    db = p[(p["qb_dropback"] == 1) & p["passer_player_id"].notna()]
    qb = db.groupby(["game_id", "posteam"])["passer_player_id"].agg(lambda x: x.mode().iat[0]).rename("qb")
    proe = p[p["pass_oe"].notna()].groupby(["game_id", "posteam"])["pass_oe"].mean().rename("proe")
    teams = pd.concat([qb, proe], axis=1).reset_index()
    games = p.drop_duplicates("game_id")[["game_id", "season", "week", "home_team", "spread_line", "total_line", "wind", "temp", "roof"]]
    pg.round(1).to_csv(f"{outdir}props_players_{season}.csv", index=False)
    teams.round(3).to_csv(f"{outdir}props_teams_{season}.csv", index=False)
    games.to_csv(f"{outdir}props_games_{season}.csv", index=False)
PBP_PROPS = ["rush_attempt", "pass_attempt", "complete_pass", "receiving_yards", "rushing_yards", "qb_scramble", "home_team",
             "spread_line", "total_line", "wind", "temp", "roof", "pass_oe"]
def loadSeasons(kind, last):
    files = [f"{SEASONS}props_{kind}_{y}.csv" for y in range(FIRST, last + 1)]
    return pd.concat([pd.read_csv(f) for f in files if os.path.exists(f)], ignore_index=True)
def ew(h, a=.12):
    if not h:
        return None
    wt = (1 - a) ** np.arange(len(h))[::-1]
    return float(np.dot(wt, h) / wt.sum())
def wsum(h, key, a, wm=None):
    wt = (1 - a) ** np.arange(len(h))[::-1]
    if wm is not None:
        wt = wt * wm
    return float(sum(wi * d[key] for wi, d in zip(wt, h))), float(wt.sum())
def share(h, key, a=None, k=None, prior=.04, wm=None):
    s, n = wsum(h, key, PA["A_SH"] if a is None else a, wm)
    k = PA["k_share"] if k is None else k
    return (s + k * prior) / (n + k)
def rate(h, num, den, prior, k):
    n, _ = wsum(h, num, .04)
    d, _ = wsum(h, den, .04)
    return (n + k * prior) / (d + k)
def simulate(predictWeek=None, calibrate=None):
    """Walk every week since 2021 updating player histories; simulate the season given as calibrate and/or the given week.
    predictWeek: (season, week, upcomingRows) with upcomingRows from features.csv."""
    st = np.load(STATIC)
    last = predictWeek[0] if predictWeek else calibrate
    P = loadSeasons("players", last)
    TM = loadSeasons("teams", last)
    G = loadSeasons("games", last).drop_duplicates("game_id").set_index("game_id")
    players = pd.read_csv(RAW + "players.csv")
    posOf = {k: (v if v in ("QB", "RB", "WR", "TE") else "RB" if v == "FB" else "WR") for k, v in zip(players["gsis_id"], players["position"])}
    # snap share; zero-touch games for players who took snaps but had no carry or target (their share that game was 0)
    pfr = dict(zip(players["pfr_id"], players["gsis_id"]))
    sn = pd.concat([pd.read_csv(f"{SEASONS}snaps_{y}.csv") for y in range(FIRST, last + 1) if os.path.exists(f"{SEASONS}snaps_{y}.csv")])
    sn["pid"] = sn["pfr_player_id"].map(pfr)
    sn = sn.dropna(subset=["pid"])
    SNP = dict(zip(zip(sn["game_id"], sn["pid"]), sn["offense_pct"]))
    P["season"] = P["game_id"].str[:4].astype(int)
    teamOf = P.groupby(["season", "pid"])["posteam"].agg(lambda x: x.mode().iat[0]).to_dict()
    gt = P.groupby("game_id")[["posteam", "defteam"]].first()
    have = set(zip(P["game_id"], P["pid"]))
    add = []
    for gid, pid in zip(sn["game_id"], sn["pid"]):
        if (gid, pid) in have or gid not in gt.index or posOf.get(pid) is None:
            continue
        tm_ = teamOf.get((int(gid[:4]), pid))
        a, b = gt.loc[gid]
        if tm_ in (a, b):
            add.append({"game_id": gid, "posteam": tm_, "defteam": b if tm_ == a else a, "pid": pid})
    pg = pd.concat([P, pd.DataFrame(add)], ignore_index=True).fillna(0)
    pg["up"] = False
    up = None
    if predictWeek:
        season, week, rows = predictWeek
        up = rows.rename(columns={"team": "posteam", "opp": "defteam", "playerId": "pid"})[["game_id", "posteam", "defteam", "pid"]].copy()
        up["up"] = True
        pg = pd.concat([pg, up], ignore_index=True)
    pg["season"] = pg["game_id"].str[:4].astype(int)
    pg["week"] = pg["game_id"].str[5:7].astype(int)
    pg["pos"] = pg["pid"].map(posOf).fillna("WR")
    for c in ("car", "ry", "kn", "scr", "tgt", "rec", "recy", "air"):
        pg[c] = pg[c].fillna(0) if c in pg else 0.0
    pg["des"] = pg["car"] - pg["kn"] - pg["scr"]
    # game context: lines and weather from play-by-play for played games, from the touchdown model's rows (schedule
    # lines, forecast wind and temperature) for next week
    ctx = {}
    for gid, g in G.iterrows():
        out = g["roof"] in ("outdoors", "open")
        ctx[gid] = dict(home=g["home_team"], spread=g["spread_line"], total=g["total_line"],
                        wnd=(g["wind"] if g["wind"] == g["wind"] else 8.0) if out else 0.0,
                        cold=max(40 - (g["temp"] if g["temp"] == g["temp"] else 50), 0) if out else 0.0)
    if predictWeek:
        for r in predictWeek[2].drop_duplicates(["game_id", "team"]).itertuples():
            out = r.roof in ("outdoors", "open") or r.roof != r.roof
            # features.csv spread is the team's expected margin (positive = favoured), the same sign as nflverse's home line
            home = r.game_id.split("_")[3]
            sp_team = float(r.spread)
            ctx[r.game_id] = dict(home=home, spread=sp_team if r.team == home else -sp_team, total=float(r.total_line),
                                  wnd=float(r.wind if r.wind == r.wind else 8.0) if out else 0.0,
                                  cold=max(40 - float(r.temp if r.temp == r.temp else 50), 0) if out else 0.0)
    PR = dict(zip(zip(TM["game_id"], TM["posteam"]), TM["proe"].fillna(0)))
    QBG = dict(zip(zip(TM["game_id"], TM["posteam"]), TM["qb"]))
    mu = {k: float(v) for k, v in zip(st["mu_keys"], st["mu_vals"])}
    gen = np.random.default_rng(7)
    M = {}
    for kind in ("rec", "rush"):
        for p_ in ("QB", "RB", "WR", "TE"):
            v = st[f"pool_{kind}_{p_}"]
            M[kind, p_] = np.c_[np.zeros(30000), gen.choice(v, (30000, 45)).cumsum(1)].astype(np.float32)
    TP = {int(b): (st[f"tp_c_{b}"], st[f"tp_y_{b}"]) for b in range(len(BK) + 1)}
    TB = {b: (float(c.mean()), float(y.mean())) for b, (c, y) in TP.items()}
    WX = {"rec": st["wx_rec"], "rush": st["wx_rush"]}
    # team volume: targets and designed runs from offense and defense history, spread, total, pass rate over expected
    tm = pg.groupby(["season", "week", "game_id", "posteam", "defteam", "up"])[["tgt", "des"]].sum().reset_index()
    own, opp, rows_ = defaultdict(list), defaultdict(list), []
    for x in tm.sort_values(["season", "week"]).itertuples():
        c = ctx.get(x.game_id)
        if c is None:
            continue
        sp = c["spread"] if c["home"] == x.posteam else -c["spread"]
        row = dict(game_id=x.game_id, posteam=x.posteam, season=x.season, sp=sp, tot=c["total"], wnd=c["wnd"], cold=c["cold"],
                   o_proe=ew(own[x.posteam, "proe"][-17:]))
        for s in ("tgt", "des"):
            row[s] = getattr(x, s)
            row["o_" + s] = ew(own[x.posteam, s][-17:])
            row["d_" + s] = ew(opp[x.defteam, s][-17:])
        if not x.up:
            for s in ("tgt", "des"):
                own[x.posteam, s].append(getattr(x, s))
                opp[x.defteam, s].append(getattr(x, s))
            own[x.posteam, "proe"].append(PR.get((x.game_id, x.posteam), 0.0))
        rows_.append(row)
    tf = pd.DataFrame(rows_).fillna({"o_tgt": 32, "d_tgt": 32, "o_des": 23, "d_des": 23, "o_proe": 0})
    for s in ("tgt", "des"):
        F = ["o_" + s, "d_" + s, "sp", "tot", "o_proe"]
        tr = tf[tf["season"].between(2022, 2023)]
        tf["p_" + s] = Ridge(alpha=5).fit(tr[F], tr[s]).predict(tf[F])
    tf = tf.set_index(["game_id", "posteam"])
    # QB change: the starter differs from the team's most common starter over its previous three games
    QBCH, last3 = set(), defaultdict(list)
    for x in tm[~tm["up"]].sort_values(["season", "week"]).itertuples():
        q = QBG.get((x.game_id, x.posteam))
        prev = last3[x.posteam][-3:]
        if len(prev) == 3 and q == q and q is not None and q != max(set(prev), key=prev.count):
            QBCH.add((x.game_id, x.posteam))
        if q == q and q is not None:
            last3[x.posteam].append(q)
    H, DEF, out = defaultdict(list), defaultdict(list), []
    def dfac(team, kind):
        h = DEF[team, kind][-12:]
        if not h:
            return 1.0
        return ((sum(a for a, b in h) + PA["dk"]) / (sum(b for a, b in h) + PA["dk"])) ** PA["dp"]
    def snaptrend(h):
        s = [d["snp"] for d in h if d["snp"] == d["snp"]]
        if len(s) < 4:
            return 1.0
        return float(np.clip((ew(s[-3:], .5) / max(ew(s, .1), .05)) ** .5, PA["snap_lo"], PA["snap_hi"]))
    K = ["game_id", "posteam", "defteam"]
    for (season, week, isUp), wk in pg.groupby(["season", "week", "up"], sort=True):
        predict = (calibrate is not None and season == calibrate and not isUp) or bool(isUp)
        if predict:
            for (gid, team, dt), gm in wk.groupby(K):
                if (gid, team) not in tf.index:
                    continue
                T = tf.loc[(gid, team)]
                if isUp:
                    # expected starter: last game's starter if he's still on the board (not ruled out); otherwise the QB on
                    # the board who started most of the team's recent games, then the one with the most recent snaps
                    qbs = [x.pid for x in gm.itertuples() if x.pos == "QB"]
                    prev = last3[team][-3:]
                    if prev and prev[-1] in qbs:
                        qbn = prev[-1]
                    elif qbs:
                        starts = {q: last3[team][-8:].count(q) for q in qbs}
                        snaps = {q: sum(d["snp"] for d in H[q][-3:] if d["tm"] == team and d["snp"] == d["snp"]) for q in qbs}
                        qbn = max(qbs, key=lambda q: (starts[q], snaps[q]))
                    else:
                        qbn = None
                    qc = bool(prev and qbn and qbn != max(set(prev), key=prev.count))
                else:
                    qbn, qc = QBG.get((gid, team)), (gid, team) in QBCH
                est = []
                for x in gm.itertuples():
                    h = H[x.pid][-20:]
                    if len(h) < 3:
                        continue
                    m = snaptrend(h)
                    wm = np.array([(1.0 if (d["qb"] == qbn or qbn is None) else PA["wq"]) * (1.0 if d["tm"] == team else PA["wtm"]) for d in h])
                    est.append((x, h, share(h, "st", wm=wm) * m, share(h, "sd", wm=wm) * m, share(h, "ss", .2, 2, .02)))
                st_ = sum(e[2] for e in est)
                sd_ = sum(e[3] for e in est)
                ft = np.clip((.9 / max(st_, .1)) ** .5, .85, 1.2)
                fd = np.clip((.92 / max(sd_, .1)) ** .5, .85, 1.2)
                wr = max(.6, 1 + WX["rec"] @ np.array([T["wnd"], T["cold"]], float))
                wu = max(.6, 1 + WX["rush"] @ np.array([T["wnd"], T["cold"]], float))
                for x, h, a, b, c in est:
                    rng = crn(gid, x.pid)
                    P_ = x.pos
                    et, ed, es = T["p_tgt"] * a * ft, T["p_des"] * b * fd, (34 * c if P_ == "QB" else 0)
                    z = rng.gamma(PA["zd"], 1 / PA["zd"], N)
                    base = dict(season=season, week=week, pid=x.pid, gid=gid, pos=P_, team=team, opp=dt, qc=qc, up=bool(isUp),
                                wind=float(T["wnd"]), et=float(et), ed=float(ed + es), tt=float(T["p_tgt"]), tr=float(T["p_des"]))
                    if et >= 2.5 and P_ != "QB":
                        n = np.minimum(rng.poisson(et * rng.gamma(PA["nbd"], 1 / PA["nbd"], N) * z), 44)
                        adot = rate(h, "air", "tgt", {"RB": .5, "WR": 10, "TE": 7}[P_], PA["k_adot"])
                        bk = int(np.digitize(adot, BK))
                        cb, yb = TB[bk]
                        cpool, ypool = TP[bk]
                        mm = int(min(n.max(), 30))
                        if mm:
                            idx = rng.integers(0, len(cpool), (N, mm))
                            mk = np.arange(mm)[None, :] < n[:, None]
                            c0, y0 = (cpool[idx] * mk).sum(1), (ypool[idx] * mk).sum(1)
                        else:
                            c0, y0 = np.zeros(N), np.zeros(N)
                        rr = rate(h, "rec", "tgt", cb, PA["k_cr"]) / cb
                        catches = rng.binomial(c0.astype(int), min(rr, 1)) + rng.binomial((n - c0).astype(int), max(0, (rr - 1) * cb / (1 - cb)))
                        y = y0 * (rate(h, "recy", "tgt", yb, PA["k_ypt"]) / yb) * dfac(dt, "rec") * wr * rng.gamma(PA["yg"], 1 / PA["yg"], N)
                        out.append(dict(base, mkt="receptions", actual=x.rec, sims=catches))
                        out.append(dict(base, mkt="rec_yards", actual=x.recy, sims=np.round(y)))
                    if ed + es >= (3 if P_ == "QB" else 5):
                        ypc = rate(h, "ry", "carnk", mu[f"rush_{P_}"], PA["k_ypc_rb"] if P_ != "QB" else PA["k_ypc_qb"])
                        n = np.minimum(rng.poisson(ed * rng.gamma(PA["nbr"] if P_ != "QB" else 5, 1 / (PA["nbr"] if P_ != "QB" else 5), N)
                                                   * rng.gamma(20, 1 / 20, N)) + (rng.poisson(es, N) if es else 0), 45)
                        delta = (ypc - mu[f"rush_{P_}"]) + (dfac(dt, "rush") - 1) * PA["rush_d"] + rng.normal(0, .6, N)
                        y = (M["rush", P_][rng.integers(0, 30000, N), n] + n * delta) * wu
                        if P_ == "QB":
                            y = y - rng.poisson(np.clip(.9 + .12 * T["sp"], .2, 2.5), N)
                        out.append(dict(base, mkt="rush_yards", actual=x.ry, sims=np.round(y)))
        if isUp:
            continue
        for (gid, team, dt), gm in wk.groupby(K):
            tt, td = max(gm["tgt"].sum(), 1), max(gm["des"].sum(), 1)
            db = max(tt + gm["scr"].sum(), 1)
            ey = ay = er = ar = 0
            for x in gm.itertuples():
                ry = x.ry + x.kn
                H[x.pid].append(dict(qb=QBG.get((gid, team)), tm=team, se=season, wk=week, gid=gid, opp=dt, st=x.tgt / tt, sd=x.des / td,
                                     ss=x.scr / db, rec=x.rec, tgt=x.tgt, recy=x.recy, air=x.air, ry=ry, kn=x.kn, car=x.car,
                                     carnk=x.car - x.kn, snp=SNP.get((gid, x.pid), np.nan)))
                ay += x.recy
                ey += x.rec * mu[f"rec_{x.pos}"]
                ar += ry
                er += (x.car - x.kn) * mu[f"rush_{x.pos}"]
            DEF[dt, "rec"].append((ay, ey))
            DEF[dt, "rush"].append((ar, er))
    return out, H, pg
def fitCalibration():
    # one-off: simulate each season with only earlier data. The yardage mean correction and the QB-change discount come from
    # 2024; the isotonic map per market from model chance to real hit rate comes from every season since 2022
    out, _, _ = simulate(calibrate=CAL)
    cal = {}
    for mkt in ("rec_yards", "rush_yards"):
        v = [o for o in out if o["mkt"] == mkt]
        cal["mean_" + mkt] = float(np.mean([o["actual"] for o in v]) / np.mean([o["sims"].mean() for o in v]))
        for o in v:
            o["sims"] = np.round(o["sims"] * cal["mean_" + mkt])
    v = [o for o in out if o["mkt"] == "rec_yards" and o["qc"]]
    cal["qb_change_rec_yards"] = float(np.mean([o["actual"] for o in v]) / np.mean([o["sims"].mean() for o in v]))
    for o in v:
        o["sims"] = np.round(o["sims"] * cal["qb_change_rec_yards"])
    ps, hs, rows = defaultdict(list), defaultdict(list), 0
    def collect(sims):
        for o in sims:
            for l in LADDER[o["mkt"]]:
                ps[o["mkt"]].append((o["sims"] > l).mean())
                hs[o["mkt"]].append(float(o["actual"] > l))
        return len(sims)
    rows += collect(out)
    last = max(y for y in range(CAL, CAL + 50) if os.path.exists(f"{SEASONS}props_players_{y}.csv"))
    for y in range(CAL_FIRST, last + 1):
        if y == CAL:
            continue
        out, _, _ = simulate(calibrate=y)
        for o in out:
            if o["mkt"] != "receptions":
                o["sims"] = np.round(o["sims"] * cal["mean_" + o["mkt"]])
            if o["mkt"] == "rec_yards" and o["qc"]:
                o["sims"] = np.round(o["sims"] * cal["qb_change_rec_yards"])
        rows += collect(out)
    for mkt in LADDER:
        iso = IsotonicRegression(y_min=.005, y_max=.995, out_of_bounds="clip").fit(ps[mkt], hs[mkt])
        cal["iso_" + mkt] = [list(map(float, iso.X_thresholds_)), list(map(float, iso.y_thresholds_))]
    cal["fitted"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    cal["seasons"] = [CAL_FIRST, last]
    cal["rows"] = rows
    with open(CALIB, "w") as f:
        json.dump(cal, f)
    print("Props calibration:", {k: v for k, v in cal.items() if not k.startswith("iso")})
def practiceStatus(week):
    try:
        i = pd.read_csv(RAW + "injuries.csv")
        i = i[i["week"] == week].drop_duplicates("gsis_id", keep="last")
    except (FileNotFoundError, pd.errors.EmptyDataError, KeyError):
        return {}
    def code(s):
        s = str(s)
        return "dnp" if "Did Not" in s else "lim" if "Limited" in s else "full" if "Full" in s else "na"
    return dict(zip(i["gsis_id"], i["practice_status"].map(code)))
def buildProps():
    if not os.path.exists(CALIB):
        print("Props: no calibration file, skipped")
        return
    f = pd.read_csv("data/features.csv", low_memory=False)
    upcoming = f[f["upcoming"] == True]
    if upcoming.empty:
        print("Props: no upcoming games")
        return
    week = int(upcoming["week"].min())
    rows = upcoming[upcoming["week"] == week]
    rows = rows[rows["pos"].isin(["QB", "RB", "WR", "TE"])]
    season = int(rows["season"].iloc[0])
    out, H, pg = simulate(predictWeek=(season, week, rows))
    cal = json.load(open(CALIB))
    info = rows.drop_duplicates("playerId").set_index("playerId")
    played = f[f["upcoming"] != True]
    tds = dict(zip(zip(played["game_id"], played["playerId"]), played["tds"]))
    prac = practiceStatus(week)
    # season-to-date and history tables, and how each defense ranks vs each position this season (1 = softest)
    hist = pg[~pg["up"]]
    cur = hist[hist["season"] == season]
    col = {"receptions": "rec", "rec_yards": "recy", "rush_yards": "ry"}
    rank = {}
    for mkt, c in col.items():
        a = hist[hist["season"] >= season - 1].groupby(["season", "defteam", "pos", "game_id"])[c].sum().groupby(level=[0, 1, 2]).mean().reset_index()
        a["rk"] = a.groupby(["season", "pos"])[c].rank(ascending=False, method="min").astype(int)
        rank[mkt] = {(r.season, r.defteam, r.pos): (int(r.rk), round(float(getattr(r, c)), 1)) for r in a.itertuples()}
    tier = lambda rk: "soft" if rk <= 10 else ("tough" if rk >= 23 else "mid")
    players = {}
    for o in out:
        s = o["sims"]
        if o["mkt"] in ("rec_yards", "rush_yards"):
            s = np.round(s * cal["mean_" + o["mkt"]])
        if o["mkt"] == "rec_yards" and o["qc"]:
            s = np.round(s * cal["qb_change_rec_yards"])
        X, Y = cal["iso_" + o["mkt"]]
        h = [d for d in H[o["pid"]]]
        vals = [d[col[o["mkt"]]] - (d["kn"] if o["mkt"] == "rush_yards" else 0) for d in h]
        last10 = vals[-10:]
        lad = []
        for l in LADDER[o["mkt"]]:
            lad.append([l, round(float(np.interp((s > l).mean(), X, Y)), 3), int(sum(v > l for v in last10)) if len(last10) == 10 else None])
        proj = float(s.mean())  # the simulated average, after the 2024 mean correction
        r = info.loc[o["pid"]] if o["pid"] in info.index else None
        if r is None:
            continue
        p = players.setdefault(o["pid"], dict(name=str(r.get("fullName") if isinstance(r.get("fullName"), str) else r["name"]), pos=o["pos"],
                                               team=o["team"], opp=o["opp"], wind=round(o["wind"], 1), qb=bool(o["qc"]), m={}, d={}))
        inj = r.get("injury")
        if isinstance(inj, str) and inj in ("Questionable", "Doubtful"):
            pr = prac.get(o["pid"], "na")
            p["inj"] = dict(s="Q" if inj == "Questionable" else "D", p={"dnp": "DNP", "lim": "Limited", "full": "Full", "na": ""}[pr],
                            play=PLAY_RATE[pr] if inj == "Questionable" else .05,
                            why=str(r.get("injuryNote"))[:160] if isinstance(r.get("injuryNote"), str) else "")
        ss = [d for d in h if d["se"] == season]
        sv = [d[col[o["mkt"]]] - (d["kn"] if o["mkt"] == "rush_yards" else 0) for d in ss]
        p["m"][o["mkt"]] = dict(proj=round(proj, 1), lad=lad, avg=round(float(np.mean(sv)), 1) if sv else None,
                                l3=round(float(np.mean(sv[-3:])), 1) if len(sv) >= 3 else None)
        sn_ = lambda d: round(float(d["snp"]), 2) if d["snp"] == d["snp"] else None
        # this season's log: week, opp, targets, catches, rec yds, carries, rush yds, TDs, snap share, target share,
        # share of designed runs, air yards
        p["log"] = [[d["wk"], d["opp"], int(d["tgt"]), int(d["rec"]), int(d["recy"]), int(d["car"]), int(d["ry"] - d["kn"]),
                     int(tds.get((d["gid"], o["pid"]), 0) or 0), sn_(d), round(d["st"], 3), round(d["sd"], 3), int(d["air"])] for d in ss]
        # last 20 games across seasons (for hit rates and role trends): season, week, opp, then the same columns
        p["l20"] = [[d["se"], d["wk"], d["opp"], int(d["tgt"]), int(d["rec"]), int(d["recy"]), int(d["car"]), int(d["ry"] - d["kn"]),
                     sn_(d), round(d["st"], 3), round(d["sd"], 3), int(d["air"])] for d in h[-20:]]
        # the model's opportunity for next week: expected targets and carries, and the team's projected volume
        p.setdefault("opp_", {}).update(tgt=round(o["et"], 1), car=round(o["ed"], 1), teamTgt=round(o["tt"], 1), teamRuns=round(o["tr"], 1))
        p["vs"] = [[d["se"], d["wk"], int(d["tgt"]), int(d["rec"]), int(d["recy"]), int(d["car"]), int(d["ry"] - d["kn"])] for d in h if d["opp"] == o["opp"]]
        rk, allowed = rank[o["mkt"]].get((season, o["opp"], o["pos"]), (16, None))
        t = {"soft": [], "mid": [], "tough": []}
        for d, v in zip(h, vals):
            if d["se"] >= season - 1:
                k = rank[o["mkt"]].get((d["se"], d["opp"], o["pos"]))
                if k:
                    t[tier(k[0])].append(v)
        p["d"][o["mkt"]] = dict(rk=rk, allowed=allowed, tier=tier(rk), split={k: [round(float(np.mean(v)), 1) if v else None, len(v)] for k, v in t.items()})
    for mkt in LADDER:
        for pos in ("QB", "RB", "WR", "TE"):
            grp = [p for p in players.values() if p["pos"] == pos and mkt in p["m"]]
            pr = sorted(g["m"][mkt]["proj"] for g in grp)
            for g in grp:
                g["m"][mkt]["pct"] = round(float(np.searchsorted(pr, g["m"][mkt]["proj"], side="right") / len(pr)), 2)
    data = dict(season=season, week=week, updated=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                players=list(players.values()))
    with open(OUTPUT, "w") as fh:
        json.dump(data, fh, separators=(",", ":"), default=lambda o: o.item() if hasattr(o, "item") else str(o))
    print(f"Props: {len(players)} players for week {week}, {len(out)} markets")
LIVE = "https://anthonygombos7-stack.github.io/NFL-TD-Model/props.json"
def updateProps():
    # never lets a props problem break the touchdown board: on any error the last published props.json is kept
    try:
        buildProps()
    except Exception as error:  # noqa: BLE001
        print("Props: build failed, keeping the last published board", repr(error))
        try:
            import requests
            r = requests.get(LIVE, timeout=30)
            if r.ok:
                with open(OUTPUT, "wb") as f:
                    f.write(r.content)
        except Exception:  # noqa: BLE001
            pass
if __name__ == "__main__":
    import sys
    if "--calibrate" in sys.argv:
        fitCalibration()
    else:
        buildProps()
