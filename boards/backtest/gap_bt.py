"""One-off: does scoring below a role's usual predict more points later? The rules are in PREREG.md.
Run from boards-rb/backtest:  python gap_bt.py kat   (known answer on 2026)   python gap_bt.py run   (the test)"""
import json
import os
import sys

import numpy as np
import pandas as pd

SRC = os.path.join("..", "src")
sys.path.insert(0, SRC)
import stash as S
import wr as W

SEASONS = list(range(2016, 2026))
POSITIONS = ("WR", "TE")
MIN_T = 10
MIN_REST_GAMES = 3
LINE = {"WR": 0.50, "TE": 0.35}   # the board's WOPR lines
EARLY = range(2016, 2021)
MIN_MAE_GAIN, MIN_SEASONS, MIN_EDGE = 0.01, 7, 0.5
MIN_COVERAGE = 0.95   # share of targets that must join to a snap row, or the run stops
TEAM_CODES = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}   # old codes in some nflverse files; play-by-play uses the right-hand ones
YPRR_SANE = (0.8, 3.0)   # a season's median WR yards per route outside this means a broken scale


def add_pts(stats):
    return stats.assign(pts=(stats["fantasy_points"].fillna(0) + stats["fantasy_points_ppr"].fillna(0)) / 2)


def snapshot(season, cutoff, pbp, rosters, part, stats, sched, injuries, ff=None):
    """One row per player on the chart at the cutoff, the same way build_wr.py builds them (estimated routes)."""
    pw = part[(part["season"] == season) & (part["week"] <= cutoff)]
    t = W.targets_table(pbp, season, cutoff)
    ros = rosters[rosters["season"] == season]
    hurt = S.hurt_next(sched[sched["season"] == season], injuries[(injuries["season"] == season) & (injuries["week"] <= cutoff + 1)], ros[ros["week"] <= cutoff + 1])
    exits = S.early_exits(pw, hurt)
    sh = W.shares(t, pw, W.team_air(pbp, season, cutoff), exits)
    r = ros[ros["week"] <= cutoff].sort_values("week")
    pos = r.drop_duplicates("gsis_id", keep="last").set_index("gsis_id")["position"]
    sh["pos"] = sh["player_id"].map(pos)
    ry = W.route_yards(pbp, pw, pos, season, cutoff, exits)
    ry["pos"] = ry.index.map(pos)
    avg = W.route_avg(ry, POSITIONS)
    d = sh[sh["pos"].isin(POSITIONS) & (sh["targets"] >= MIN_T)].set_index("player_id")
    d = d.join(ry[["yprr", "route_pct"]]).join(W.half_ppr_ppg(stats, pw, season, cutoff, exits).rename("ppg"))
    if ff is not None:
        d = d.join(W.rec_fpoe(ff, season, cutoff)[["fpoe"]])
    d = d.dropna(subset=["wopr", "yprr", "ppg", "route_pct"])
    d = d[d["route_pct"] >= W.MIN_ROUTE_PCT].copy()
    d["season"], d["yprr_avg"] = season, d["pos"].map(avg)
    return d.reset_index()


def outcomes(d, season, cutoff, part, stats, sched, injuries, rosters):
    """Adds rest (points per game played after the cutoff), rest_games, and rest_all (points per team game, missed = 0)."""
    s = sched[(sched["season"] == season) & (sched["game_type"] == "REG")]
    last = int(s["week"].max()) - 1
    pr = part[(part["season"] == season) & (part["week"] > cutoff) & (part["week"] <= last)]
    hurt = S.hurt_next(s, injuries[injuries["season"] == season], rosters[rosters["season"] == season])
    exits = S.early_exits(pr, hurt)
    played = S.drop_early_exits(pr[pr["offense_snaps"] > 0], exits)
    w = s[(s["week"] > cutoff) & (s["week"] <= last)]
    games = pd.concat([w["home_team"], w["away_team"]]).value_counts()
    st = stats[(stats["season"] == season) & (stats["season_type"] == "REG") & (stats["week"] > cutoff) & (stats["week"] <= last)]
    d = d.copy()
    d["rest"] = d["player_id"].map(W.half_ppr_ppg(stats, pr, season, last, exits))
    d["rest_games"] = d["player_id"].map(played.groupby("player_id").size()).fillna(0).astype(int)
    d["rest_all"] = d["player_id"].map(add_pts(st).groupby("player_id")["pts"].sum()).fillna(0) / d["team"].map(games)
    return d


