"""Build 2026 stash-board data (weeks 1..CUTOFF) using the reviewed snapshot() code."""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
import stash as S
import config as C
import wr as W

SEASON, CUTOFF = C.season_cutoff()
D = S.DATA
X_DIV, Y_DIV = 0.60, 100           # X = share of non-lead RB work ("clear #2"), Y = draft pick
MIN_CARRIES, MIN_TARGETS = 15, 10  # same floor as the historical universe

pbp, rosters, players, snaps = S.load([SEASON])
ev = S.attach_position(S.build_events(pbp), rosters, players)
ev_rb = ev[ev["pos"] == "RB"]
part = S.participation(snaps, players, rosters)
if part.attrs.get("fallback"):
    print("snap counts linked by team, position and name (no PFR id in nflverse's player table):", part.attrs["fallback"])
tg = S.team_games(ev)
weeks = range(1, CUTOFF + 1)
means = S.bucket_means(ev_rb[(ev_rb["season"] == SEASON) & ev_rb["week"].isin(weeks)])
b, leads = S.snapshot(ev_rb, part, tg, SEASON, weeks, means, rosters)
b = S.attach_draft(b, players)
pinfo = players.drop_duplicates("gsis_id").set_index("gsis_id")

# current roster status (latest roster week available)
rw = rosters[rosters["season"] == SEASON]
# rosters for the newest week are published team by team; use each team's latest week
team_latest = rw.groupby("team")["week"].max()
latest = (rw[rw["week"] == rw["team"].map(team_latest)]
          .drop_duplicates(["team", "gsis_id"]).set_index(["team", "gsis_id"]))
inj = pd.read_parquet(f"{D}/injuries.parquet")
inj = inj[inj["season"] == SEASON]
inj = inj[(inj["season_type"] == "REG") & inj["report_status"].notna() & (inj["week"] >= CUTOFF - 1)]  # recent only
inj = inj.sort_values("week").drop_duplicates("gsis_id", keep="last").set_index("gsis_id")
inj_week = int(inj["week"].max())
# current status: Sleeper's list (as on the WR + TE board); the weekly roster and injury report only as the fallback, since they lag
sleeper = W.sleeper_load(f"{D}/sleeper_status.json")
sid = rw.dropna(subset=["sleeper_id"]).drop_duplicates("gsis_id", keep="last").set_index("gsis_id")["sleeper_id"].astype(str).to_dict()
sl_row = lambda pid: sleeper["rows"].get(sid.get(pid)) if sleeper else None
no_sleeper = set()
if sleeper is None:
    print("DATA MISSING: no Sleeper status, using the weekly roster and injury report")


def status(pid, team):
    row = sl_row(pid)
    if row is not None:
        return W.rb_board_status(team, row)[0]
    if sleeper:
        no_sleeper.add(pid)
    if (team, pid) not in latest.index:
        return "Off roster"
    r = latest.loc[(team, pid)]
    if r["status"] != "ACT":
        return {"RES": "Reserve/IR", "INA": "Inactive", "DEV": "Practice squad"}.get(r["status"], r["status"])
    return ""


def injury(pid, team):
    """Sleeper's current designation (e.g. 'Out (Knee)'), else the latest game-status designation in the report (e.g. 'Wk 5: Out (Thumb)')."""
    row = sl_row(pid)
    if row is not None:
        return W.rb_board_status(team, row)[1]
    if pid in inj.index:
        r = inj.loc[pid]
        return f"Wk {int(r['week'])}: {r['report_status']} ({r['report_primary_injury']})"
    return ""


def age(pid):
    bd = pinfo["birth_date"].get(pid)
    if not isinstance(bd, str) or not bd:
        return None
    return round((pd.Timestamp.today() - pd.Timestamp(bd)).days / 365.25, 1)


# per-game RB opportunities and expected points for share stacks and slopes
e = ev_rb[(ev_rb["season"] == SEASON) & ev_rb["week"].isin(weeks)].copy()
e["xp"] = e["bucket"].map(means)
pg = e.groupby(["team", "game_id", "week", "player_id"]).agg(opps=("kind", "size"), xp=("xp", "sum"), pts=("pts", "sum")).reset_index()
snapped = set(map(tuple, part[(part["season"] == SEASON) & (part["offense_snaps"] > 0)][["team", "week", "player_id"]].values))
tg26 = tg[(tg["season"] == SEASON) & tg["week"].isin(weeks)]
part26 = part[(part["season"] == SEASON) & part["week"].isin(weeks)]
hurt = S.hurt_next(pd.read_parquet(f"{D}/schedule.parquet").query("season == @SEASON"),
                   pd.read_parquet(f"{D}/injuries.parquet").query("season == @SEASON"), rw)
