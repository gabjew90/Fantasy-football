"""Efficiency columns for the RB board (added to board.json by build_board.py).
fpoe_nt / fpoe : this season, half-PPR points over expected per opportunity (carries + targets),
                 without / with touchdowns (nflverse ffopportunity). opps26 = this season's opportunities.
fpoe_career_nt : no-TD, pooled 2012..cutoff; the page hides it under 50 career opportunities.
tps            : targets per offensive snap this season (blank under 40 snaps); tps_avg = pooled average of RBs with 40+ snaps.
pass_role      : target share, routes, route rate and targets per route (HeatRadar weekly routes)."""
import numpy as np
import pandas as pd

import fpoe as F

MIN_SNAPS = 40
MIN_ROUTES = 40    # under this his route rate and targets per route are left blank (the same floor as targets per snap)
MAX_FILLED = 0.5   # blank too when more than half his routes are filled in from snaps


def split_in_games(split, weeks):
    """split: {week: routes}, a real multi-week total the source split evenly. weeks: the weeks he played.
    The total goes on the split weeks he played, evenly, so none of it is lost to a week he sat; {} if he played none."""
    on = [w for w in split if w in weeks]
    return {w: sum(split.values()) / len(on) for w in on}


def pass_role(games, targets, team_targets, dropbacks, routes, through=None, min_routes=MIN_ROUTES, max_filled=MAX_FILLED):
    """One back's passing-game role over the games he played.
    games: [(team, week, offensive snaps)], one per week he played. targets: {week: his targets}.
    team_targets, dropbacks: {(team, week): count}. routes: {week: his route count}, only the weeks the source lists.
    through: the last week the route source reaches; the route numbers use his games up to it (None: every game).
    Target share = his targets / his team's targets in all his games.
    The route source mostly leaves out games with no target, so a game it does not list gets his snaps x his own
    routes per snap (from the listed games that have a snap count), at most the team's dropbacks that game.
    filled = the share of his routes that came that way. Route rate = routes / team dropbacks in those games, at most 1;
    targets per route = his targets in those games / routes. Both are None with no listed game, under min_routes routes,
    with more than max_filled of them filled in, or when an unlisted game cannot be filled (no snap count to scale by)."""
    tg = sum(targets.get(w, 0) for _, w, _ in games)
    tt = sum(team_targets.get((t, w), 0) for t, w, _ in games)
    out = dict(tshare=round(tg / tt, 3) if tt else None, pass_games=len(games), pass_targets=int(tg), route_games=0, route_span=0,
               routes=None, route_filled=None, route_rate=None, tprr=None, route_targets=None, pass_dropbacks=None)
    span = [g for g in games if through is None or g[1] <= through]
    listed = [(t, w, s) for t, w, s in span if w in routes]
    seen = sum(routes[w] for _, w, _ in listed)
    if not listed or not seen:
        return out
    base_snaps = sum(s for _, _, s in listed if s > 0)
    per_snap = sum(routes[w] for _, w, s in listed if s > 0) / base_snaps if base_snaps else None
    gaps = [(t, w, s) for t, w, s in span if w not in routes and s > 0]
    if gaps and per_snap is None:
        return out
    fill = sum(min(s * per_snap, dropbacks.get((t, w), s * per_snap)) for t, w, s in gaps)
    total, db = seen + fill, sum(dropbacks.get((t, w), 0) for t, w, _ in span)
    rtg = sum(targets.get(w, 0) for _, w, _ in span)
    out.update(route_games=len(listed), route_span=len(span), routes=round(total), route_filled=round(fill / total, 2), route_targets=int(rtg))
    if total >= min_routes and fill / total <= max_filled and db:
        out.update(route_rate=round(min(1.0, total / db), 3), tprr=round(rtg / total, 3), pass_dropbacks=int(db))
    return out


def pass_avg(rows):
    """Pooled averages over the backs with a route rate: (route rate, targets per route), None with none."""
    k = [r for r in rows if r.get("route_rate") is not None]
    rt, db = sum(r["routes"] for r in k), sum(r["pass_dropbacks"] for r in k)
    return (round(rt / db, 3) if db else None, round(sum(r["route_targets"] for r in k) / rt, 3) if rt else None)


def add(rows, ffw_path, part, season, cutoff, rb_targets):
    """rows: board player dicts (need id, targets). part: S.participation output.
    rb_targets: Series player_id -> targets this season for every RB (for the league average)."""
    ffw = F.load_ffw(ffw_path)
    cur = ffw[(ffw["season"] == season) & (ffw["week"] <= cutoff)].groupby("player_id")[["opps", "actual", "expected", "actual_nt", "expected_nt"]].sum()
    car = ffw[(ffw["season"] < season) | ((ffw["season"] == season) & (ffw["week"] <= cutoff))].groupby("player_id")[["opps", "actual_nt", "expected_nt"]].sum()
    p = part[(part["season"] == season) & (part["week"] <= cutoff)]
    snaps = p.groupby("player_id")["offense_snaps"].sum()
    rd = lambda v, n=3: None if v is None or pd.isna(v) else round(float(v), n)
    for r in rows:
        i = r["id"]; s = int(snaps.get(i, 0))
        r["snaps"] = s
        r["tps"] = rd(r["targets"] / s) if s >= MIN_SNAPS else None
        if i in cur.index and cur.loc[i, "opps"] > 0:
            c = cur.loc[i]
            r["opps26"] = int(c["opps"])
            r["fpoe_nt"] = rd((c["actual_nt"] - c["expected_nt"]) / c["opps"])
            r["fpoe"] = rd((c["actual"] - c["expected"]) / c["opps"])
        else:
            r["opps26"], r["fpoe_nt"], r["fpoe"] = 0, None, None
        if i in car.index and car.loc[i, "opps"] > 0:
            k = car.loc[i]
            r["opps_career"] = int(k["opps"]); r["fpoe_career_nt"] = rd((k["actual_nt"] - k["expected_nt"]) / k["opps"])
        else:
            r["opps_career"], r["fpoe_career_nt"] = 0, None
    rs = snaps.reindex(rb_targets.index).fillna(0); k = rs >= MIN_SNAPS   # pooled over RBs with 40+ snaps
    return round(float(rb_targets[k].sum() / rs[k].sum()), 3) if k.any() else None
