"""Build the WR + TE board data: this season through the cutoff, 10+ targets."""
import json, sys
import numpy as np, pandas as pd
sys.path.insert(0, ".")
import stash as S, wr as W, config as C

(SEASON, CUTOFF), MIN_T = C.season_cutoff(), 10   # lowered from 15 (the user, 2026-11-04) so risers like Omar Cooper Jr. show
SMALL_SAMPLE = 15   # under this the player's summary says the numbers rest on few targets
POSITIONS = ("WR", "TE")
pbp, rosters, players, snaps = S.load([SEASON])
part = S.participation(snaps, players, rosters)
if part.attrs.get("fallback"):
    print("snap counts linked by team, position and name (no PFR id in nflverse's player table):", part.attrs["fallback"])
pw = part[(part["season"] == SEASON) & (part["week"] <= CUTOFF)]
t = W.targets_table(pbp, SEASON, CUTOFF)
hurt = S.hurt_next(pd.read_parquet(f"{S.DATA}/schedule.parquet").query("season == @SEASON"),
                   pd.read_parquet(f"{S.DATA}/injuries.parquet").query("season == @SEASON"), rosters[rosters["season"] == SEASON])
exits = S.early_exits(pw, hurt)   # games he left early (hurt) count as not played in his role numbers
TAIR = W.team_air(pbp, SEASON, CUTOFF)
sh = W.shares(t, pw, TAIR, exits)
L3_N, L3_MIN_FULL = 3, 4   # WOPR over his last 3 full games; shown from 4 full games, where it can differ from the season
# position: latest weekly roster position within the window
r = rosters[(rosters["season"] == SEASON) & (rosters["week"] <= CUTOFF)].sort_values("week")
pos = r.drop_duplicates("gsis_id", keep="last").set_index("gsis_id")["position"]
sh["pos"] = sh["player_id"].map(pos)
ff = pd.read_parquet(f"{S.DATA}/ffopp_weekly.parquet")
fp = W.rec_fpoe(ff, SEASON, CUTOFF)
tr = W.share_trend(t, pw, exits=exits).set_index("player_id")
U = sh[sh["pos"].isin(POSITIONS) & (sh["targets"] >= MIN_T)].join(fp, on="player_id").join(tr, on="player_id")
# targets per snap: targets and snaps from the same games (an offensive snap, not left early)
ok = S.drop_early_exits(pw[pw["offense_snaps"] > 0], exits)[["team", "week", "player_id", "offense_snaps"]]
tw = t.groupby(["team", "week", "player_id"]).size().rename("tg").reset_index()
ts = ok.merge(tw, on=["team", "week", "player_id"], how="left").fillna({"tg": 0}).groupby("player_id")[["tg", "offense_snaps"]].sum()
ts["pos"] = ts.index.map(pos)
big = ts[ts["offense_snaps"] >= 100].groupby("pos")[["tg", "offense_snaps"]].sum()
tps_avg = {p: round(float(big.loc[p, "tg"] / big.loc[p, "offense_snaps"]), 3) if p in big.index else None for p in POSITIONS}   # none early in a season
tps = {p: (round(float(a / s), 3) if s >= 50 else None) for p, a, s in zip(ts.index, ts["tg"], ts["offense_snaps"])}
stats = pd.read_parquet(f"{S.DATA}/player_stats.parquet")
ry, route_source, route_updated = W.route_yards(pbp, pw, pos, SEASON, CUTOFF, exits), "estimate", None
sumer_rows, sumer_updated = W.sumer_load(SEASON)
if sumer_rows:
    st = stats[(stats["season"] == SEASON) & (stats["week"] <= CUTOFF) & (stats["season_type"] == "REG")]
    nfl_yards = st.groupby("player_id")["receiving_yards"].sum().to_dict()
    rl = r.drop_duplicates("gsis_id", keep="last")[["gsis_id", "team", "jersey_number", "full_name", "last_name"]]
    roster_rows = [{k: (None if pd.isna(v) else v) for k, v in x.items()} for x in rl.to_dict("records")]
    counts, reps = {}, {}
    for p_, rows_ in sumer_rows.items():
        c_, reps[p_] = W.sumer_match(rows_, roster_rows, nfl_yards)
        counts.update(c_)
    print("sumer", sumer_updated, {p_: (x["matched"], round(x["agree"], 3)) for p_, x in reps.items()})
    print("sumer unmatched", {p_: x["unmatched"] for p_, x in reps.items()})
    print("sumer off", {p_: x["off"] for p_, x in reps.items()})
    if all(x["agree"] >= 0.8 for x in reps.values()):   # same weeks as this build: yards line up with nflverse
        ry, route_source, route_updated = W.real_routes(counts, pbp, pw, SEASON, CUTOFF), "sumer", sumer_updated
    else:
        print("DATA MISSING: SumerSports yards don't line up with nflverse through this cutoff, using the estimate")