def add_gap(d):
    """usual = fitted ppg ~ wopr + yprr, one fit per season and position, over everyone in d. gap = ppg - usual."""
    d = d.copy()
    d["usual"] = np.nan
    for _, i in d.groupby(["season", "pos"]).groups.items():
        g = d.loc[i]
        X = np.column_stack([np.ones(len(g)), g["wopr"], g["yprr"]])
        b = np.linalg.lstsq(X, g["ppg"].to_numpy(float), rcond=None)[0]
        d.loc[i, "usual"] = X @ b
    d["gap"] = d["ppg"] - d["usual"]
    d["low"] = d.groupby(["season", "pos"])["gap"].transform(lambda x: x <= x.quantile(0.25))
    return d


def loso(d, features, y="rest"):
    """Predict each season from a linear fit on the other seasons."""
    pred = pd.Series(index=d.index, dtype=float)
    for s in d["season"].unique():
        tr, te = d[d["season"] != s], d[d["season"] == s]
        b = np.linalg.lstsq(np.column_stack([np.ones(len(tr))] + [tr[f] for f in features]), tr[y].to_numpy(float), rcond=None)[0]
        pred[te.index] = np.column_stack([np.ones(len(te))] + [te[f] for f in features]) @ b
    return pred


def diff(res, mask):
    """Mean res in mask - mean res outside it; None when either side is empty."""
    r, m = np.asarray(res, float), np.asarray(mask, bool)
    return float(r[m].mean() - r[~m].mean()) if m.any() and (~m).any() else None


def edge(res, mask, ids, n=2000, seed=0):
    """diff, and its 95% interval resampling whole players. Unrounded: the pass checks read these."""
    m = pd.DataFrame({"r": np.asarray(res, float), "m": np.asarray(mask, bool), "p": np.asarray(ids)})
    base = diff(m["r"], m["m"])
    if base is None:
        return dict(edge=None, lo=None, hi=None, n=int(m["m"].sum()))
    by = m.assign(rm=m["r"] * m["m"], nm=m["m"].astype(int), ro=m["r"] * ~m["m"], no=(~m["m"]).astype(int)).groupby("p")[["rm", "nm", "ro", "no"]].sum().to_numpy()
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        s = by[rng.integers(0, len(by), len(by))].sum(axis=0)
        if s[1] and s[3]:
            out.append(s[0] / s[1] - s[2] / s[3])
    lo, hi = np.percentile(out, [2.5, 97.5]) if out else (None, None)
    return dict(edge=base, lo=None if lo is None else float(lo), hi=None if hi is None else float(hi), n=int(m["m"].sum()))


def verdict(d):
    """The four pre-set checks for one position. d: add_gap output, already filtered to that position and enough rest games."""
    d = d.reset_index(drop=True)
    a, b = loso(d, ["ppg"]), loso(d, ["ppg", "gap"])
    ea, eb = (d["rest"] - a).abs(), (d["rest"] - b).abs()
    gain = 1 - eb.mean() / ea.mean()
    by = pd.DataFrame({"a": ea, "b": eb, "s": d["season"]}).groupby("s").mean()
    res = d["rest"] - a
    e = edge(res, d["low"], d["player_id"])
    early = d["season"].isin(EARLY)
    e1, e2 = diff(res[early], d["low"][early]), diff(res[~early], d["low"][~early])
    checks = dict(all_seasons=len(by) == len(SEASONS), mae=bool(gain >= MIN_MAE_GAIN), seasons=bool((by["b"] < by["a"]).sum() >= MIN_SEASONS),
                  edge=bool(e["edge"] is not None and e["edge"] >= MIN_EDGE and e["lo"] is not None and e["lo"] > 0),
                  both_halves=bool(e1 is not None and e2 is not None and e1 > 0 and e2 > 0))
    return dict(n=len(d), mae_a=float(ea.mean()), mae_b=float(eb.mean()), mae_gain=float(gain),
                seasons_better=int((by["b"] < by["a"]).sum()), seasons=len(by), edge=e, edge_early=e1, edge_late=e2,
                checks=checks, passed=all(checks.values()))


