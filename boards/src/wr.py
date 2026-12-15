"""Wide receiver opportunity and efficiency, current season through a cutoff week.

Target share   = player targets / team targets, counting only team-games the player played
                 (any offensive snap or any target). Per team, then pooled across teams for
                 traded players (sum of targets / sum of team targets in his games).
Air-yards share = player air yards on targets / team air yards on ALL pass attempts in his games
                 (throwaways included, negative air yards kept), matching nflverse.
WOPR           = 1.5 * target share + 0.7 * air-yards share.
Points over expected per target (half-PPR, receiving only, nflverse ffopportunity):
  no-TD:   [0.1 * (rec yards - exp) + 0.5 * (receptions - exp)] / targets
  with-TD: no-TD + 6 * (rec TDs - exp) / targets
  career:  no-TD, pooled over every season since 2012 plus current weeks <= cutoff
Yards per route run: real routes from SumerSports (real_routes). Only if those are missing or don't line up
with nflverse, the labeled estimate (route_yards):
  routes = snap share * team dropbacks / ROUTE_FACTOR[position], in his full games
SumerSports routes: permission from SumerSports (privacy@sumersports.com, 2026-11-04) for personal, non-commercial use on a
private board; a light weekly pull of the two public tables; not redistributed publicly or behind a paywall; SumerSports
attribution stays visible on the board. sumer_pull enforces one pull per NFL week with a local cache.
Route % by week: HeatRadar's public routes table, with its permission (contact@heatradar.app; WR and TE rows 2026-11-04, RB rows
2026-11-25) on the same terms: personal, non-commercial, a light weekly pull, not redistributed publicly or behind a paywall,
attribution visible. heatradar_pull enforces one pull per NFL week and keeps WR, TE and RB rows; the RB rows feed the RB board's
route rate and targets per route (rb_extra.pass_role).
"""
import json, os, re, time, urllib.request

import numpy as np
import pandas as pd

import stash as S


def targets_table(pbp, season, cutoff):
    """One row per target (regular season, no 2-pt, no sacks), with air yards."""
    p = pbp[(pbp["season"] == season) & (pbp["week"] <= cutoff) & (pbp["season_type"] == "REG")
            & (pbp["play_type"] == "pass") & (pbp["pass_attempt"] == 1)
            & (pbp["two_point_attempt"].fillna(0) == 0) & (pbp["sack"].fillna(0) == 0)
            & pbp["receiver_player_id"].notna()]
    return pd.DataFrame({"week": p["week"], "game_id": p["game_id"], "team": p["posteam"],
                         "player_id": p["receiver_player_id"], "air": p["air_yards"].fillna(0)})


def team_air(pbp, season, cutoff):
    """Team air yards per week over ALL pass attempts (incl. throwaways with no receiver), as nflverse."""
    p = pbp[(pbp["season"] == season) & (pbp["week"] <= cutoff) & (pbp["season_type"] == "REG")
            & (pbp["play_type"] == "pass") & (pbp["pass_attempt"] == 1)
            & (pbp["two_point_attempt"].fillna(0) == 0) & (pbp["sack"].fillna(0) == 0)]
    return p.groupby(["posteam", "week"])["air_yards"].sum().rename("ta").reset_index().rename(columns={"posteam": "team"})


def shares(t, part_wk, tair=None, exits=frozenset(), last_n=None, before_last=None):
    """t: targets_table. part_wk: (week, team, player_id, offense_snaps) for the season window.
    exits: stash.early_exits keys; those games count as not played (his role numbers use full games).
    last_n: the role numbers (shares, WOPR, tpg, games_full) use only his last `last_n` full games, by week;
    before_last: they use only his full games before his last `before_last`. Targets and games still count every game.
    Returns per player: targets, games, team_targets_in_games, tgt_share, air_share, wopr, team."""
    team_g = t.groupby(["team", "week"]).agg(tt=("player_id", "size"), ta=("air", "sum")).reset_index()
    if tair is not None:   # denominator over all pass attempts, matching nflverse
        team_g = team_g.drop(columns="ta").merge(tair, on=["team", "week"], how="left")
    pl_g = t.groupby(["team", "week", "player_id"]).agg(tg=("air", "size"), air=("air", "sum")).reset_index()
    snapped = part_wk[part_wk["offense_snaps"] > 0][["team", "week", "player_id"]]
    played = pd.concat([snapped, pl_g[["team", "week", "player_id"]]]).drop_duplicates()
    g_all = (played.merge(team_g, on=["team", "week"], how="inner")
                   .merge(pl_g, on=["team", "week", "player_id"], how="left")
                   .fillna({"tg": 0, "air": 0.0}))
    g = S.drop_early_exits(g_all, exits)
    if last_n and before_last:
        raise ValueError("shares: pass last_n or before_last, not both")
    if last_n or before_last:
        g = g.sort_values("week")
        back = g.groupby("player_id").cumcount(ascending=False)   # 0 = his latest full game
        g = g[back < last_n] if last_n else g[back >= before_last]
    last_team = g_all.sort_values("week").groupby("player_id")["team"].last()
    # targets and games count every game (they match nflverse); the role numbers use full games
    a = g_all.groupby("player_id").agg(targets=("tg", "sum"), games=("week", "size"))
    f = g.groupby("player_id").agg(targets_full=("tg", "sum"), games_full=("week", "size"),
                                   team_targets=("tt", "sum"), air=("air", "sum"), team_air=("ta", "sum"))
    a = a.join(f, how="inner")   # a player with only early-exit games has no role numbers
    a["tgt_share"] = a["targets_full"] / a["team_targets"]
    a["air_share"] = np.where(a["team_air"] != 0, a["air"] / a["team_air"], np.nan)
    a["wopr"] = 1.5 * a["tgt_share"] + 0.7 * a["air_share"]
    a["team"] = last_team
    a["tpg"] = a["targets_full"] / a["games_full"]
    return a.reset_index()


def rec_fpoe(ffw_raw, season, cutoff, career_min=50):
    """Receiving-only points over expected per target from ffopportunity weekly data."""
    d = ffw_raw.copy()
    d["season"] = d["season"].astype(int); d["week"] = d["week"].astype(int)
    f = lambda c: d[c].fillna(0)
    d["nt"] = 0.1 * (f("rec_yards_gained") - f("rec_yards_gained_exp")) + 0.5 * (f("receptions") - f("receptions_exp"))
    d["td"] = 6 * (f("rec_touchdown") - f("rec_touchdown_exp"))
    d["tg"] = f("rec_attempt")
    cur = d[(d["season"] == season) & (d["week"] <= cutoff)]
    car = d[(d["season"] < season) | ((d["season"] == season) & (d["week"] <= cutoff))]
    c = cur.groupby("player_id")[["nt", "td", "tg"]].sum()
    k = car.groupby("player_id")[["nt", "tg"]].sum()
    out = pd.DataFrame({
        "fpoe_nt": c["nt"] / c["tg"].where(c["tg"] > 0),
        "fpoe": (c["nt"] + c["td"]) / c["tg"].where(c["tg"] > 0),
    })
    out = out.join(pd.DataFrame({"fpoe_career_nt": k["nt"] / k["tg"].where(k["tg"] >= career_min),
                                 "career_targets": k["tg"]}), how="outer")
    return out


# Snap share x team dropbacks falls short of the dropbacks a player is really on the field for, since
# pass catchers sit more on run plays. Median of that ratio in 2025 participation data, 15+ targets.
ROUTE_FACTOR = {"WR": 0.933, "TE": 0.985}
MIN_ROUTES = 50   # under this his yards per route is left blank
AVG_MIN_ROUTES = 100   # players in a position's average
MIN_ROUTE_PCT = 0.25   # the 2x2 leaves off players under this share of team dropbacks (the user, 2026-11-04)
STASH_ROUTE_PCT = 0.70   # the Stashes view: a part-timer, under this share of team dropbacks (the user's small dot, 2026-11-04)
BUY_PPG = 10   # half-PPR points per game: the Buy-lows view's ceiling
FPOE_TIERS = (-0.25, 0, 0.25)   # points over expected per target, touchdowns included: the 2x2's color bands
USUAL_START = 10   # the finder's "usual 10+" box: the range a fantasy starter comes from
# Fixed results of the one-time test, 2026-11-04 (source page, backtest/): 2016-2025, snapshot after week 8, routes estimated. Not recomputed on a refresh.
# edge = points a game later against players with the same points a game so far, with its 95% range.
GAP_TEST = dict(seasons="2016–2025",
                WR=dict(edge=1.15, lo=0.73, hi=1.59, more=0.551, peers=0.427, n=1093),
                TE=dict(edge=1.24, lo=0.71, hi=1.80, more=0.625, peers=0.391, n=466),
                views=dict(buy=dict(WR=(2.27, 1.00, 3.43), TE=(1.07, 0.37, 1.83)),
                           low=dict(WR=(1.21, 0.43, 2.03), TE=(0.88, -0.46, 2.30)),
                           stash=dict(WR=(-0.77, -1.39, -0.12), TE=(-0.63, -1.23, -0.07))))