else:
    print("DATA MISSING: no SumerSports pull for this season, using the estimate")
route_weekly, route_weekly_source, route_weekly_at, route_weekly_through = {}, None, None, None
hr_rows, hr_at = W.heatradar_load(SEASON)
hr_rows = [x for x in hr_rows or [] if x["position"] in POSITIONS]   # the pull also keeps RB rows, for the RB board
if hr_rows:
    hr_roster = r.dropna(subset=["full_name"]).drop_duplicates(["gsis_id", "team"])[["gsis_id", "team", "full_name"]].to_dict("records")
    hr_p = pbp[(pbp["season"] == SEASON) & (pbp["week"] <= CUTOFF) & (pbp["season_type"] == "REG") & (pbp["play_type"] != "no_play") & (pbp["two_point_attempt"].fillna(0) == 0) & (pbp["qb_dropback"] == 1)]
    hr_out, hr_rep = W.heatradar_match(hr_rows, hr_roster, t.groupby(["player_id", "week"]).size().to_dict(), hr_p.groupby(["posteam", "week"]).size().to_dict(), CUTOFF)
    print("heatradar", {k: hr_rep[k] for k in ("players", "rows", "through", "spread", "no_dropbacks")}, "targets within 1:", round(hr_rep["agree"], 3), "unmatched", hr_rep["unmatched"], "off", hr_rep["off"])
    if hr_rep["agree"] >= W.HEATRADAR_MIN_AGREE:
        route_weekly, route_weekly_source, route_weekly_at, route_weekly_through = hr_out, "heatradar", hr_at, hr_rep["through"]
    else:
        print("DATA MISSING: HeatRadar targets don't line up with nflverse, the cards keep the season route line")
else:
    print("DATA MISSING: no HeatRadar pull for this season, the cards keep the season route line")
ry["pos"] = ry.index.map(pos)
yprr_avg = W.route_avg(ry, POSITIONS)
yprr, routes, route_pct = ry["yprr"].dropna().to_dict(), ry["routes"].dropna().to_dict(), ry["route_pct"].dropna().to_dict()
ppg = W.half_ppr_ppg(stats, pw, SEASON, CUTOFF, exits).to_dict()
allpos = r.drop_duplicates("gsis_id", keep="last").set_index("gsis_id")["position"].to_dict()
stacks = W.team_stacks(t, pw, allpos, players.drop_duplicates("gsis_id").set_index("gsis_id")["display_name"].to_dict())
MO = W.mate_out(stacks)
pinfo = players.drop_duplicates("gsis_id").set_index("gsis_id")
# current status: team's latest roster week
rw = rosters[rosters["season"] == SEASON]
lw = rw.groupby("team")["week"].max()
latest = (rw[rw["week"] == rw["team"].map(lw)].sort_values("week")
          .drop_duplicates("gsis_id", keep="last").set_index("gsis_id")[["team", "status"]])   # by player