def improved_vs_peers(d):
    """Share who scored more later than so far: lowest-gap quarter minus same-season, same-position peers within 1 point per game."""
    low, peer = [], []
    for _, x in d[d["low"]].iterrows():
        p = d[(d["season"] == x["season"]) & (d["pos"] == x["pos"]) & ~d["low"] & ((d["ppg"] - x["ppg"]).abs() <= 1)]
        if len(p):
            low.append(x["rest"] > x["ppg"])
            peer.append((p["rest"] > p["ppg"]).mean())
    return dict(low=round(float(np.mean(low)), 3), peers=round(float(np.mean(peer)), 3), n=len(low)) if low else None


def views(d):
    """The board's current groups and the blue color band, as masks."""
    line = d["pos"].map(LINE)
    return {"Buy-lows": (d["wopr"] >= line) & (d["yprr"] >= d["yprr_avg"]) & (d["ppg"] < W.BUY_PPG),
            "Stashes": (d["wopr"] < line) & (d["yprr"] >= d["yprr_avg"]) & (d["route_pct"] < W.STASH_ROUTE_PCT),
            "Big role, low production": (d["wopr"] >= line) & (d["yprr"] < d["yprr_avg"]),
            "Over expected <= -0.25": d["fpoe"] <= W.FPOE_TIERS[0]}


def report(panel):
    """Decision and side reads per position. panel: add_gap output, every player at the snapshot."""
    out = {}
    for pos in POSITIONS:
        p = panel[panel["pos"] == pos].reset_index(drop=True)
        d = p[p["rest_games"] >= MIN_REST_GAMES].reset_index(drop=True)
        r = verdict(d)
        res = d["rest"] - loso(d, ["ppg"])
        big = d["usual"] >= 10
        r["edge_usual_10_plus"] = edge(res[big], d["low"][big], d["player_id"][big])
        r["improved"] = improved_vs_peers(d)
        pa = p.dropna(subset=["rest_all"]).reset_index(drop=True)
        r["edge_missed_as_zero"] = edge(pa["rest_all"] - loso(pa, ["ppg"], "rest_all"), pa["low"], pa["player_id"])
        r["dropped_under_3_games"] = dict(low=round(float((p[p["low"]]["rest_games"] < MIN_REST_GAMES).mean()), 3),
                                          rest=round(float((p[~p["low"]]["rest_games"] < MIN_REST_GAMES).mean()), 3))
        r["views"] = {k: edge(res, m.fillna(False), d["player_id"]) for k, m in views(d).items()}
        out[pos] = r
    return out


def shuffled(panel, seed=0):
    """The same panel with gap (and so the low quarter) shuffled within season and position."""
    rng = np.random.default_rng(seed)
    d = panel.copy()
    for _, i in d.groupby(["season", "pos"]).groups.items():
        d.loc[i, "gap"] = rng.permutation(d.loc[i, "gap"].to_numpy())
    d["low"] = d.groupby(["season", "pos"])["gap"].transform(lambda x: x <= x.quantile(0.25))
    return d


def same_teams(d, cols=("team",)):
    return d.assign(**{c: d[c].replace(TEAM_CODES) for c in cols})


def load_hist():
    rd = lambda f: pd.read_parquet(f"data/{f}.parquet")
    players = pd.read_parquet(os.path.join(SRC, "data", "players.parquet"))
    snaps = same_teams(rd("snaps"))
    part = S.participation(snaps[snaps["game_type"] == "REG"], players)
    return (rd("pbp"), same_teams(rd("rosters_weekly")), part, rd("player_stats"), same_teams(rd("schedule"), ("home_team", "away_team")),
            same_teams(rd("injuries")), pd.read_parquet(os.path.join(SRC, "data", "ffopp_weekly.parquet")))


def build_panel(cutoff, h):
    pbp, rosters, part, stats, sched, injuries, ff = h
    rows = []
    for s in SEASONS:
        d = snapshot(s, cutoff, pbp, rosters, part, stats, sched, injuries, ff)
        d = outcomes(d, s, cutoff, part, stats, sched, injuries, rosters)
        med = float(d[d["pos"] == "WR"]["yprr"].median())
        print(s, cutoff, "players", len(d), {p: int((d["pos"] == p).sum()) for p in POSITIONS}, "median WR yards per route", round(med, 2), flush=True)
        if not YPRR_SANE[0] <= med <= YPRR_SANE[1]:
            raise SystemExit(f"STOP: {s} median WR yards per route {med:.2f}: a broken scale or join")
        if d["rest_all"].isna().any():
            raise SystemExit(f"STOP: {s} teams not in the schedule: {sorted(d[d['rest_all'].isna()]['team'].unique())}")
        rows.append(d)
    return add_gap(pd.concat(rows, ignore_index=True))