exits = S.early_exits(part26, hurt)   # his own early exits: flagged in his weekly list, out of the page's trend
snap_pct = part26.groupby(["team", "week", "player_id"])["offense_pct"].max().to_dict()

leads = leads.set_index("team")
U = b[(b["carries"] >= MIN_CARRIES) | (b["targets"] >= MIN_TARGETS)].copy()

rows = []
for _, r in U.iterrows():
    L = leads.loc[r["team"]]
    games = tg26[tg26["team"] == r["team"]].sort_values("week")["game_id"].tolist()
    early, recent = games[:-3], games[-3:]
    t = pg[pg["team"] == r["team"]]
    def share(gs):
        tt = t[t["game_id"].isin(gs)]
        tot = tt["xp"].sum()
        return float(tt[tt["player_id"] == r["player_id"]]["xp"].sum() / tot) if tot else None
    absent_g = set(L["lead_absent_games"])
    weekly = []   # [week, his xp, team RB xp, starter missed (0/1), he played (0/1), his half-PPR pts,
                  #  he left early (0/1), his snap % or None]
    for _, gm in tg26[tg26["team"] == r["team"]].sort_values("week").iterrows():
        tt = t[t["game_id"] == gm["game_id"]]; me = tt[tt["player_id"] == r["player_id"]]
        key = (r["team"], gm["week"], r["player_id"])
        played = int(len(me) > 0 or key in snapped)
        sp = snap_pct.get(key)
        weekly.append([int(gm["week"]), round(float(me["xp"].sum()), 2), round(float(tt["xp"].sum()), 2),
                       int(gm["game_id"] in absent_g), played, round(float(me["pts"].sum()), 1),
                       int(key in exits), None if sp is None or pd.isna(sp) else round(float(sp) * 100)])
    lead_xp = float(L["lead_xp_pg"])
    role = r["role"]
    quad = None
    if role == "backup" and not r["lead_out_now"]:
        quad = "clear" if r["share_of_non_lead"] >= X_DIV else "split"
    rows.append(dict(
        id=r["player_id"], name=r["name"], team=r["team"], lead=pinfo["display_name"].get(r["lead_id"]),
        lead_id=r["lead_id"],
        x=round(float(r["share_of_non_lead"]), 3),
        earned=None if np.isnan(r["own_xp_pg"]) else round(float(r["own_xp_pg"]), 2), role=role,
        pick=int(r["draft_pick"]), rnd=None if pd.isna(r["draft_round"]) else int(r["draft_round"]),
        udfa=bool(r["draft_pick"] >= S.UDFA_PICK),
        share_nonlead=round(float(r["share_of_non_lead"]), 2),
        games=int(r["games"]), co_games=int(r["co_games"]), carries=int(r["carries"]), targets=int(r["targets"]),
        share_early=share(early), share_recent=share(recent), n_early=len(early),
        lead_out_games=int(r["lead_out_games"]),
        lead_out_pts=None if np.isnan(r["lead_out_pts_pg"]) else round(float(r["lead_out_pts_pg"]), 1),
        lead_out_now=bool(r["lead_out_now"]), quad=quad, played_last=bool(r["played_last"]),
        committee_ratio=round(float(r["committee_ratio"]), 2),
        lead_xp_pg=round(lead_xp, 2),
        lead_age=age(r["lead_id"]), lead_touch_pg=round(float(L["lead_touch_pg"]), 1),
        lead_inj=injury(r["lead_id"], r["team"]), lead_status=status(r["lead_id"], r["team"]),
        inj=injury(r["player_id"], r["team"]), status=status(r["player_id"], r["team"]), weekly=weekly,
    ))