STATUS = {"ACT": "", "RES": "Reserve/IR", "INA": "Inactive", "DEV": "Practice squad", "CUT": "Released", "TRD": "Traded"}
# current status: Sleeper's list; the weekly roster only as a labeled fallback, since it can be a week or more old
sleeper = W.sleeper_load(f"{S.DATA}/sleeper_status.json")
sid = rw.dropna(subset=["sleeper_id"]).drop_duplicates("gsis_id", keep="last").set_index("gsis_id")["sleeper_id"].astype(str).to_dict()
no_sleeper = []
if sleeper is None:
    print("DATA MISSING: no Sleeper status, using the weekly roster's")


def status_of(pid, team, name):
    """dict(text, ir, out) now. The roster's status is the fallback for a player Sleeper's list doesn't have."""
    row = sleeper["rows"].get(sid.get(pid)) if sleeper else None
    if row is not None:
        return W.current_status(team, row)
    if sleeper:
        no_sleeper.append(name)
    if pid not in latest.index:
        return dict(text="Off roster", ir=False, out=True)
    lt, ls = latest.loc[pid, "team"], latest.loc[pid, "status"]
    ir = lt == team and ls == "RES"
    return dict(text=STATUS.get(ls, ls) if lt == team else f"Now {lt}", ir=ir, out=ir or ls in ("INA", "CUT"))


print("early-exit games (all positions):", len(exits))
# last-3 WOPR: a game in his team's latest week that meets the snap rule while Sleeper lists him hurt now is left out
# of the window before the next game's report flags it (it carries a third of the weight there); the season numbers
# keep the report's rule
team_last = t.groupby("team")["week"].max().to_dict()
inj_now = {}
if sleeper:
    for pid_, tm_ in zip(U["player_id"], U["team"]):
        row_ = sleeper["rows"].get(sid.get(pid_))
        if row_ is not None and row_[0] == tm_:
            inj_now[pid_] = (tm_, row_[1])
pending = W.pending_exits(pw, inj_now, team_last, exits)
print("last-3 window, pending early exits:", sorted(pending))
l3 = W.shares(t, pw, TAIR, exits | pending, last_n=L3_N).set_index("player_id")
l3b = W.shares(t, pw, TAIR, exits | pending, before_last=L3_N).set_index("player_id")   # his full games before the window
# targets per route run: real route counts only; with the estimate the board keeps targets per snap
if route_source == "sumer":
    # only where SumerSports' yards match nflverse's within 3: then its routes cover the same games as the targets
    # (the pull's own check allows 30 yards, which a week's lag can pass)
    same = [p_ for p_, y_ in ry["yds"].dropna().items() if p_ in nfl_yards and abs(nfl_yards[p_] - y_) <= 3]
    tprr, tprr_avg = W.targets_per_route(sh.set_index("player_id")["targets"].to_dict(), ry.loc[same, "routes"].dropna().to_dict(), ry.loc[same, "pos"].dropna().to_dict())
    print("targets per route: players with matching yards", len(same), "of", int(ry["routes"].notna().sum()))
else:
    tprr, tprr_avg = {}, None
# team passing environment: every game, and the current quarterback's starts
try:
    env = W.team_env(pbp, SEASON, CUTOFF, t)
except (KeyError, ValueError) as x_:   # a play-by-play column this needs is gone: the board still builds, without the section
    print("DATA MISSING: team passing numbers could not be built:", repr(x_))
    env = {}
for tm_, e_ in env.items():
    nm_ = lambda i_: pinfo["display_name"].get(i_, i_) if i_ else None
    e_["qb"] = nm_(e_["qb_id"])
    row_ = sleeper["rows"].get(sid.get(e_["qb_id"])) if sleeper and e_["qb_id"] else None   # read here, not through status_of: a quarterback is not a board player
    st_ = W.current_status(tm_, row_) if row_ is not None else dict(text="", ir=False, out=False)
    e_["qb_status"], e_["qb_out"] = st_["text"], bool(st_["ir"] or st_["out"])
    e_["qbs"] = [[w_, nm_(i_)] for w_, i_ in e_["qbs"]]
print("team passing: teams", len(env), "; current quarterback has not started every game", sorted(tm_ for tm_, e_ in env.items() if e_["qb_games"] < e_["games"]),
      "; current quarterback out now", sorted(tm_ for tm_, e_ in env.items() if e_["qb_out"]))