def real_routes(counts, pbp, part_wk, season, cutoff):
    """counts: {player id: dict(routes, yds)} over the season, every game. Same columns as route_yards; route
    participation = routes / his team's dropbacks in every game he had an offensive snap, at most 100%."""
    a = pd.DataFrame.from_dict(counts, orient="index", columns=["routes", "yds"], dtype=float)
    p = pbp[(pbp["season"] == season) & (pbp["week"] <= cutoff) & (pbp["season_type"] == "REG")
            & (pbp["play_type"] != "no_play") & (pbp["two_point_attempt"].fillna(0) == 0) & (pbp["qb_dropback"] == 1)]
    db = p.groupby(["posteam", "week"]).size().rename("db").reset_index().rename(columns={"posteam": "team"})
    g = part_wk[part_wk["offense_snaps"] > 0].merge(db, on=["team", "week"], how="inner")
    a["db"] = g.groupby("player_id")["db"].sum().reindex(a.index)
    a["yprr"] = (a["yds"] / a["routes"]).where(a["routes"] >= MIN_ROUTES)
    a["route_pct"] = (a["routes"] / a["db"]).clip(upper=1.0)
    return a


def route_yards(pbp, part_wk, pos, season, cutoff, exits=frozenset()):
    """Per player, over the games he had an offensive snap and did not leave early: receiving yards,
    estimated routes, yards per route and route participation (estimated routes / team dropbacks in those
    games, at most 100%). Dropbacks count sacks and scrambles, not penalties or 2-pt tries."""
    p = pbp[(pbp["season"] == season) & (pbp["week"] <= cutoff) & (pbp["season_type"] == "REG")
            & (pbp["play_type"] != "no_play") & (pbp["two_point_attempt"].fillna(0) == 0)]
    db = (p[p["qb_dropback"] == 1].groupby(["posteam", "week"]).size().rename("db").reset_index()
           .rename(columns={"posteam": "team"}))
    tg = p[(p["play_type"] == "pass") & (p["pass_attempt"] == 1) & (p["sack"].fillna(0) == 0) & p["receiver_player_id"].notna()]
    yds = (tg.groupby(["posteam", "week", "receiver_player_id"])["receiving_yards"].sum().rename("yds").reset_index()
             .rename(columns={"posteam": "team", "receiver_player_id": "player_id"}))
    ok = S.drop_early_exits(part_wk[part_wk["offense_snaps"] > 0], exits)
    g = (ok.merge(db, on=["team", "week"], how="inner")
           .merge(yds, on=["team", "week", "player_id"], how="left").fillna({"yds": 0.0}))
    g["routes"] = g["offense_pct"] * g["db"]
    a = g.groupby("player_id")[["yds", "routes", "db"]].sum()
    a["routes"] = a["routes"] / a.index.map(pos).map(ROUTE_FACTOR).to_numpy(dtype=float)
    a["yprr"] = (a["yds"] / a["routes"]).where(a["routes"] >= MIN_ROUTES)
    a["route_pct"] = (a["routes"] / a["db"]).clip(upper=1.0)
    return a


def half_ppr_ppg(stats, part_wk, season, cutoff, exits=frozenset()):
    """Half-PPR points per game (nflverse's fantasy points, TDs included) in the games he had an offensive
    snap and did not leave early. A game with a snap and no stat row counts as 0 points."""
    s = stats[(stats["season"] == season) & (stats["week"] <= cutoff) & (stats["season_type"] == "REG")]
    s = s.assign(pts=(s["fantasy_points"].fillna(0) + s["fantasy_points_ppr"].fillna(0)) / 2)[["week", "player_id", "pts"]]
    ok = S.drop_early_exits(part_wk[(part_wk["offense_snaps"] > 0) & (part_wk["week"] <= cutoff)], exits)
    g = ok.merge(s, on=["week", "player_id"], how="left").fillna({"pts": 0.0})
    return g.groupby("player_id")["pts"].mean()


def role_usual(rows, min_pct=MIN_ROUTE_PCT):
    """Adds usual (the points per game his WOPR and yards per route usually score) and gap (points per game - usual) to each
    player row. One straight-line fit per position, over the players on the chart; everyone else gets None."""
    for r in rows:
        r["usual"], r["gap"] = None, None
    for pos in {r["pos"] for r in rows}:
        ps = [r for r in rows if r["pos"] == pos and None not in (r["wopr"], r["yprr"], r["ppg"], r["route_pct"]) and r["route_pct"] >= min_pct]
        if len(ps) < 10:   # too few for a fit, as early in a season
            continue
        X = np.array([[1, r["wopr"], r["yprr"]] for r in ps], dtype=float)
        fit = X @ np.linalg.lstsq(X, np.array([r["ppg"] for r in ps], dtype=float), rcond=None)[0]
        for r, u in zip(ps, fit):
            r["usual"] = round(float(u), 1)
            r["gap"] = round(r["ppg"] - r["usual"], 1)


def route_avg(ry, pos_list):
    """Average yards per route at each position, pooled over players with AVG_MIN_ROUTES+ estimated routes;
    None for a position with no such player yet. ry: route_yards output with a pos column."""
    big = ry[ry["routes"] >= AVG_MIN_ROUTES].groupby("pos")[["yds", "routes"]].sum()
    return {p: round(float(big.loc[p, "yds"] / big.loc[p, "routes"]), 2) if p in big.index else None for p in pos_list}


def lead_ref(sh, pos):
    """Reference line for a position's board: the average target share and WOPR of each team's lead
    player at `pos` (the one with the most targets; ties by id). sh: shares() output with a pos column."""
    d = sh[sh["pos"] == pos].sort_values(["targets", "player_id"]).groupby("team").tail(1)
    return dict(share=round(float(d["tgt_share"].mean()), 2), wopr=round(float(d["wopr"].mean()) * 20) / 20, teams=len(d))


# Snap share vs target share (the user, 2026-10-21). Stated cutoffs, shown on the page; not tuned.
TREND = dict(min_games=4,      # full games needed before a player gets a group
             snap_up=3.0,      # snap share moving 3+ points a game (straight-line trend) = rising / falling
             tgt_up=1.5,       # target share up 1.5+ points a game = rising; less = flat
             floor_snap=40,    # under the target floor: last full game at 40%+ of snaps ...
             floor_jump=10)    # ... and 10+ points above his average in his earlier full games
GROUPS = ("Snaps and targets both up", "Snaps up, targets not yet", "Targets up, snaps flat", "Snaps down")   # plain names (the user, 2026-11-10)


def _slope(ys):
    n = len(ys)
    mx, my = (n - 1) / 2, sum(ys) / n
    return sum((i - mx) * (y - my) for i, y in enumerate(ys)) / sum((i - mx) ** 2 for i in range(n))


def full_games(weekly):
    """Weekly rows [week, targets, team targets, left early, snap %, top target earner out] that are a
    full game for the trend: not left early, no top-3 team target earner missing, snap % known."""
    return [w for w in weekly if not w[3] and not (len(w) > 5 and w[5]) and w[4] is not None]


def last_full_weeks(weekly, n, skip=()):
    """His last `n` weekly rows that are not games he left early (or weeks in `skip`): the same games
    shares(last_n=n) uses with those weeks added to its exits."""
    return [w for w in weekly if not w[3] and w[0] not in skip][-n:]


HURT_NOW = {"Out", "Doubtful", "Questionable", "IR"}
NEW_ROLE_MIN = 0.40   # the same view, a player with under 3 full games before his last three: his last-3 WOPR itself (a stated cutoff, not tested)
RISE_MIN = 0.15   # the "Rising, last 3" view: last-3 WOPR at least this much above his earlier games (a stated cutoff, not tuned; 0.10 let in 43 of 186)   # the listings the early-exit rule reads from the next game's report


