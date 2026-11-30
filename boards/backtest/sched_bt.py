"""One-time check of the playoff-week schedule number on past seasons. The rules are in SCHED_PREREG.md, written before
this ran. Usage, from this folder:
    python sched_bt.py fetch <src dir>   download and cache nflverse weekly stats and schedules; prints coverage only
    python sched_bt.py run <src dir>     the check: prints the result and writes sched_result.json
<src dir> holds the boards' wr.py, so every number comes from the same functions the page uses."""
import json, os, sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
CUT, SEASONS, DRAWS, SEED = 11, list(range(2016, 2026)), 2000, 1
KEEP = ["season", "week", "season_type", "team", "position", "fantasy_points", "fantasy_points_ppr"]
TEAM_NOW = {"OAK": "LV", "SD": "LAC", "STL": "LA"}   # the schedule keeps a moved team's old code; the weekly stats use today's


def season_rows(W, stats, schedule, season, cut=CUT):
    """(team rows, defense rows, missing) for one season; W is the boards' wr module.
    Team row: sched = its schedule number (the mean of its weeks 15-17 opponents' numbers through the cutoff, as the page
    shows it), out = its points at the position in weeks 15-17 over its own usual, minus 1. Its usual = its points per
    game through the cutoff in the games not against a weeks 15-17 opponent. A team with a scheduled weeks 15-17 game
    that was not played is left out.
    Defense row: sched = its number through the cutoff, out = the same ratio over weeks 15-17, each offense's usual as
    above (so never from a game against that defense). missing = games with no weekly stats (left out)."""
    weeks = W.SCHED["weeks"]
    early, _ = W.pos_points(stats, schedule, season, cut)
    ratings = W.def_vs_pos(early)
    ahead = W.sched_ahead(schedule, season, cut, ratings)
    full, missing = W.pos_points(stats, schedule, season, max(weeks))
    late = full[full["week"].isin(weeks)]
    # the yardstick: a team's early games that were NOT against a defense it meets again in weeks 15-17. Such a game is
    # inside that defense's number, so keeping it would let one early game move the schedule number and the yardstick together.
    again = late.groupby("team")["opp"].agg(set).to_dict()
    apart = early[[o not in again.get(t, ()) for t, o in zip(early["team"], early["opp"])]]
    usual = apart.groupby(["team", "pos"])["pts"].mean().to_dict()
    late = late.assign(usual=[usual.get(k, np.nan) for k in zip(late["team"], late["pos"])])
    teams, defs = [], []
    for (team, pos), x in late.groupby(["team", "pos"]):
        a, u = (ahead.get(team) or {}).get(pos), usual.get((team, pos))
        if a is None or a["avg"] is None or u is None or not u > 0:
            continue
        if len(x) != sum(g["playoff"] for g in ahead[team]["games"]):   # a scheduled weeks 15-17 game was not played: the number covers an opponent it never met
            continue
        teams.append(dict(season=season, team=team, pos=pos, sched=a["avg"], out=float(x["pts"].sum() / (u * len(x)) - 1), games=len(x)))
    for (opp, pos), x in late.dropna(subset=["usual"]).groupby(["opp", "pos"]):
        r = ratings.get((opp, pos))
        if r is None or r["over"] is None or not x["usual"].sum() > 0:
            continue
        defs.append(dict(season=season, team=opp, pos=pos, sched=r["over"], out=float(x["pts"].sum() / x["usual"].sum() - 1), games=len(x)))
    return teams, defs, missing


def slope(d):
    """Least-squares slope of out on sched."""
    return float(np.polyfit(d["sched"].to_numpy(float), d["out"].to_numpy(float), 1)[0])


def spearman(d):
    return float(d["sched"].rank().corr(d["out"].rank()))


def third_gap(d):
    """Within each season: the mean outcome of the third of rows with the highest sched minus the third with the lowest
    (ties by team code); then the mean over seasons. A season with fewer than three rows is skipped."""
    gaps = []
    for _, s in d.groupby("season"):
        s, k = s.sort_values(["sched", "team"]), len(s) // 3
        if k:
            gaps.append(s["out"].iloc[-k:].mean() - s["out"].iloc[:k].mean())
    return float(np.mean(gaps)) if gaps else float("nan")