# the schedule ahead: each defense's number at a position, and each team's opponents through the playoff weeks
try:
    sched_ = W.schedule_block(stats, pd.read_parquet(f"{S.DATA}/schedule.parquet"), SEASON, CUTOFF)
except (KeyError, ValueError, OSError) as x_:   # a file or a column this needs is gone: the board still builds, and the page says there is no schedule data
    print("DATA MISSING: the schedule ahead could not be built:", repr(x_))
    sched_ = dict(sched={}, defense={}, missing=[], rules=W.sched_rules())
if sched_["missing"]:
    print("DATA MISSING: no weekly stats for these games, left out of the defense numbers:", sched_["missing"])
print("schedule ahead: teams", len(sched_["sched"]), "; softest playoff weeks",
      {p_: sorted((v_[p_]["rank"], t_, v_[p_]["avg"]) for t_, v_ in sched_["sched"].items() if v_[p_]["rank"] is not None)[:3] for p_ in POSITIONS})
# the other half of an absence: main target earners back or due back, and each teammate's numbers with and without them
def playing_now(pid, team):
    """True when he is on this team and not listed out or doubtful now. Sleeper's row, read here rather than through
    status_of (he may not be a board player); the weekly roster when Sleeper has no row for him."""
    row = sleeper["rows"].get(sid.get(pid)) if sleeper else None
    if row is not None:
        return row[0] == team and row[1] not in W.SLEEPER_OUT and row[1] != "Doubtful"
    return pid in latest.index and latest.loc[pid, "team"] == team and latest.loc[pid, "status"] == "ACT"


inj_weeks_ = set(pd.read_parquet(f"{S.DATA}/injuries.parquet").query("season == @SEASON")["week"].astype(int))
due_ok = CUTOFF in inj_weeks_   # "due back" reads the injury report for each team's latest game
if not due_ok:
    print(f"DATA MISSING: no injury report for week {CUTOFF}, so only players on IR can show as due back")
here_wk = set(zip(pw[pw["offense_snaps"] > 0]["team"], pw[pw["offense_snaps"] > 0]["week"], pw[pw["offense_snaps"] > 0]["player_id"])) | set(zip(tw["team"], tw["week"], tw["player_id"]))   # the games he played for each team
ww = {}   # (team, returning player) -> every teammate's numbers with and without him
for team, s_ in stacks.items():
    lw_ = s_["weeks"][-2] if len(s_["weeks"]) > 1 else None   # hurt_next keys a listing by the game week before it
    s_["returning"] = W.returning(s_, {g_["id"]: playing_now(g_["id"], team) for g_ in s_["grid"]},
                                  {g_["id"] for g_ in s_["grid"] if (team, lw_, g_["id"]) in hurt})
    for m_ in s_["returning"]:
        m_["now"] = status_of(m_["id"], team, m_["name"])["text"]
        ww[team, m_["id"]] = W.with_without(t, pw, TAIR, exits, team, m_)