# starters, one per team, for the "Show starters" chart under the 2x2: his share of ALL the team's RB
# expected points in the games he played in full (the 2x2's axis, share of NON-starter work, has no value for him)
starters = []
for team, L in leads.iterrows():
    pid, full = L["lead_id"], set(L["lead_full_games"])
    def share(gs):
        tf = pg[(pg["team"] == team) & pg["game_id"].isin(gs)]
        tot = float(tf["xp"].sum())
        return round(float(tf[tf["player_id"] == pid]["xp"].sum()) / tot, 3) if tot else None
    recent = full & set(list(L["team_game_ids"])[-3:])   # his current role: full games in the team's last 3
    me = e[(e["team"] == team) & (e["player_id"] == pid)]
    starters.append(dict(id=pid, name=pinfo["display_name"].get(pid, pid), team=team, role="starter",
                         share_all=share(recent) if recent else share(full), share_season=share(full), earned=round(float(L["lead_xp_pg"]), 2),
                         touch_pg=round(float(L["lead_touch_pg"]), 1), games=int(L["lead_games"]),
                         carries=int((me["kind"] == "carry").sum()), targets=int((me["kind"] == "target").sum()),
                         status=status(pid, team), inj=injury(pid, team)))

# share stacks per team: RB opportunities per game by player
stacks = {}
for team in sorted(U["team"].unique()):
    t = pg[pg["team"] == team]
    games = tg26[tg26["team"] == team].sort_values("week")
    absent = set(leads.loc[team, "lead_absent_games"])
    players_in = t.groupby("player_id")["opps"].sum().sort_values(ascending=False)
    lead_id = leads.loc[team, "lead_id"]
    keep = [lead_id] + [p for p in players_in.index if p != lead_id][:2]
    gl = []
    for _, g in games.iterrows():
        tt = t[t["game_id"] == g["game_id"]]
        seg = {pinfo["display_name"].get(p, p): int(tt[tt["player_id"] == p]["opps"].sum()) for p in keep}
        seg["Other RBs"] = int(tt[~tt["player_id"].isin(keep)]["opps"].sum())
        opp = g["game_id"].split("_")
        gl.append(dict(week=int(g["week"]), game=g["game_id"], lead_absent=g["game_id"] in absent, seg=seg))
    stacks[team] = dict(lead=pinfo["display_name"].get(leads.loc[team, "lead_id"]),
                        order=[pinfo["display_name"].get(p, p) for p in keep] + ["Other RBs"], games=gl)

import rb_extra as X
rbt = e[e["kind"] == "target"].groupby("player_id").size().reindex(e["player_id"].unique()).fillna(0)
tps_avg = X.add(rows + starters, f"{D}/ffopp_weekly.parquet", part, SEASON, CUTOFF, rbt)   # the same columns for starters
# passing-game role: target share from play-by-play; routes from HeatRadar's weekly table (RB rows, with its permission)
tt_ = W.targets_table(pbp, SEASON, CUTOFF)
tg_wk = tt_.groupby(["player_id", "week"]).size().to_dict()
team_tg = tt_.groupby(["team", "week"]).size().to_dict()
dbp = pbp[(pbp["season"] == SEASON) & (pbp["week"] <= CUTOFF) & (pbp["season_type"] == "REG") & (pbp["play_type"] != "no_play")
          & (pbp["two_point_attempt"].fillna(0) == 0) & (pbp["qb_dropback"] == 1)]
db_wk = dbp.groupby(["posteam", "week"]).size().to_dict()
rb_routes, rb_split, route_source, route_at, route_through = {}, {}, None, None, None
hr_rows, hr_at = W.heatradar_load(SEASON)
hr_rows = [x for x in hr_rows or [] if x["position"] == "RB"]
if hr_rows:
    hr_roster = rw.dropna(subset=["full_name"]).drop_duplicates(["gsis_id", "team"])[["gsis_id", "team", "full_name"]].to_dict("records")
    _, hr_rep = W.heatradar_match(hr_rows, hr_roster, tg_wk, db_wk, CUTOFF)
    print("heatradar RB", {k: hr_rep[k] for k in ("players", "rows", "through", "spread", "no_dropbacks")}, "targets within 1:", round(hr_rep["agree"], 3),
          "unmatched", hr_rep["unmatched"], "off", hr_rep["off"])
    if hr_rep["agree"] >= W.HEATRADAR_MIN_AGREE:
        # week-by-week counts; rb_split = the early-season rows that split a real multi-week total evenly (right as a season sum)
        rb_routes, rb_split = hr_rep["routes"], hr_rep["split_routes"]
        route_source, route_at, route_through = "heatradar", hr_at, hr_rep["through"]
    else:
        print("DATA MISSING: HeatRadar RB targets don't line up with nflverse, no route rate or targets per route")
else:
    print("DATA MISSING: no HeatRadar RB rows in the pull, no route rate or targets per route")