def interval(d, f, draws=DRAWS, seed=SEED):
    """95% interval for f(d) from resampling whole seasons with replacement. A season drawn twice counts as two seasons."""
    by = [x for _, x in d.groupby("season")]
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(draws):
        pick = rng.integers(0, len(by), len(by))
        vals.append(f(pd.concat([by[j].assign(season=i) for i, j in enumerate(pick)], ignore_index=True)))
    return [round(float(np.percentile(vals, 2.5)), 3), round(float(np.percentile(vals, 97.5)), 3)]


def summarize(d, draws=DRAWS, seed=SEED):
    """Per position: n, seasons, slope with its interval, holds (the interval lies above 0), the softest-third minus
    hardest-third gap with its interval, and the rank correlation."""
    out = {}
    for pos, x in d.groupby("pos"):
        lo, hi = interval(x, slope, draws, seed)
        glo, ghi = interval(x, third_gap, draws, seed)
        out[pos] = dict(n=len(x), seasons=int(x["season"].nunique()), slope=round(slope(x), 3), lo=lo, hi=hi, holds=bool(lo > 0),
                        gap=round(third_gap(x), 3), gap_lo=glo, gap_hi=ghi, spearman=round(spearman(x), 3))
    return out


def load():
    """(weekly stats, schedule), the schedule's team codes brought in line with the stats'."""
    schedule = pd.read_parquet(os.path.join(DATA, "schedule.parquet"))
    schedule = schedule.assign(home_team=schedule["home_team"].replace(TEAM_NOW), away_team=schedule["away_team"].replace(TEAM_NOW))
    return pd.read_parquet(os.path.join(DATA, "stats.parquet")), schedule


def fetch(W):
    import nflreadpy as nfl
    os.makedirs(DATA, exist_ok=True)
    sc = nfl.load_schedules().to_pandas()
    sc[sc["season"].isin(SEASONS)].to_parquet(os.path.join(DATA, "schedule.parquet"))
    nfl.load_player_stats(SEASONS, summary_level="week").to_pandas()[KEEP].to_parquet(os.path.join(DATA, "stats.parquet"))
    stats, schedule = load()
    for season in SEASONS:   # coverage only: no outcome is computed or printed here
        g, missing = W.pos_points(stats, schedule, season, max(W.SCHED["weeks"]))
        print(season, "team-games with stats:", len(g) // len(W.SCHED["positions"]), "weeks:", int(g["week"].min()), "to", int(g["week"].max()),
              "missing:", missing)


def run(W):
    stats, schedule = load()
    teams, defs, missing = [], [], {}
    for season in SEASONS:
        t, d, m = season_rows(W, stats, schedule, season)
        teams += t
        defs += d
        if m:
            missing[str(season)] = [list(x) for x in m]
    if missing:   # a played game with no stat rows means the two sources disagree (a team code, a lagging file): fix that first
        sys.exit(f"not run: games with no weekly stats {missing}")
    res = dict(seasons=f"{SEASONS[0]}–{SEASONS[-1]}", cutoff=CUT, weeks=list(W.SCHED["weeks"]), draws=DRAWS, seed=SEED,
               schedule=summarize(pd.DataFrame(teams)), defense=summarize(pd.DataFrame(defs)), missing=missing)
    with open(os.path.join(HERE, "sched_result.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))
    print("wr.SCHED_TEST =", repr(sched_test(res)))


TEST_KEYS = ("n", "slope", "lo", "hi", "holds", "gap", "gap_lo", "gap_hi")


def sched_test(res):
    """The result in the shape the boards read (wr.SCHED_TEST): seasons, cutoff, and one dict per position."""
    return dict(seasons=res["seasons"], cutoff=res["cutoff"], **{pos: {k: r[k] for k in TEST_KEYS} for pos, r in res["schedule"].items()})


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("fetch", "run"):
        sys.exit(__doc__)
    sys.path.insert(0, sys.argv[2])
    import wr
    (fetch if sys.argv[1] == "fetch" else run)(wr)