def coverage(h):
    """How many targets have a snap row for the same team, week and player: a broken team-code or id join stops the run.
    Also stops on a season with no data, and names any season with no injury rows (fewer early exits are marked there)."""
    pbp, rosters, part, _, sched, injuries, _ = h
    print("seasons with no injury rows:", [s for s in SEASONS if not (injuries["season"] == s).any()])
    for s in SEASONS:
        want = set(pbp[pbp["season"] == s]["posteam"].dropna())
        sc = sched[sched["season"] == s]
        odd = {n: sorted(set(v) - want) for n, v in (("snaps", part[part["season"] == s]["team"]), ("rosters", rosters[rosters["season"] == s]["team"].dropna()),
                                                     ("injuries", injuries[injuries["season"] == s]["team"].dropna()), ("schedule", pd.concat([sc["home_team"], sc["away_team"]])))}
        if any(odd.values()):
            raise SystemExit(f"STOP: {s} team codes outside play-by-play: {odd}")
    keys = set(zip(part["season"], part["team"], part["week"], part["player_id"]))
    for s in SEASONS:
        t = W.targets_table(pbp, s, 99)
        hit = [(s, a, b, c) in keys for a, b, c in zip(t["team"], t["week"], t["player_id"])]
        rate = float(np.mean(hit)) if hit else 0.0
        print("coverage", s, round(rate, 3), "targets", len(t))
        if rate < MIN_COVERAGE:
            raise SystemExit(f"STOP: {s} only {rate:.3f} of targets join to a snap row")


def kat():
    """2026 through week 8 from this code against the built board: WOPR and points per game must match; route yards are compared, not matched."""
    D = os.path.join(SRC, "data")
    rd = lambda f: pd.read_parquet(os.path.join(D, f"{f}.parquet"))
    board = {p["id"]: p for p in json.load(open(os.path.join(SRC, "out", "wr.json"), encoding="utf-8"))["players"]}
    snaps = rd("snaps")
    part = S.participation(snaps[snaps["game_type"] == "REG"], rd("players"))
    d = snapshot(2026, 8, rd("pbp"), rd("rosters_weekly"), part, rd("player_stats"), rd("schedule"), rd("injuries"))
    both = [x for _, x in d.iterrows() if x["player_id"] in board]
    bad = [x["player_id"] for x in both if round(x["wopr"], 3) != board[x["player_id"]]["wopr"] or round(x["ppg"], 1) != board[x["player_id"]]["ppg"]]
    extra = [x for x in d["player_id"] if x not in board]   # the board holds everyone with 10+ targets, so none should be missing from it
    print("players here", len(d), "on the board too", len(both), "WOPR or points off", bad, "not on the board", extra)
    pairs = [(x["yprr"], board[x["player_id"]]["yprr"]) for x in both if board[x["player_id"]].get("yprr") is not None]
    est, real = np.array(pairs).T
    print("estimated vs real yards per route: n", len(pairs), "corr", round(float(np.corrcoef(est, real)[0, 1]), 3), "mean abs diff", round(float(np.abs(est - real).mean()), 3))
    g = add_gap(d.assign(season=2026))
    realg = add_gap(d[d["player_id"].isin([x["player_id"] for x in both if board[x["player_id"]].get("yprr") is not None])]
                    .assign(season=2026, yprr=lambda z: z["player_id"].map(lambda i: board[i]["yprr"])))
    m = g.set_index("player_id")["gap"].to_frame("est").join(realg.set_index("player_id")["gap"].rename("real")).dropna()
    print("gap on estimated vs real routes: corr", round(float(m["est"].corr(m["real"])), 3), "n", len(m))
    return len(both) >= 100 and not bad and not extra


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("kat", "run"):
        raise SystemExit("usage: python gap_bt.py kat|run")
    if not kat():
        raise SystemExit("STOP: the known-answer check failed")
    if mode == "kat":
        sys.exit(0)
    h = load_hist()
    coverage(h)
    res = {}
    for cut in (8, 6, 10):
        panel = build_panel(cut, h)
        panel.to_parquet(f"panel_{cut}.parquet")
        res[f"week_{cut}"] = report(panel)
        if cut == 8:
            res["shuffled_week_8"] = {pos: verdict(shuffled(panel)[lambda z: (z["pos"] == pos) & (z["rest_games"] >= MIN_REST_GAMES)]) for pos in POSITIONS}
    json.dump(res, open("result.json", "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))