def pending_exits(part_wk, injury_now, team_last, exits=frozenset()):
    """Games in each team's latest week that already meet the early-exit snap rule for a player Sleeper
    lists hurt now (HURT_NOW), before the next game's injury report exists to flag them.
    injury_now: {player_id: (team, Sleeper injury)} with team = the team he plays for. team_last: {team:
    latest week}. Returns (team, week, player_id) keys not already in exits."""
    hurt = {(tm, team_last[tm], pid) for pid, (tm, inj) in injury_now.items() if inj in HURT_NOW and tm in team_last}
    return S.early_exits(part_wk, hurt) - set(exits)


def l3_fields(weekly, wopr, games, games_full, skip=(), n=3, min_full=4, before=None, before_games=0, min_before=3):
    """(fields, ok) for WOPR over his last n full games. fields: wopr_l3 (None under min_full full games or
    with no WOPR), l3_weeks, l3_mate (those weeks with a top-3 target earner out, weekly[5]), l3_skip (weeks
    left out as pending early exits), wopr_before (WOPR in his full games before those, None under min_before
    of them; three, so a rise isn't measured against one or two early games) and l3_change (wopr_l3 - wopr_before). ok is False when shares() and the weekly rows picked a
    different number of games; the fields are then blank, so the page shows nothing rather than a wrong number."""
    blank = dict(wopr_l3=None, l3_weeks=[], l3_mate=[], l3_skip=[], wopr_before=None, l3_change=None)
    if games_full < min_full or wopr is None or pd.isna(wopr):
        return blank, True
    w = last_full_weeks(weekly, n, skip)
    if games != len(w):
        return blank, False
    b = None if before is None or pd.isna(before) or before_games < min_before else round(float(before), 3)
    return dict(wopr_l3=round(float(wopr), 3), l3_weeks=[x[0] for x in w], l3_mate=[x[0] for x in w if len(x) > 5 and x[5]],
                l3_skip=sorted(skip), wopr_before=b, l3_change=None if b is None else round(float(wopr) - b, 3)), True


def targets_per_route(targets, routes, pos, min_routes=None, avg_min=None):
    """Targets per route run: ({player: targets / routes, None under min_routes}, {position: pooled average over
    players with avg_min+ routes, None with none}). targets, routes, pos: dicts by player id; routes from the
    same games as the targets (every game he played, as SumerSports counts them)."""
    min_routes, avg_min = MIN_ROUTES if min_routes is None else min_routes, AVG_MIN_ROUTES if avg_min is None else avg_min
    per = {p: (round(targets.get(p, 0) / r, 3) if r and r >= min_routes else None) for p, r in routes.items()}
    avg = {}
    for ps in set(pos.values()):
        big = [p for p, r in routes.items() if pos.get(p) == ps and r and r >= avg_min]
        rt = sum(routes[p] for p in big)
        avg[ps] = round(sum(targets.get(p, 0) for p in big) / rt, 3) if rt else None
    return per, avg


def last2_tpg(weekly):
    """Targets per game over his last two games, skipping games he left early; None under two such games."""
    g = [w[1] for w in weekly if not w[3]][-2:]
    return sum(g) / 2 if len(g) == 2 else None


def role_group(weekly, t=TREND):
    """(group or None, snap trend, target-share trend, full games), trends in percentage points per
    game over his full games, named by GROUPS in this order: snaps up + targets up; snaps up, targets
    not; snaps flat, targets up; snaps down."""
    f = [w for w in full_games(weekly) if w[2]]
    if len(f) < t["min_games"]:
        return None, None, None, len(f)
    s, g = _slope([w[4] for w in f]), _slope([100 * w[1] / w[2] for w in f])
    if s >= t["snap_up"]:
        grp = GROUPS[0] if g >= t["tgt_up"] else GROUPS[1]
    elif s <= -t["snap_up"]:
        grp = GROUPS[3]
    else:
        grp = GROUPS[2] if g >= t["tgt_up"] else None
    return grp, round(s, 1), round(g, 1), len(f)


def snaps_up_under_floor(weekly, team_last_week, t=TREND):
    """For players under the target floor: his team's most recent game was a full game for him, at
    floor_snap%+ of snaps and floor_jump+ points above his average in his earlier full games (at least
    one earlier game). A jump weeks ago (he has since missed time, or his latest game was not a full
    one) does not count."""
    f = full_games(weekly)
    if len(f) < 2 or f[-1][0] != team_last_week:
        return False
    last, before = f[-1][4], [w[4] for w in f[:-1]]
    return last >= t["floor_snap"] and last - sum(before) / len(before) >= t["floor_jump"]


def team_env(pbp, season, cutoff, t):
    """Each team's passing environment through the cutoff: over every game, and over only the games its current
    quarterback started. A game's quarterback is the passer with the most dropbacks in it (passer_id, which also covers
    sacks and scrambles; a tie goes to the lower id). The current quarterback is the one from the team's latest game.
    t: targets_table. Per game: plays (passes and runs, no two-point tries), dropbacks, targets. Pass rate over expected =
    the mean of nflverse's pass_oe, in percentage points, over the plays that have one.
    Returns {team: dict(games, qb_id, qb_games, qb_weeks, qbs, db_pg, plays_pg, tgt_pg, proe, db_pg_qb, plays_pg_qb,
    tgt_pg_qb, proe_qb)}. The *_qb numbers cover the current quarterback's starts; qbs is [[week, quarterback id], ...]."""
    p = pbp[(pbp["season"] == season) & (pbp["week"] <= cutoff) & (pbp["season_type"] == "REG")
            & pbp["play_type"].isin(["pass", "run"]) & (pbp["two_point_attempt"].fillna(0) == 0)]
    g = p.groupby(["posteam", "week"]).agg(plays=("qb_dropback", "size"), db=("qb_dropback", "sum"),
                                           oe=("pass_oe", "sum"), oe_n=("pass_oe", "count")).reset_index()
    tg = t.groupby(["team", "week"]).size().rename("tg").reset_index().rename(columns={"team": "posteam"})
    g = g.merge(tg, on=["posteam", "week"], how="left").fillna({"tg": 0})
    d = p[(p["qb_dropback"] == 1) & p["passer_id"].notna()]
    q = (d.groupby(["posteam", "week", "passer_id"]).size().rename("n").reset_index()
          .sort_values(["posteam", "week", "n", "passer_id"], ascending=[True, True, False, True])
          .drop_duplicates(["posteam", "week"]))
    g = g.merge(q[["posteam", "week", "passer_id"]], on=["posteam", "week"], how="left")

    def per(z):
        n, oe_n = len(z), z["oe_n"].sum()
        if not n:
            return None, None, None, None
        return (round(float(z["db"].sum()) / n, 1), round(float(z["plays"].sum()) / n, 1), round(float(z["tg"].sum()) / n, 1),
                round(float(z["oe"].sum()) / oe_n, 1) + 0.0 if oe_n else None)   # + 0.0: a rounded -0.0 prints as 0.0

    out = {}
    for team, x in g.groupby("posteam"):
        x = x.sort_values("week")
        qb = x["passer_id"].iloc[-1]
        qb = qb if isinstance(qb, str) else None   # a latest game with no dropback on file
        mine = x[x["passer_id"] == qb] if qb else x.iloc[0:0]
        db, plays, tgt, proe = per(x)
        dbq, playsq, tgtq, proeq = per(mine)
        out[team] = dict(games=len(x), qb_id=qb, qb_games=len(mine), qb_weeks=[int(w) for w in mine["week"]],
                         qbs=[[int(w), i if isinstance(i, str) else None] for w, i in zip(x["week"], x["passer_id"])],
                         db_pg=db, plays_pg=plays, tgt_pg=tgt, proe=proe, db_pg_qb=dbq, plays_pg_qb=playsq, tgt_pg_qb=tgtq, proe_qb=proeq)
    return out


SCHED = dict(weeks=(15, 16, 17),   # the fantasy playoff weeks (Yahoo's and Sleeper's default, and both of the user's leagues)
             positions=("WR", "TE", "RB"),
             min_games=4,          # a defense gets a number from its 4th game (a stated floor, not tuned)
             tier_share=0.25)      # Soft = the softest quarter of the ranked teams (8 of 32), Hard = the hardest quarter (a stated cut, not tuned)