print("back or due back:", {team: [(m_["name"], m_["state"], m_["since"], m_["missed"]) for m_ in s_["returning"]] for team, s_ in stacks.items() if s_["returning"]})
l3_bad = []
rows = []
for _, x in U.iterrows():
    st = status_of(x["player_id"], x["team"], pinfo["display_name"].get(x["player_id"], x["player_id"]))
    wk = W.with_routes(W.flag_mate_out(x["weekly"], x["team"], x["player_id"], MO), x["player_id"], route_weekly)
    grp, st_, gt_, n_ = W.role_group(wk)
    have = x["player_id"] in l3.index
    l3f, ok = W.l3_fields(wk, l3.loc[x["player_id"], "wopr"] if have else None, int(l3.loc[x["player_id"], "games_full"]) if have else 0,
                          int(x["games_full"]), {k[1] for k in pending if k[2] == x["player_id"]}, L3_N, L3_MIN_FULL,
                          l3b.loc[x["player_id"], "wopr"] if x["player_id"] in l3b.index else None,
                          int(l3b.loc[x["player_id"], "games_full"]) if x["player_id"] in l3b.index else 0)
    if not ok:
        l3_bad.append(x["player_id"])
    l3_here = all((x["team"], w_, x["player_id"]) in here_wk for w_ in l3f["l3_weeks"])   # a player who changed teams: last-3 only once it is all with this one
    bk = sorted((W.back_fields(l3f["wopr_l3"] if l3_here else None, l3f["l3_weeks"] if l3_here else [], m_, ww[x["team"], m_["id"]].get(x["player_id"]))
                 for m_ in stacks.get(x["team"], {}).get("returning", []) if m_["id"] != x["player_id"]),
                key=lambda b_: (not b_["flag"], -(b_["top"] if b_["top"] is not None else -9), b_["id"]))   # listed ones first, biggest gap first
    rows.append(dict(id=x["player_id"], name=pinfo["display_name"].get(x["player_id"], x["player_id"]), team=x["team"], pos=x["pos"],
                     targets=int(x["targets"]), games=int(x["games"]), games_full=int(x["games_full"]), tpg=round(float(x["tpg"]), 2),
                     share=round(float(x["tgt_share"]), 4), air_share=None if pd.isna(x["air_share"]) else round(float(x["air_share"]), 4),
                     wopr=None if pd.isna(x["wopr"]) else round(float(x["wopr"]), 3),
                     fpoe_nt=None if pd.isna(x["fpoe_nt"]) else round(float(x["fpoe_nt"]), 3),
                     fpoe=None if pd.isna(x["fpoe"]) else round(float(x["fpoe"]), 3),
                     fpoe_career_nt=None if pd.isna(x["fpoe_career_nt"]) else round(float(x["fpoe_career_nt"]), 3),
                     career_targets=int(x["career_targets"]) if not pd.isna(x["career_targets"]) else 0,
                     status=st["text"], ir=st["ir"], out=st["out"],
                     back=bk, back_over=bk[0]["top"] if bk and bk[0]["flag"] else None,
                     **l3f, weekly=wk, tps=tps.get(x["player_id"]), tprr=tprr.get(x["player_id"]), last2=W.last2_tpg(wk),
                     yprr=round(yprr[x["player_id"]], 2) if x["player_id"] in yprr else None,
                     routes=round(routes[x["player_id"]]) if x["player_id"] in routes else None,
                     route_pct=round(route_pct[x["player_id"]], 3) if x["player_id"] in route_pct else None,
                     ppg=round(ppg[x["player_id"]], 1) if x["player_id"] in ppg else None,
                     group=grp, snap_trend=st_, tgt_trend=gt_, trend_games=n_))
if l3_bad:
    print("DATA MISSING: last-3 WOPR blank where shares() and the weekly rows picked different games:", l3_bad)
# under the target floor: receivers whose snaps just jumped (role before targets)
under = []
for _, x in sh[sh["pos"].isin(POSITIONS) & (sh["targets"] < MIN_T)].join(tr, on="player_id").iterrows():
    if not isinstance(x["weekly"], list):
        continue
    wk = W.with_routes(W.flag_mate_out(x["weekly"], x["team"], x["player_id"], MO), x["player_id"], route_weekly)
    if W.snaps_up_under_floor(wk, team_last.get(x["team"])):
        st = status_of(x["player_id"], x["team"], pinfo["display_name"].get(x["player_id"], x["player_id"]))
        under.append(dict(id=x["player_id"], name=pinfo["display_name"].get(x["player_id"], x["player_id"]), team=x["team"], pos=x["pos"],
                          targets=int(x["targets"]), games=int(x["games"]), weekly=wk, tps=tps.get(x["player_id"]), tprr=tprr.get(x["player_id"]),
                          status=st["text"], ir=st["ir"], out=st["out"]))