sn = part26[part26["offense_snaps"] > 0].groupby(["player_id", "week"]).agg(team=("team", "last"), snaps=("offense_snaps", "sum"))
tg_team = tt_.groupby(["player_id", "week"])["team"].last().to_dict()
for r_ in rows + starters:
    i_ = r_["id"]
    g_ = {int(w): (x["team"], int(w), int(x["snaps"])) for w, x in sn.loc[i_].iterrows()} if i_ in sn.index.get_level_values(0) else {}
    for (p_, w_), t_ in tg_team.items():   # a target in a game with no snap count on file still counts as a game
        if p_ == i_ and int(w_) not in g_:
            g_[int(w_)] = (t_, int(w_), 0)
    rt_ = {**X.split_in_games(rb_split.get(i_, {}), g_), **rb_routes.get(i_, {})}   # a week with its own count keeps it
    r_.update(X.pass_role(sorted(g_.values(), key=lambda x: x[1]), {w: n for (p_, w), n in tg_wk.items() if p_ == i_}, team_tg, db_wk, rt_, through=route_through))
route_rate_avg, tprr_avg = X.pass_avg(rows + starters)
tsh_ = [r_ for r_ in rows + starters if r_["tshare"] is not None]   # a back with no targets counts, at 0
tshare_avg = round(float(np.median([r_["tshare"] for r_ in tsh_])), 3) if tsh_ else None   # the middle back on the board
unlisted = [r_["route_filled"] for r_ in rows + starters if r_["route_filled"] is not None]
print("pass role: backs with routes", len(unlisted), "of", len(rows + starters), "; with a route rate", sum(r_["route_rate"] is not None for r_ in rows + starters),
      "; median share filled in", round(float(np.median(unlisted)), 2) if unlisted else None, "; averages", route_rate_avg, tprr_avg)
# the schedule ahead: each defense's number at a position, and each team's opponents through the playoff weeks
try:
    sched_ = W.schedule_block(pd.read_parquet(f"{D}/player_stats.parquet"), pd.read_parquet(f"{D}/schedule.parquet"), SEASON, CUTOFF)
except (KeyError, ValueError, OSError) as x_:   # a file or a column this needs is gone: the board still builds, and the page says there is no schedule data
    print("DATA MISSING: the schedule ahead could not be built:", repr(x_))
    sched_ = dict(sched={}, defense={}, missing=[], rules=W.sched_rules())
if sched_["missing"]:
    print("DATA MISSING: no weekly stats for these games, left out of the defense numbers:", sched_["missing"])
print("schedule ahead: teams", len(sched_["sched"]), "; softest playoff weeks",
      {p_: sorted((v_[p_]["rank"], t_, v_[p_]["avg"]) for t_, v_ in sched_["sched"].items() if v_[p_]["rank"] is not None)[:3] for p_ in ("RB",)})
hist = json.load(open(f"{C.HERE}/zone_rates.json", encoding="utf-8"))
out = dict(starters=starters, season=SEASON, through_week=CUTOFF, inj_week=inj_week, roster_week=int(rw["week"].max()),
           x_div=X_DIV, y_div=Y_DIV, floor=[MIN_CARRIES, MIN_TARGETS],
           means={k: round(float(v), 3) for k, v in means.items()}, players=rows, stacks=stacks, hist=hist, tps_avg=tps_avg,
           route_source=route_source, route_at=route_at, route_through=route_through, route_rate_avg=route_rate_avg, tprr_avg=tprr_avg,
           route_rules=dict(min=X.MIN_ROUTES, max_filled=X.MAX_FILLED), tshare_avg=tshare_avg, sched=sched_["sched"], defense=sched_["defense"], sched_rules=sched_["rules"], sched_missing=sched_["missing"], sched_test=W.sched_test_page(),
           status_source="sleeper" if sleeper else "roster", status_at=sleeper["at"] if sleeper else None,
           status_fallback=sorted(pinfo["display_name"].get(p, p) for p in no_sleeper))
json.dump(out, open(f"{C.OUT}/board.json", "w", encoding="utf-8"), default=lambda o: None)
print(len(rows), "players;", sum(r["quad"] is not None for r in rows), "placed;",
      sum(r["lead_out_now"] for r in rows), "lead-out-now;", sum(r["quad"] == "RT" for r in rows), "upper-right;",
      pd.Series([r["role"] for r in rows]).value_counts().to_dict())
print("no Sleeper row, roster status used:", sorted(pinfo["display_name"].get(p, p) for p in no_sleeper))