# The one-time check on past seasons (backtest/SCHED_PREREG.md, written first; sched_bt.py, run once 2026-11-25). Fixed here, not
# rerun on a refresh. Per position: slope of a team's weeks 15-17 scoring (against its own earlier usual) on its schedule number,
# with a 95% range; holds = that range lies above 0; gap = softest third of schedules minus the hardest third.
SCHED_TEST = {'seasons': '2016–2025', 'cutoff': 11,
              'RB': {'n': 320, 'slope': 0.511, 'lo': 0.103, 'hi': 0.97, 'holds': True, 'gap': 0.129, 'gap_lo': 0.025, 'gap_hi': 0.236},
              'TE': {'n': 320, 'slope': 0.291, 'lo': -0.016, 'hi': 0.612, 'holds': False, 'gap': 0.103, 'gap_lo': -0.044, 'gap_hi': 0.217},
              'WR': {'n': 320, 'slope': 0.218, 'lo': 0.077, 'hi': 0.353, 'holds': True, 'gap': 0.016, 'gap_lo': -0.039, 'gap_hi': 0.067}}


def sched_rules():
    """SCHED as plain lists, for the page."""
    return dict(weeks=list(SCHED["weeks"]), positions=list(SCHED["positions"]), min_games=SCHED["min_games"], tier_share=SCHED["tier_share"])


def sched_verdict(r):
    """One word for a position's fixed check result (a SCHED_TEST row), read from that row's own ranges: "wrong" = the
    slope's range lies below 0; "unproven" = it includes 0; "small" = it lies above 0 but the range of the softest third
    minus the hardest third includes 0; "holds" = both lie above 0. A label for the page, added after the run (2026-11-26);
    it reads the fixed numbers and is not a new test."""
    if r["hi"] < 0:
        return "wrong"
    if not r["lo"] > 0:
        return "unproven"
    return "holds" if r["gap_lo"] > 0 else "small"


def sched_test_page():
    """SCHED_TEST as the pages read it: each position's row also carries its sched_verdict. None while there is no result
    (the pages then say the number is not checked)."""
    if SCHED_TEST is None:
        return None
    return {k: dict(v, verdict=sched_verdict(v)) if isinstance(v, dict) else v for k, v in SCHED_TEST.items()}


def pos_points(stats, schedule, season, cutoff, positions=SCHED["positions"]):
    """Half-PPR points (nflverse's, rushing and touchdowns included) each team's players at a position scored in each game
    played through the cutoff. The games come from the schedule, so a game where nobody at the position touched the ball
    counts as 0. stats: nflverse weekly player stats; the position is the one on its row.
    Returns (rows, missing): rows = one per team, game and position (team, opp, week, pos, pts); missing = the (team, week)
    games with no stat row at all, which are left out rather than counted as 0."""
    sc = schedule[(schedule["season"] == season) & (schedule["game_type"] == "REG") & (schedule["week"] <= cutoff) & schedule["result"].notna()]
    games = pd.concat([pd.DataFrame({"team": sc["home_team"], "opp": sc["away_team"], "week": sc["week"]}),
                       pd.DataFrame({"team": sc["away_team"], "opp": sc["home_team"], "week": sc["week"]})], ignore_index=True)
    games["week"] = games["week"].astype(int)
    s = stats[(stats["season"] == season) & (stats["week"] <= cutoff) & (stats["season_type"] == "REG")]
    s = s.assign(week=s["week"].astype(int), pts=(s["fantasy_points"].fillna(0) + s["fantasy_points_ppr"].fillna(0)) / 2)
    have = set(zip(s["team"], s["week"]))
    played = [(t, w) in have for t, w in zip(games["team"], games["week"])]
    missing = sorted((t, w) for (t, w), ok in zip(zip(games["team"], games["week"]), played) if not ok)
    pts = (s[s["position"].isin(positions)].groupby(["team", "week", "position"])["pts"].sum()
           .rename_axis(["team", "week", "pos"]).reset_index())
    g = (games[played].merge(pd.DataFrame({"pos": list(positions)}), how="cross")
         .merge(pts, on=["team", "week", "pos"], how="left").fillna({"pts": 0.0}))
    return g, missing


def def_vs_pos(g, min_games=SCHED["min_games"]):
    """How much each defense allows to each position, against what the same offenses usually score.
    For every game: the offense's points at the position, and its usual = its average at that position in its OTHER games
    (this game left out, so a game is never part of its own yardstick). A defense's number = the points it allowed / the
    sum of those usuals - 1: +0.10 means the position scored 10% more than usual against it.
    g: pos_points rows. Returns {(defense, pos): dict(n, allowed_pg, usual_pg, over)}; over is None under min_games games
    or when the usuals add up to nothing. An offense with one game has no usual, so that game is left out."""
    tot = g.groupby(["team", "pos"])["pts"].agg(tsum="sum", tn="count")
    x = g.join(tot, on=["team", "pos"])
    x = x[x["tn"] >= 2]
    x = x.assign(usual=(x["tsum"] - x["pts"]) / (x["tn"] - 1))
    d = x.groupby(["opp", "pos"]).agg(n=("pts", "size"), allowed=("pts", "sum"), usual=("usual", "sum"))
    out = {}
    for (team, pos), r in d.iterrows():
        n, ok = int(r["n"]), r["n"] >= min_games and r["usual"] > 0
        out[team, pos] = dict(n=n, allowed_pg=round(float(r["allowed"]) / n, 1), usual_pg=round(float(r["usual"]) / n, 1),
                              over=round(float(r["allowed"] / r["usual"]) - 1, 3) + 0.0 if ok else None)   # + 0.0: a rounded -0.0 is stored as 0.0
    return out


def sched_ahead(schedule, season, cutoff, ratings, weeks=SCHED["weeks"], positions=SCHED["positions"], tier_share=SCHED["tier_share"]):
    """Each team's games after the cutoff through the last playoff week, with the opposing defense's number at each position.
    ratings: def_vs_pos output. Returns {team: dict(games=[dict(week, opp, home, playoff)], <pos>=dict(over, avg, rank, tier))}:
    over = one number per game (None where that defense has none), avg = their mean over the playoff-week games (None
    unless every one has a number), rank = 1 for the softest playoff weeks at that position (ties by team code), tier =
    "soft" for the first tier_share of the ranked teams (rounded down), "hard" for the last tier_share, "neutral" between
    them, None with no rank. A bye week has no game; a team with no game left in the window is not in the result."""
    sc = schedule[(schedule["season"] == season) & (schedule["game_type"] == "REG") & (schedule["week"] > cutoff) & (schedule["week"] <= max(weeks))]
    rows = {}
    for h, a, w in zip(sc["home_team"], sc["away_team"], sc["week"].astype(int)):
        rows.setdefault(h, []).append(dict(week=w, opp=a, home=True, playoff=w in weeks))
        rows.setdefault(a, []).append(dict(week=w, opp=h, home=False, playoff=w in weeks))
    out = {}
    for team, gs in rows.items():
        gs.sort(key=lambda x: x["week"])
        out[team] = dict(games=gs)
        for pos in positions:
            over = [(ratings.get((x["opp"], pos)) or {}).get("over") for x in gs]
            po = [v for v, x in zip(over, gs) if x["playoff"]]
            out[team][pos] = dict(over=over, avg=round(sum(po) / len(po), 3) + 0.0 if po and None not in po else None, rank=None, tier=None)
    for pos in positions:
        ranked = sorted((t for t in out if out[t][pos]["avg"] is not None), key=lambda t: (-out[t][pos]["avg"], t))
        k = int(round(len(ranked) * min(tier_share, 0.5), 6))   # never more than half, so the two ends cannot overlap; rounded first: 100 x 0.29 is 28.999...
        for i, t in enumerate(ranked):
            out[t][pos]["rank"] = i + 1
            out[t][pos]["tier"] = "soft" if i < k else "hard" if i >= len(ranked) - k else "neutral"
    return out


def schedule_block(stats, schedule, season, cutoff):
    """The schedule-ahead data both boards read: dict(sched=sched_ahead, defense={team: {pos: def_vs_pos row}}, missing=the
    games with no weekly stats, rules=SCHED as lists)."""
    g, missing = pos_points(stats, schedule, season, cutoff)
    ratings = def_vs_pos(g)
    defense = {}
    for (team, pos), r in ratings.items():
        defense.setdefault(team, {})[pos] = r
    return dict(sched=sched_ahead(schedule, season, cutoff, ratings), defense=defense, missing=[list(m) for m in missing],
                rules=sched_rules())