W.role_usual(rows)
for team, s_ in stacks.items():   # who is out now, for the team view; a top earner out with no game missed yet has no before and after
    ret_ = {m_["id"]: m_ for m_ in s_["returning"]}
    for a in s_["absences"]:
        st = status_of(a["id"], team, a["name"])
        a.update(now=st["text"], out_now=st["out"])
        m_ = ret_.get(a["id"])   # back or due back: the same list the finder's view reads
        a.update(back=m_["state"] if m_ else None, back_since=m_["since"] if m_ else None, back_recent=bool(m_ and m_["recent"]))
        for g_ in a["gainers"]:
            g_["now"] = status_of(g_["id"], team, g_["name"])["text"]
    s_["returning_also"] = [dict(name=m_["name"], state=m_["state"], since=m_["since"]) for m_ in s_["returning"] if m_["recent"] and m_["id"] not in {a["id"] for a in s_["absences"]}]
    seen = {a["id"] for a in s_["absences"]}
    for k_ in s_["key"]:
        st = status_of(k_["id"], team, k_["name"])
        if k_["id"] not in seen and st["out"]:
            s_["absences"].append(dict(name=k_["name"], id=k_["id"], weeks=[], kinds=[], own_share=k_["share"], gainers=[], now=st["text"], out_now=True,
                                       back=None, back_since=None, back_recent=False))
print("no Sleeper row, roster status used:", sorted(set(no_sleeper)))
print("teammate back view:", [(r_["name"], r_["back"][0]["name"], r_["wopr"], r_["wopr_l3"], r_["back"][0]["wopr_with"], r_["back"][0]["wopr_without"], r_["back"][0]["n_with"], r_["back"][0]["n_without"], r_["back_over"]) for r_ in rows if r_["back_over"] is not None])
print("WOPR on his team differs from his season WOPR (changed teams):", [(r_["name"], r_["wopr"], r_["back"][0]["wopr_team"]) for r_ in rows if r_["back"] and r_["back"][0]["wopr_team"] is not None and r_["wopr"] is not None and abs(r_["back"][0]["wopr_team"] - r_["wopr"]) > 0.0015])
out = dict(stacks=stacks, season=SEASON, through_week=CUTOFF, min_targets=MIN_T, players=rows,
           ref={p: W.lead_ref(sh, p) for p in POSITIONS}, under=under, env=env, sched=sched_["sched"], defense=sched_["defense"], sched_rules=sched_["rules"], sched_missing=sched_["missing"], sched_test=W.sched_test_page(), back_rules=W.BACK, back_due_ok=due_ok, tps_avg=tps_avg, tprr_avg=tprr_avg, rise_min=W.RISE_MIN, new_role_min=W.NEW_ROLE_MIN, yprr_avg=yprr_avg, route_source=route_source, route_updated=route_updated, route_rules=dict(factor=W.ROUTE_FACTOR, min=W.MIN_ROUTES, avg_min=W.AVG_MIN_ROUTES, min_pct=W.MIN_ROUTE_PCT, stash_pct=W.STASH_ROUTE_PCT), buy_ppg=W.BUY_PPG, usual_start=W.USUAL_START, gap_test=W.GAP_TEST, route_weekly_source=route_weekly_source, route_weekly_at=route_weekly_at, route_weekly_through=route_weekly_through, status_source="sleeper" if sleeper else "roster", status_at=sleeper["at"] if sleeper else None, color_tiers=W.FPOE_TIERS, small_sample=SMALL_SAMPLE, trend=W.TREND, groups=list(W.GROUPS))
json.dump(out, open(f"{C.OUT}/wr.json", "w", encoding="utf-8"))
print({p: sum(r["pos"] == p for r in rows) for p in POSITIONS}, "; lead-player ref", out["ref"], "; missing fpoe", sum(r["fpoe_nt"] is None for r in rows))
print("groups:", {g: sum(r["group"] == g for r in rows) for g in W.GROUPS}, "; under the floor, snaps up:", [u["name"] for u in under], "; tgt/snap avg", tps_avg, "; yards/route avg", yprr_avg)
print("career blanks (<50 targets):", sum(r["fpoe_career_nt"] is None for r in rows), "statuses:", {r["status"] for r in rows})