def mate_out(stacks):
    """team -> [(player id, weeks he was out or limited)] for its top-3 target earners (team_stacks)."""
    return {team: [(a["id"], set(a["weeks"])) for a in s["absences"]] for team, s in stacks.items()}


def flag_mate_out(weekly, team, pid, out):
    """Each weekly row + a 6th field: 1 when another of his team's top-3 target earners missed that week."""
    return [w[:5] + [int(any(w[0] in wk for m, wk in out.get(team, []) if m != pid))] for w in weekly]


def share_trend(t, part_wk, exits=frozenset()):
    """Per player: his week-by-week [week, targets, team targets, left early (0/1), snap % or None].
    Games played = any offensive snap or any target. Team bye weeks are not games, so they never
    count. Games he left early (`exits`, stash.early_exits) stay in the weekly list, flagged."""
    team_g = t.groupby(["team", "week"]).size().rename("tt").reset_index()
    pl_g = t.groupby(["team", "week", "player_id"]).size().rename("tg").reset_index()
    snapped = part_wk[part_wk["offense_snaps"] > 0][["team", "week", "player_id"]]
    played = pd.concat([snapped, pl_g[["team", "week", "player_id"]]]).drop_duplicates()
    pct = (part_wk.groupby(["team", "week", "player_id"])["offense_pct"].max() if "offense_pct" in part_wk
           else part_wk.groupby(["team", "week", "player_id"])["offense_snaps"].max() * np.nan).rename("pct").reset_index()
    g = (played.merge(team_g, on=["team", "week"], how="inner")
               .merge(pl_g, on=["team", "week", "player_id"], how="left").fillna({"tg": 0})
               .merge(pct, on=["team", "week", "player_id"], how="left")
               .sort_values(["player_id", "week"]))
    g["early"] = [k in exits for k in zip(g["team"], g["week"], g["player_id"])]
    rows = []
    for pid, d in g.groupby("player_id"):
        rows.append(dict(player_id=pid,
                         weekly=[[int(w), int(a), int(b), int(e), None if pd.isna(p) else round(float(p) * 100)]
                                 for w, a, b, e, p in zip(d["week"], d["tg"], d["tt"], d["early"], d["pct"])]))
    return pd.DataFrame(rows)


def team_stacks(t, part_wk, pos, names, n_keep=4, n_key=3, full_pct=0.25, grid_min=5, grid_rows=10, grid_recent=0.15):
    """Per team: target share by game for its top pass catchers (+ everyone else), the games each of
    its top `n_key` target earners missed (out = no snap and no target; limited = under 25% of snaps),
    who gained target share in those games vs games where he played a full game, and a player-by-week
    grid: the top grid_rows with grid_min+ targets, plus anyone at grid_recent+ of the targets in the team's last two games,
    each week [share, full/limited/out], plus his targets by week (tg)."""
    team_g = t.groupby(["team", "week"]).size().rename("tt")
    pl = t.groupby(["team", "week", "player_id"]).size().rename("tg").reset_index()
    pw = part_wk.set_index(["team", "week", "player_id"])
    snap_wk = set(zip(part_wk["team"], part_wk["week"]))
    label = lambda p: f"{names.get(p, p)} {pos.get(p, '') or ''}".strip()
    out = {}
    for team, tw in team_g.groupby(level="team"):
        weeks = sorted(int(w) for w in tw.index.get_level_values("week"))
        tp = pl[pl["team"] == team]
        tot = tp.groupby("player_id")["tg"].sum().sort_values(ascending=False)
        keep = list(tot.index[:n_keep])
        def share(p, w):
            r = tp[(tp["player_id"] == p) & (tp["week"] == w)]["tg"].sum()
            return r / tw.loc[(team, w)]
        def state(p, w):
            k = (team, w, p)
            snaps = float(pw.loc[k, "offense_snaps"]) if k in pw.index else 0.0
            tgs = tp[(tp["player_id"] == p) & (tp["week"] == w)]["tg"].sum()
            if snaps <= 0 and tgs == 0:
                return "out"
            if (team, w) in snap_wk and k in pw.index and float(pw.loc[k, "offense_pct"]) < full_pct:
                return "limited"
            if (team, w) in snap_wk and k not in pw.index and tgs > 0:
                return "limited"
            return "full"
        # a player's first game for this team onward (trades, late signings)
        first = tp.groupby("player_id")["week"].min()
        games = []
        for w in weeks:
            seg = {label(p): round(float(share(p, w)), 3) for p in keep}
            seg["Everyone else"] = round(max(0.0, 1 - sum(seg.values())), 3)
            miss = [[label(p), state(p, w)] for p in tot.index[:n_key] if w >= first[p] and state(p, w) != "full"]
            games.append(dict(week=w, team_targets=int(tw.loc[(team, w)]), seg=seg, missing=miss))
        absences = []
        for p in tot.index[:n_key]:
            wk = [w for w in weeks if w >= first[p]]
            mw = [w for w in wk if state(p, w) != "full"]
            fw = [w for w in wk if state(p, w) == "full"]
            if not mw or not fw:
                continue
            gains = []
            for q in tot.index:
                if q == p or pos.get(q) not in ("WR", "TE", "RB", "FB"):
                    continue
                pm = [w for w in mw if state(q, w) != "out"]; pf = [w for w in fw if state(q, w) != "out"]
                if not pm or not pf:
                    continue
                sm = sum(tp[(tp["player_id"] == q) & tp["week"].isin(pm)]["tg"]) / sum(tw.loc[(team, w)] for w in pm)
                sf = sum(tp[(tp["player_id"] == q) & tp["week"].isin(pf)]["tg"]) / sum(tw.loc[(team, w)] for w in pf)
                gains.append(dict(name=label(q), id=q, before=round(float(sf), 3), during=round(float(sm), 3)))
            gains.sort(key=lambda g: g["during"] - g["before"], reverse=True)
            absences.append(dict(name=label(p), id=p, weeks=mw, kinds=[state(p, w) for w in mw],
                                 own_share=round(float(sum(tp[(tp["player_id"] == p) & tp["week"].isin(fw)]["tg"]) / sum(tw.loc[(team, w)] for w in fw)), 3),
                                 gainers=[g for g in gains if g["during"] > g["before"]][:3]))
        rows = [p for p in tot.index if tot[p] >= grid_min][:grid_rows]
        rows += [p for p in tot.index if p not in rows and any(share(p, w) >= grid_recent for w in weeks[-2:])]   # a role that just started
        grid = [dict(name=label(p), id=p, cells=[[round(float(share(p, w)), 3), state(p, w)] for w in weeks],
                     tg=[int(tp[(tp["player_id"] == p) & (tp["week"] == w)]["tg"].sum()) for w in weeks]) for p in rows]
        key = [dict(name=label(p), id=p, share=round(float(tot[p] / tw.sum()), 3)) for p in tot.index[:n_key]]
        out[team] = dict(order=[label(p) for p in keep] + ["Everyone else"], games=games, absences=absences, weeks=weeks, grid=grid, key=key)
    return out


# A main target earner coming back: the other half of an absence (the user, 2026-11-25). Stated cutoffs, shown on
# the page; not tuned.
BACK = dict(min_share=0.15,   # the teammate: 15%+ of his team's targets in his own full games ...
            min_full=3,       # ... over at least three of them (two let in a backup's fill-in games) ...
            min_missed=2,     # ... with at least two team games out or limited
            min_games=2,      # a player's numbers with him and without him each need two full games
            min_over=0.10,    # listed: his season or last-3 WOPR is this far above his WOPR with the teammate ...
            recent=3)         # ... and the teammate is due back, or his run of full games started within the team's last three games
WW_BLANK = dict(wopr_with=None, share_with=None, tpg_with=None, n_with=0, wopr_without=None, share_without=None, tpg_without=None, n_without=0,
                wopr_team=None, share_team=None, tpg_team=None, n_team=0)


def returning(stack, here_now, hurt_last=frozenset(), b=BACK):
    """One team's main target earners who were out or limited for part of the season and are in the lineup now or due
    back. stack: one team_stacks entry (each grid row has his targets and full / limited / out by week). here_now:
    {player id: True when he is on this team and not listed out or doubtful now}; anyone else is skipped. hurt_last:
    the player ids on the injury report or IR for the team's latest game.
    A week before his first game for the team counts as missed: an arrival changes his teammates' numbers the way a
    return does, and is named "new" rather than "back".
    Returns [dict(id, name, share (his targets / the team's in his full games), played (the weeks he played in full),
    missed, missed_after (the missed weeks after his first full game: the ones to call an absence), kinds, state, since,
    recent)], biggest share first. state: "back" = full in the team's latest game, with a
    full game before his last missed week; "new" = full in the latest game, none before; "due" = out or limited in the
    latest game while in hurt_last (a player who sat it out with no listing lost his role or was rested: not counted).
    since: the first week of his current run of full games (None when due). recent: due, or since is within the
    team's last b["recent"] games."""
    weeks, tt = stack["weeks"], {g["week"]: g["team_targets"] for g in stack["games"]}
    out = []
    for r in stack["grid"]:
        if not here_now.get(r["id"]):
            continue
        st = [c[1] for c in r["cells"]]
        full = [w for w, s in zip(weeks, st) if s == "full"]
        miss = [w for w, s in zip(weeks, st) if s != "full"]
        if len(full) < b["min_full"] or len(miss) < b["min_missed"]:
            continue
        share = sum(n for n, s in zip(r["tg"], st) if s == "full") / sum(tt[w] for w in full)
        if share < b["min_share"]:
            continue
        if st[-1] == "full":
            since = next(w for i, w in enumerate(weeks) if all(s == "full" for s in st[i:]))
            state, recent = "back" if any(w < max(miss) for w in full) else "new", since >= weeks[-b["recent"]:][0]
        elif r["id"] in hurt_last:
            since, state, recent = None, "due", True
        else:
            continue
        out.append(dict(id=r["id"], name=r["name"], share=round(share, 3), played=full, missed=miss, missed_after=[w for w in miss if w > full[0]],
                        kinds=[s for s in st if s != "full"], state=state, since=since, recent=recent))
    return sorted(out, key=lambda x: (-x["share"], x["id"]))


def with_without(t, part_wk, tair, exits, team, mate):
    """Each player's role numbers in the team's games a returning teammate played in full ("with"), in the ones he was
    out or limited ("without"), and in all of the team's games ("team": his season numbers for a player who has only
    played here, and the right base for one who changed teams): {player id: dict(wopr_with, share_with, tpg_with,
    n_with, the same for _without and _team)}. Each side is shares() over those weeks, so a game the player left early
    stays out, as in his season numbers. A game the returning teammate himself left early (exits) is on neither the
    with nor the without side. A side with no full game keeps None and n 0. mate: one returning() entry."""
    tt, pw, out = t[t["team"] == team], part_wk[part_wk["team"] == team], {}
    left = {w for tm, w, p in exits if tm == team and p == mate["id"]}
    sides = (("with", [w for w in mate["played"] if w not in left]), ("without", [w for w in mate["missed"] if w not in left]),
             ("team", mate["played"] + mate["missed"]))
    for side, weeks in sides:
        s = shares(tt[tt["week"].isin(weeks)], pw[pw["week"].isin(weeks)], tair, exits)
        for pid, wopr, share, tpg, n in zip(s["player_id"], s["wopr"], s["tgt_share"], s["tpg"], s["games_full"]):
            out.setdefault(pid, dict(WW_BLANK)).update({f"wopr_{side}": None if pd.isna(wopr) else round(float(wopr), 3),
                                                        f"share_{side}": round(float(share), 3), f"tpg_{side}": round(float(tpg), 1), f"n_{side}": int(n)})
    return out


def back_fields(wopr_l3, l3_weeks, mate, ww, b=BACK):
    """One player's read against one returning teammate. wopr_l3, l3_weeks: the player's last-3 numbers (None / []
    when blank, or when those games were not all for this team). ww: his with_without entry, or None when he has none.
    Returns the teammate's id, name, state, since, missed, missed_after and recent, the with / without / team numbers,
    and: l3_without (how many of his last-3 games the teammate missed), over (his WOPR in this team's games, which is
    his season WOPR unless he changed teams, minus his WOPR with the teammate), over_l3
    (the same for his last-3 WOPR, only when the teammate missed one of those games), top (the larger of the two) and
    flag: the teammate is recent, both sides have b["min_games"] full games and a WOPR, and top is at least b["min_over"]."""
    ww = dict(ww or WW_BLANK)
    l3w = [w for w in l3_weeks if w in set(mate["missed"])]
    ok = ww["n_with"] >= b["min_games"] and ww["n_without"] >= b["min_games"] and ww["wopr_with"] is not None and ww["wopr_without"] is not None
    over = round(ww["wopr_team"] - ww["wopr_with"], 3) if ok and ww["wopr_team"] is not None else None
    over_l3 = round(wopr_l3 - ww["wopr_with"], 3) if ok and wopr_l3 is not None and l3w else None
    top = max((v for v in (over, over_l3) if v is not None), default=None)
    return dict(id=mate["id"], name=mate["name"], state=mate["state"], since=mate["since"], missed=mate["missed"], missed_after=mate["missed_after"], recent=mate["recent"],
                **ww, l3_without=len(l3w), over=over, over_l3=over_l3, top=top, flag=bool(mate["recent"]) and top is not None and top >= b["min_over"])


# ---------------- current status: Sleeper's public player list ----------------
SLEEPER_URL = "https://api.sleeper.app/v1/players/nfl"
SLEEPER_TEAM = {"LAR": "LA"}   # Sleeper codes that differ from nflverse
SLEEPER_POS = {"WR", "TE", "RB", "FB", "QB"}   # the positions that can show on this board
SLEEPER_LIST = {"IR", "PUP"}   # on a list: not back soon
SLEEPER_OUT = SLEEPER_LIST | {"Out", "Sus", "NA", "DNR", "COV"}   # not playing now


def sleeper_pull(path, now=None, fetch=None):
    """Save {"at": time, "rows": {sleeper id: [team, injury, body part]}} for the board's positions. Raises on an empty list and keeps the last file."""
    get = fetch or (lambda: urllib.request.urlopen(urllib.request.Request(SLEEPER_URL, headers={"User-Agent": "private-fantasy-board"}), timeout=120).read().decode("utf-8"))
    rows = {k: [SLEEPER_TEAM.get(v.get("team"), v.get("team")), v.get("injury_status"), v.get("injury_body_part")]
            for k, v in json.loads(get()).items() if v.get("position") in SLEEPER_POS}
    if len(rows) < 500:
        raise ValueError(f"only {len(rows)} players in Sleeper's list")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"at": time.time() if now is None else now, "rows": rows}, f)
    return len(rows)


def sleeper_load(path):
    """The saved list, or None when there is no file."""
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def current_status(team, row):
    """dict(text, ir, out) from a Sleeper row [team, injury, body part]; team is his nflverse team. text is "" for a healthy player on the same team."""
    sl_team, inj, body = row
    inj, body = (re.sub(r"[^\w /.-]", "", x) if x else x for x in (inj, body))   # outside text goes into the page: letters and simple punctuation only
    parts = []
    if sl_team is None:
        parts.append("No team")
    elif sl_team != team:
        parts.append(f"Now {sl_team}")
    if inj:
        parts.append(f"{inj} ({body})" if body and body != "Undisclosed" else inj)
    return dict(text=" · ".join(parts), ir=inj in SLEEPER_LIST, out=inj in SLEEPER_OUT or sl_team is None)


RB_CODES = {"Sus": "Suspended", "NA": "Not active", "DNR": "Did not report", "COV": "COVID list", "PUP": "IR"}   # PUP: on a list, shown as IR


def rb_board_status(team, row):
    """(status, inj) in the RB board's fields from a Sleeper row: status is "Reserve/IR" (the page's IR filter keys on it), "Now X",
    "Off roster" or ""; inj is the current designation, e.g. "Out (Knee)", empty for IR and healthy players."""
    sl_team, inj, body = row
    sl_team, inj, body = (re.sub(r"[^\w /.'-]", "", x) if x else x for x in (sl_team, inj, body))   # page text: letters, simple punctuation
    inj = RB_CODES.get(inj, inj)
    if sl_team is None:
        status = "Off roster"
    elif sl_team != team:
        status = f"Now {sl_team}"
    elif inj in SLEEPER_LIST:
        status = "Reserve/IR"
    else:
        status = ""
    # no tag for IR (the status says it) or a player with no team (Sleeper keeps a cut player's last designation)
    tag = "" if not inj or status in ("Reserve/IR", "Off roster") else (f"{inj} ({body})" if body and body != "Undisclosed" else inj)
    return status, tag


# ---------------- route % by week: HeatRadar ----------------
HEATRADAR_URL = "https://heatradar.app/nfl/routes"
HEATRADAR_CACHE = os.environ.get("HEATRADAR_CACHE", os.path.join(os.path.expanduser("~"), ".stash_boards", "heatradar"))
HEATRADAR_AGENT = "private-fantasy-board (weekly pull, permitted by HeatRadar 2026-11-04)"
HEATRADAR_POS = {"WR", "TE", "RB"}   # the permission covers receivers and tight ends (2026-11-04) and running backs (2026-11-25)
HEATRADAR_DATA = re.compile(r'<script[^>]*id="routes-data"[^>]*>(.*?)</script>', re.S)
HEATRADAR_KEEP = ("player", "team", "position", "week", "routes", "targets")
HEATRADAR_MIN_AGREE = 0.90   # share of player-weeks whose targets must line up with nflverse, or the weekly line stays off


def heatradar_parse(html, season):
    """WR, TE and RB rows from the page's data block, only the fields the board uses. Raises if the block, the season or the rows are off."""
    m = HEATRADAR_DATA.search(html)
    if not m:
        raise ValueError("no routes data on the HeatRadar page: its layout probably changed")
    raw = json.loads(m.group(1))
    if raw.get("season") != season:
        raise ValueError(f"HeatRadar has season {raw.get('season')}, wanted {season}")
    rows = [{k: p.get(k) for k in HEATRADAR_KEEP} for p in raw.get("players", []) if p.get("position") in HEATRADAR_POS]
    core = sum(r["position"] in ("WR", "TE") for r in rows)   # the WR + TE board needs these; RB rows alone are not a good page
    if core < 50 or any(r["player"] is None or r["week"] is None or r["routes"] is None for r in rows):
        raise ValueError(f"{core} HeatRadar WR and TE rows, or some rows are missing a name, week or routes")
    return rows


def heatradar_pull(season, now=None, fetch=None):
    """Download the table unless it was already pulled this NFL week. Returns True when it downloaded. A bad page raises and keeps the last pull.
    A pull that kept fewer positions than HEATRADAR_POS now has (the RB rows, added 2026-11-25) is pulled again once, the same week."""
    now = time.time() if now is None else now
    os.makedirs(HEATRADAR_CACHE, exist_ok=True)
    stamp = os.path.join(HEATRADAR_CACHE, "pulled.json")
    last = _sumer_stamp(stamp)
    if (last and last["season"] == season and sumer_week(last["at"]) == sumer_week(now)
            and HEATRADAR_POS <= set(last.get("pos", ("WR", "TE")))):   # a stamp from before positions were recorded kept WR and TE
        return False
    get = fetch or (lambda: urllib.request.urlopen(urllib.request.Request(HEATRADAR_URL, headers={"User-Agent": HEATRADAR_AGENT}), timeout=60).read().decode("utf-8", "replace"))
    rows = heatradar_parse(get(), season)
    with open(os.path.join(HEATRADAR_CACHE, "rows.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    with open(stamp, "w", encoding="utf-8") as f:
        json.dump({"season": season, "at": now, "pos": sorted(HEATRADAR_POS)}, f)
    return True


def heatradar_load(season):
    """(rows, pull time) for the season, or (None, None) when there is no readable pull."""
    try:
        last = _sumer_stamp(os.path.join(HEATRADAR_CACHE, "pulled.json"))
        if not last or last["season"] != season:
            return None, None
        with open(os.path.join(HEATRADAR_CACHE, "rows.json"), encoding="utf-8") as f:
            return json.load(f), last["at"]
    except (OSError, ValueError, KeyError) as e:
        print("DATA MISSING: the HeatRadar pull can't be read:", e)
        return None, None


def heatradar_spread(rows, exact=lambda x: False):
    """(player, team, week) of rows that are a multi-week total split evenly, not one game: a fraction of a route or target, or the same
    routes and targets as his row before or after, unless exact(row) says both rows' targets match nflverse, which makes them two real games.
    HeatRadar has these mostly in weeks 1-4 (Germie Bernard: 17.67 routes in each of weeks 1-3)."""
    by = {}
    for x in rows:
        by.setdefault((x["player"], x["team"]), []).append(x)
    out = set()
    for (player, team), g in by.items():
        g = sorted(g, key=lambda x: x["week"])
        key = [(x["routes"], x["targets"] or 0) for x in g]
        for i, x in enumerate(g):
            twin = any(0 <= n < len(g) and key[i] == key[n] and not (exact(x) and exact(g[n])) for n in (i - 1, i + 1))
            if x["routes"] % 1 or (x["targets"] or 0) % 1 or twin:
                out.add((player, team, x["week"]))
    return out


def heatradar_match(rows, roster, targets, dropbacks, cutoff, tol=3):
    """Join rows through the cutoff to nflverse ids and work out route % = routes / his team's dropbacks that week, at most 100, the same way as
    the season Route %. HeatRadar's own share isn't used: its denominator ran far off in some team-weeks (SF weeks 2-3, about 1.8x the dropbacks).
    roster rows: gsis_id, team, full_name, every team he was on. Name and team first, then a name only one player has, then a last name only one
    player on that team has (Chig / Chigoziem). targets: {(gsis_id, week): nflverse targets}. dropbacks: {(team, week): count}. A row more than
    tol targets off is dropped as a wrong join; spread-out rows (heatradar_spread) are left off.
    Returns ({gsis_id: {week: route %}}, report with players, rows, through, spread by week, no_dropbacks, unmatched, off, agree: the share within 1 target,
    routes: {gsis_id: {week: route count}} for the same rows, and split_routes: the same for a player's spread-out rows when their targets
    add up to his nflverse targets in those weeks within 1 (a real total, split evenly: right as a sum, not week by week))."""
    by_team, by_name, by_last = {}, {}, {}
    for r in roster:
        name = sumer_norm(r["full_name"])
        by_team.setdefault((name, r["team"]), set()).add(r["gsis_id"])
        by_name.setdefault(name, set()).add(r["gsis_id"])
        by_last.setdefault((name.split(" ")[-1], r["team"]), set()).add(r["gsis_id"])
    def ids_of(x):
        name = sumer_norm(x["player"])
        return by_team.get((name, x["team"])) or by_name.get(name) or by_last.get((name.split(" ")[-1], x["team"])) or set()

    def exact(x):
        ids = ids_of(x)
        return len(ids) == 1 and targets.get((next(iter(ids)), x["week"]), 0) == (x["targets"] or 0)

    spread = heatradar_spread(rows, exact)
    out, best, unmatched, off, close, spread_wk, no_db, split = {}, {}, set(), [], [], {}, [], {}
    for x in rows:
        if x["week"] > cutoff:
            continue
        if (x["player"], x["team"], x["week"]) in spread:
            spread_wk[x["week"]] = spread_wk.get(x["week"], 0) + 1
            ids = ids_of(x)
            if len(ids) == 1:
                split.setdefault(next(iter(ids)), []).append(x)
            continue
        ids = ids_of(x)
        if len(ids) != 1:
            unmatched.add(f"{x['player']} {x['team']}")
            continue
        pid = next(iter(ids))
        gap = abs(targets.get((pid, x["week"]), 0) - (x["targets"] or 0))
        if gap > tol:
            off.append(f"{x['player']} {x['team']} week {x['week']}: {x['targets']} vs {targets.get((pid, x['week']), 0)}")
            continue
        close.append(gap <= 1)
        db = dropbacks.get((x["team"], x["week"]))
        if not db:
            no_db.append(f"{x['team']} week {x['week']}")
            continue
        if x["routes"] >= best.get((pid, x["week"]), -1):   # the same player twice in a week: the bigger row
            best[(pid, x["week"])] = x["routes"]
            out.setdefault(pid, {})[x["week"]] = min(100, round(100 * x["routes"] / db))
    through = max((w for wk in out.values() for w in wk), default=None)
    counts, split_routes = {}, {}
    for (pid, week), n in best.items():
        counts.setdefault(pid, {})[week] = n
    for pid, g in split.items():
        wk = {}
        for x in g:   # the same player twice in a week: the bigger row, as above
            if x["week"] not in wk or x["routes"] > wk[x["week"]]["routes"]:
                wk[x["week"]] = x
        if abs(sum(x["targets"] or 0 for x in wk.values()) - sum(targets.get((pid, w), 0) for w in wk)) <= 1:
            split_routes[pid] = {w: x["routes"] for w, x in wk.items()}
    return out, dict(routes=counts, split_routes=split_routes, players=len(out), rows=len(close), through=through, spread=dict(sorted(spread_wk.items())), no_dropbacks=sorted(set(no_db)), unmatched=sorted(unmatched), off=off,
                     agree=sum(close) / len(close) if close else 0.0)


def with_routes(weekly, pid, route_weekly):
    """Each weekly row + a 7th field: his route % that week, or None."""
    wk = route_weekly.get(pid, {})
    return [w[:6] + [wk.get(w[0])] for w in weekly]


# ---------------- SumerSports routes ----------------
SUMER_CACHE = os.environ.get("SUMER_CACHE", os.path.join(os.path.expanduser("~"), ".stash_boards", "sumer"))
SUMER_WEEK = 7 * 24 * 3600
SUMER_WEEK_START = 5 * 24 * 3600 + 12 * 3600   # Tuesday 1970-01-06 12:00 UTC
SUMER_PAGES = {"WR": "wide-receiver", "TE": "tight-end"}
SUMER_AGENT = "private-fantasy-board (weekly pull, permitted by SumerSports 2026-11-04)"
SUMER_TEAM = {"ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU"}   # SumerSports codes that differ from nflverse
# the table's rows sit in the page as escaped JSON: \"routesRun\":270
SUMER_TOTALS = re.compile(r'\\"routesRun\\":(\d+),\\"receptions\\":\d+,\\"receivingYards\\":(-?\d+)')
SUMER_FIRST = re.compile(r'\\"footballName\\":(?:\\"(.*?)\\"|null)')   # a name or a jersey can be null
SUMER_LAST = re.compile(r'\\"lastName\\":(?:\\"(.*?)\\"|null)')
SUMER_JERSEY = re.compile(r'\\"jerseyNumber\\":(\d+|null)')
SUMER_CODE = re.compile(r'\\"sumerTeam\\":\{\\"teamCode\\":\\"(\w+)\\"')
SUMER_CURRENT = re.compile(r'\\"currentTeamCode\\":\\"(\w+)\\"')
SUMER_UPDATED = re.compile(r"\d\d-\d\d-\d{4} \d\d:\d\d [AP]M ET")
SUMER_SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}


def _sumer_stamp(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def sumer_week(t):
    """The NFL week t falls in: weeks turn over Tuesday 12:00 UTC, about when the tables update after Monday's game."""
    return int((t - SUMER_WEEK_START) // SUMER_WEEK)


def sumer_pull(season, now=None, fetch=None):
    """Download both tables unless they were already pulled this NFL week. Returns True when it downloaded.
    A page with no readable rows raises and leaves the last pull in place."""
    now = time.time() if now is None else now
    os.makedirs(SUMER_CACHE, exist_ok=True)
    stamp = os.path.join(SUMER_CACHE, "pulled.json")
    last = _sumer_stamp(stamp)
    if last and last["season"] == season and sumer_week(last["at"]) == sumer_week(now):
        return False
    get = fetch or (lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": SUMER_AGENT}), timeout=60).read().decode("utf-8", "replace"))
    pages = {pos: get(f"https://sumersports.com/players/{p}/?season={season}") for pos, p in SUMER_PAGES.items()}
    for pos, html in pages.items():
        if not sumer_parse(html):
            raise ValueError(f"no SumerSports rows on the {pos} page")
    for pos, html in pages.items():
        with open(os.path.join(SUMER_CACHE, f"{pos}.html"), "w", encoding="utf-8") as f:
            f.write(html)
    with open(stamp, "w", encoding="utf-8") as f:
        json.dump({"season": season, "at": now}, f)
    return True


def sumer_norm(name):
    """Lower case, letters and spaces only, no Jr./III: 'D.K. Metcalf' and 'DK Metcalf' come out the same."""
    words = re.sub(r"[^a-z ]", "", name.lower().replace("-", " ")).split()
    return " ".join(w for w in words if w not in SUMER_SUFFIX)


def sumer_parse(html):
    """One dict per table row: first, last, jersey, team (nflverse code), routes, yds. Raises if rows go unread."""
    rows, start = [], 0
    for m in SUMER_TOTALS.finditer(html):   # each row's player fields sit just before its totals
        seg = html[start:m.start()]
        start = m.end()
        first, last, jersey = SUMER_FIRST.findall(seg), SUMER_LAST.findall(seg), SUMER_JERSEY.findall(seg)
        code = SUMER_CODE.findall(seg) or SUMER_CURRENT.findall(seg)   # a player who changed teams has no sumerTeam
        if not (first and last and jersey and code):
            continue
        rows.append(dict(first=first[-1], last=last[-1], jersey=None if jersey[-1] == "null" else int(jersey[-1]),
                         team=SUMER_TEAM.get(code[-1], code[-1]), routes=int(m.group(1)), yds=int(m.group(2))))
    want = html.count('\\"routesRun\\":')
    if len(rows) != want:
        raise ValueError(f"read {len(rows)} of {want} SumerSports rows: the page layout probably changed")
    return rows


def sumer_updated(html):
    m = SUMER_UPDATED.search(re.sub(r"<!--.*?-->", "", html))
    return m.group(0) if m else None


def sumer_load(season):
    """Cached rows for the season as {position: rows} and the page's update time, or (None, None) when there are none."""
    last = _sumer_stamp(os.path.join(SUMER_CACHE, "pulled.json"))
    if not last or last["season"] != season:
        return None, None
    pages = {}
    for pos in SUMER_PAGES:
        with open(os.path.join(SUMER_CACHE, f"{pos}.html"), encoding="utf-8") as f:
            pages[pos] = f.read()
    try:
        return {pos: sumer_parse(h) for pos, h in pages.items()}, sumer_updated(pages["WR"])
    except ValueError as e:
        print("DATA MISSING:", e)
        return None, None


def sumer_match(rows, roster, yards, tol=30):
    """Join rows to nflverse ids. roster rows: gsis_id, team, jersey_number, full_name, last_name.
    Name and team first; last name and jersey next (a traded player); last name and team if only one fits.
    yards: {gsis_id: nflverse receiving yards}. A join more than tol yards off is dropped as wrong.
    Returns ({gsis_id: dict(routes, yds)}, report with matched, unmatched, off and agree)."""
    by_name, by_jersey, by_last = {}, {}, {}
    for r in roster:
        last = sumer_norm(r["last_name"])
        by_name[(sumer_norm(r["full_name"]), r["team"])] = r["gsis_id"]
        if r["jersey_number"] is not None:
            by_jersey.setdefault((last, int(r["jersey_number"])), []).append(r["gsis_id"])
        by_last.setdefault((last, r["team"]), []).append(r["gsis_id"])
    out, unmatched, off = {}, [], []
    for x in rows:
        if not x["last"]:   # a null name has nothing to join on
            unmatched.append(f"{x['first']} (no last name) {x['team']}, {x['routes']} routes")
            continue
        name, last = sumer_norm(f"{x['first']} {x['last']}"), sumer_norm(x["last"])
        pid = by_name.get((name, x["team"]))
        if pid is None and len(by_jersey.get((last, x["jersey"]), [])) == 1:
            pid = by_jersey[(last, x["jersey"])][0]
        if pid is None and len(by_last.get((last, x["team"]), [])) == 1:
            pid = by_last[(last, x["team"])][0]
        if pid is None:
            unmatched.append(f"{x['first']} {x['last']} {x['team']}")
        elif pid in yards and abs(yards[pid] - x["yds"]) > tol:
            off.append(f"{x['first']} {x['last']} {x['team']}: {x['yds']} vs {yards[pid]}")
        elif pid not in out or x["routes"] > out[pid]["routes"]:
            out[pid] = dict(routes=x["routes"], yds=x["yds"])
    close = [abs(yards[p] - v["yds"]) <= 3 for p, v in out.items() if p in yards]
    return out, dict(matched=len(out), unmatched=unmatched, off=off, agree=sum(close) / len(close) if close else 0.0)
