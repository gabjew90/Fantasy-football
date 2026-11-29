"""Backup-RB stash analysis: event table, per-game usage, candidate metrics, axis tests.

Conventions
- Scoring: half-PPR. 0.1/rush or rec yard, 6/TD, 0.5/reception, -2/fumble lost.
- Regular season only (season_type == 'REG').
- Opportunity = a carry or a target (sacks, kneels, spikes, 2-pt tries excluded;
  plays nullified by penalty have play_type 'no_play' and are excluded).
- All metrics for a snapshot use only weeks <= cutoff. Outcomes use weeks > cutoff.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import os
DATA = os.environ.get("NFL_DATA", "data")
UDFA_PICK = 262  # one past the last compensatory pick; undrafted backs rank last

# Central inheritance scenario (stated, not fitted)
CARRY_TRANSFER = 0.70
TARGET_TRANSFER = 0.50


# --------------------------------------------------------------------------- load
def load(seasons):
    pbp = pd.read_parquet(f"{DATA}/pbp.parquet")
    pbp = pbp[pbp["season"].isin(seasons)]
    rosters = pd.read_parquet(f"{DATA}/rosters_weekly.parquet")
    rosters = rosters[rosters["season"].isin(seasons)]
    players = pd.read_parquet(f"{DATA}/players.parquet")
    snaps = pd.read_parquet(f"{DATA}/snaps.parquet")
    snaps = snaps[snaps["season"].isin(seasons) & (snaps["game_type"] == "REG")]
    return pbp, rosters, players, snaps


# --------------------------------------------------------------------------- events
def bucket(kind: str, yl):
    """Mutually exclusive opportunity bucket by type and field zone (yardline_100)."""
    if kind == "carry":
        return np.select([yl <= 5, yl <= 10], ["carry_1_5", "carry_6_10"], "carry_out10")
    return np.where(yl <= 10, "target_in10", "target_out10")


def build_events(pbp: pd.DataFrame) -> pd.DataFrame:
    """One row per carry or target, with the ball-carrier/target credited.

    Returns columns: season, week, game_id, team, player_id, kind, bucket, pts,
    success, explosive, neutral, high_lev.
    """
    p = pbp[(pbp["season_type"] == "REG") & pbp["play_type"].isin(["run", "pass"])]
    p = p[(p["two_point_attempt"].fillna(0) == 0)
          & (p["qb_kneel"].fillna(0) == 0)
          & (p["qb_spike"].fillna(0) == 0)
          & (p["aborted_play"].fillna(0) == 0)]

    neutral = p["wp"].between(0.10, 0.90)
    close_late = (p["qtr"] == 4) & (p["score_differential"].abs() <= 8)   # regulation 4th quarter only
    two_min = p["half_seconds_remaining"] <= 120
    high_lev = (p["down"] >= 3) | (p["yardline_100"] <= 10) | two_min | close_late

    def fum(pid_col):
        return ((p["fumble_lost"].fillna(0) == 1)
                & (p["fumbled_1_player_id"] == p[pid_col])).astype(float)

    def td(pid_col):
        return ((p["touchdown"].fillna(0) == 1)
                & (p["td_player_id"] == p[pid_col])).astype(float)

    # carries
    c = p[(p["rush_attempt"] == 1) & p["rusher_player_id"].notna()]
    cm = c.index
    carries = pd.DataFrame({
        "season": c["season"], "week": c["week"], "game_id": c["game_id"],
        "team": c["posteam"], "player_id": c["rusher_player_id"], "kind": "carry",
        "yl": c["yardline_100"],
        "pts": 0.1 * c["rushing_yards"].fillna(0) + 6 * td("rusher_player_id")[cm]
               - 2 * fum("rusher_player_id")[cm],
        "success": c["success"], "explosive": (c["rushing_yards"].fillna(0) >= 10).astype(float),
        "neutral": neutral[cm], "high_lev": high_lev[cm],
    })

    # targets (sacks have no receiver; exclude defensively)
    t = p[(p["pass_attempt"] == 1) & p["receiver_player_id"].notna() & (p["sack"].fillna(0) == 0)]
    tm = t.index
    comp = t["complete_pass"].fillna(0)
    targets = pd.DataFrame({
        "season": t["season"], "week": t["week"], "game_id": t["game_id"],
        "team": t["posteam"], "player_id": t["receiver_player_id"], "kind": "target",
        "yl": t["yardline_100"],
        "pts": 0.1 * t["receiving_yards"].fillna(0) + 0.5 * comp
               + 6 * td("receiver_player_id")[tm] - 2 * fum("receiver_player_id")[tm],
        "success": t["success"], "explosive": np.nan,
        "neutral": neutral[tm], "high_lev": high_lev[tm],
    })
    ev = pd.concat([carries, targets], ignore_index=True)
    ev["bucket"] = np.where(ev["kind"] == "carry", bucket("carry", ev["yl"]), bucket("target", ev["yl"]))
    return ev


def attach_position(ev: pd.DataFrame, rosters: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """Weekly roster position by (season, week, team, gsis_id); static position fallback."""
    r = (rosters[["season", "week", "team", "gsis_id", "position"]]
         .dropna(subset=["gsis_id"]).drop_duplicates())
    dup = r.duplicated(["season", "week", "team", "gsis_id"], keep=False)
    if dup.any():
        # conflicting weekly positions: keep RB if any row says RB/FB, else first
        r = (r.assign(is_rb=r["position"].isin(["RB", "FB"]))
               .sort_values("is_rb", ascending=False)
               .drop_duplicates(["season", "week", "team", "gsis_id"]).drop(columns="is_rb"))
    out = ev.merge(r.rename(columns={"gsis_id": "player_id", "position": "wk_pos"}),
                   on=["season", "week", "team", "player_id"], how="left", validate="many_to_one")
    static = players.set_index("gsis_id")["position"]
    out["pos"] = out["wk_pos"].fillna(out["player_id"].map(static))
    # weekly rosters label some fullbacks "RB"; a static FB position overrides
    out.loc[out["player_id"].map(static) == "FB", "pos"] = "FB"
    return out.drop(columns="wk_pos")


def bucket_means(ev_rb: pd.DataFrame) -> pd.Series:
    """League-mean half-PPR points per RB opportunity, by bucket, for one season's window."""
    return ev_rb.groupby("bucket")["pts"].mean()


# --------------------------------------------------------------------------- participation
def participation(snaps: pd.DataFrame, players: pd.DataFrame, rosters: pd.DataFrame | None = None) -> pd.DataFrame:
    """(season, week, team, player_id) -> offense_snaps, offense_pct, via PFR id crosswalk.
    rosters (weekly rosters): a snap row whose PFR id the crosswalk lacks falls back to the player on his
    team's roster that season with the same position and exact full name, only when exactly one player
    matches and his gsis id isn't already another PFR id's. The names matched this way are in
    result.attrs["fallback"] so the build can print them."""
    xw = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id").set_index("pfr_id")["gsis_id"]
    s = snaps.reset_index(drop=True).assign(player_id=lambda d: d["pfr_player_id"].map(xw))   # unique labels: the fallback writes back by label
    fallback = []
    miss = s["player_id"].isna()
    if rosters is not None and miss.any():
        keys = ["season", "team", "position", "full_name"]
        r = rosters.dropna(subset=["gsis_id", "full_name"])[keys + ["gsis_id"]].drop_duplicates()
        r = r[~r["gsis_id"].isin(set(xw.values))]
        one = r.groupby(keys)["gsis_id"].nunique()
        r = r.set_index(keys).loc[one[one == 1].index].reset_index().drop_duplicates(keys)
        m = (s[miss].reset_index().rename(columns={"player": "full_name"})
             .merge(r, on=keys, how="inner").set_index("index"))
        s.loc[m.index, "player_id"] = m["gsis_id"]
        fallback = sorted(set(m["full_name"]))
    s = s.dropna(subset=["player_id"])
    out = (s.groupby(["season", "week", "team", "player_id"], as_index=False)
             .agg(offense_snaps=("offense_snaps", "sum"), offense_pct=("offense_pct", "max")))
    out.attrs["fallback"] = fallback
    return out


EARLY_EXIT_SHARE = 0.5   # the prop calculator's fewer_snaps_share: under half his usual snap share
HURT_STATUS = {"Out", "Doubtful", "Questionable"}


def hurt_next(schedule: pd.DataFrame, injuries: pd.DataFrame, rosters: pd.DataFrame) -> set:
    """(team, week, player_id) where, for his team's NEXT regular-season game after `week`, he was
    listed Out, Doubtful or Questionable on the injury report or was on reserve/IR (roster status
    RES). One season per call (keys carry no season). The next game may be after the board's
    cutoff week: the report for it is already out by then."""
    s = schedule[schedule["game_type"] == "REG"]
    plays = pd.concat([s[["week", "home_team"]].rename(columns={"home_team": "team"}),
                       s[["week", "away_team"]].rename(columns={"away_team": "team"})])
    prev = {}   # (team, next game week) -> the game week before it
    for team, wk in plays.groupby("team")["week"]:
        ws = sorted({int(w) for w in wk})
        prev.update({(team, b): a for a, b in zip(ws, ws[1:])})
    i = injuries[injuries["report_status"].isin(HURT_STATUS)]
    if "season_type" in i:
        i = i[i["season_type"] == "REG"]
    r = rosters[rosters["status"] == "RES"]
    listed = set(zip(i["team"], i["week"].astype(int), i["gsis_id"])) | set(zip(r["team"], r["week"].astype(int), r["gsis_id"]))
    return {(t, prev[(t, w)], pid) for t, w, pid in listed if (t, w) in prev}


def early_exits(part: pd.DataFrame, hurt: set | None = None, k: float = EARLY_EXIT_SHARE) -> set:
    """(team, week, player_id) of games he left early: his offense_pct was under k x his average
    offense_pct in his other games of the same season in `part` (games with an offensive snap only;
    the caller cuts the weeks) -- the prop calculator's fewer-snaps rule -- AND, when `hurt` is
    given (hurt_next), he was listed hurt for his team's next game. Snap share alone also marks
    backups' quiet weeks and a rookie's first games before his role grew; the injury listing keeps
    those in. A game with no snap share, or a player with no other game to compare with, is never
    marked."""
    p = part[part["offense_snaps"] > 0]
    g = p.groupby(["season", "player_id"])["offense_pct"]
    n, tot = g.transform("count"), g.transform("sum")
    other = (tot - p["offense_pct"]) / (n - 1).where(n > 1)
    hit = p[p["offense_pct"] < k * other]
    keys = set(zip(hit["team"], hit["week"], hit["player_id"]))
    return keys if hurt is None else keys & hurt


def drop_early_exits(df: pd.DataFrame, exits: set) -> pd.DataFrame:
    """Rows of df (team, week, player_id) that are not early-exit games."""
    if not exits or df.empty:
        return df
    return df[[k not in exits for k in zip(df["team"], df["week"], df["player_id"])]]


def team_games(ev: pd.DataFrame) -> pd.DataFrame:
    """Every (season, week, team, game_id) a team played, from play-by-play."""
    return ev[["season", "week", "team", "game_id"]].drop_duplicates()


# --------------------------------------------------------------------------- snapshot
FULL_SNAP_PCT = 0.25    # a "full game" = at least 25% of the team's offensive snaps
FULL_OPPS_FALLBACK = 8  # if the team-game has no snap data at all
COMMITTEE = 0.85        # non-lead earning >= 85% of the lead's recent xp/G = committee, not a backup
RECENT_GAMES = 3


def snapshot(ev_rb, part, tg, season, weeks, means, rosters=None):
    """Per-team lead and per-non-lead candidate metrics using only the given weeks.

    Roles (per team):
      ir              on reserve (RES) in the team's roster for the window's last week
      lead            among non-IR RBs with a full game in the team's last 3 games (and >= 2
                      full games in the window when anyone has them), the highest expected pts
                      per full game over the whole window
      left_team       not on the team's roster in the window's last roster week
      injured_starter on IR or without a full game in the last 3, and xp per full game
                      (whole window) >= the lead's: a sidelined starter, not a backup
      committee       non-IR non-lead who, in recent games where the lead played a full game,
                      earned >= 85% of the lead's expected points
      backup          everyone else
    Metrics:
      own_xp_pg   backup's xp/G in games where the lead played a FULL game and he played
      lead_xp_pg  lead's xp per full game, whole window
      lead_out_now  lead did not play a full game in the team's last game of the window
    """
    weeks = sorted(set(weeks))
    e = ev_rb[(ev_rb["season"] == season) & ev_rb["week"].isin(weeks)].copy()
    e["xp"] = e["bucket"].map(means)
    g = tg[(tg["season"] == season) & tg["week"].isin(weeks)]
    pa = part[(part["season"] == season) & part["week"].isin(weeks)]
    e["xp_carry"] = np.where(e["kind"] == "carry", e["xp"], 0.0)
    e["xp_target"] = np.where(e["kind"] == "target", e["xp"], 0.0)
    e["is_carry"] = (e["kind"] == "carry").astype(int)
    e["is_target"] = (e["kind"] == "target").astype(int)
    pg = (e.groupby(["team", "game_id", "week", "player_id"])
            .agg(opps=("kind", "size"), carries=("is_carry", "sum"), targets=("is_target", "sum"),
                 xp=("xp", "sum"), xp_carry=("xp_carry", "sum"), xp_target=("xp_target", "sum"),
                 pts=("pts", "sum"))
            .reset_index())

    on_ir, on_roster = set(), None
    if rosters is not None:
        r = rosters[(rosters["season"] == season) & rosters["week"].isin(weeks)]
        last_wk = r.groupby("team")["week"].transform("max")
        r = r[r["week"] == last_wk]
        on_roster = set(zip(r["team"], r["gsis_id"]))
        on_ir = set(zip(r.loc[r["status"] == "RES", "team"], r.loc[r["status"] == "RES", "gsis_id"]))

    rows, leads = [], []
    for team, gt in pg.groupby("team"):
        tgames = g[g["team"] == team].sort_values("week")
        gids = tgames["game_id"].tolist()
        wk_of = dict(zip(tgames["game_id"], tgames["week"]))
        pat = pa[pa["team"] == team]
        snap_weeks = set(pat["week"])
        players_t = sorted(set(gt["player_id"]))

        # per player-game: opps, xp, played, full
        stat = {}
        for pid in players_t:
            for gid in gids:
                row = gt[(gt["player_id"] == pid) & (gt["game_id"] == gid)]
                opps = int(row["opps"].sum()); xp = float(row["xp"].sum())
                sp = pat[(pat["player_id"] == pid) & (pat["week"] == wk_of[gid])]
                snapped = bool((sp["offense_snaps"] > 0).any())
                if wk_of[gid] in snap_weeks:
                    full = bool((sp["offense_pct"] >= FULL_SNAP_PCT).any())
                else:
                    full = opps >= FULL_OPPS_FALLBACK
                stat[(pid, gid)] = dict(opps=opps, xp=xp, played=(opps > 0 or snapped), full=full)

        def full_games(pid, among):
            return [gid for gid in among if stat[(pid, gid)]["full"]]

        def xp_per_full(pid, among):
            fg = full_games(pid, among)
            return (sum(stat[(pid, gid)]["xp"] for gid in fg) / len(fg)) if fg else np.nan

        recent = gids[-RECENT_GAMES:]
        # candidates: not on IR, played a full game in the last 3; prefer >= 2 full games overall
        cands = [p for p in players_t if (team, p) not in on_ir and full_games(p, recent)]
        if not cands:
            continue
        multi = [p for p in cands if len(full_games(p, gids)) >= 2]
        pool = multi or cands
        recent_rate = {p: xp_per_full(p, recent) for p in cands}
        lead = max(pool, key=lambda p: (xp_per_full(p, gids), sum(stat[(p, x)]["xp"] for x in gids)))
        lead_full = set(full_games(lead, gids))
        lead_xp_pg = xp_per_full(lead, gids)
        lg = gt[(gt["player_id"] == lead) & gt["game_id"].isin(lead_full)]
        n_lf = len(lead_full)
        lead_carry_xp_pg = lg["xp_carry"].sum() / n_lf
        lead_target_xp_pg = lg["xp_target"].sum() / n_lf
        lead_touch_pg = lg["opps"].sum() / n_lf
        team_rb_xp_pg = gt["xp"].sum() / len(gids)
        # lead absent = did not play a full game, and the team-game has snap data
        lead_absent = [gid for gid in gids if gid not in lead_full and wk_of[gid] in snap_weeks]
        lead_out_now = gids[-1] in lead_absent
        leads.append(dict(season=season, team=team, lead_id=lead, lead_games=n_lf, lead_xp_pg=lead_xp_pg,
                          lead_recent_xp_pg=recent_rate[lead], lead_touch_pg=lead_touch_pg,
                          lead_carry_xp_pg=lead_carry_xp_pg, lead_target_xp_pg=lead_target_xp_pg,
                          lead_absent_games=lead_absent, lead_out_now=lead_out_now, team_games=len(gids),
                          lead_full_games=sorted(lead_full), team_game_ids=gids))

        def committee_ratio(pid):
            """Player's xp vs the lead's, in recent games where the lead played a full game and
            the player played (fill-in starts excluded)."""
            gs = [gid for gid in recent if gid in lead_full and stat[(pid, gid)]["played"]]
            lx = sum(stat[(lead, gid)]["xp"] for gid in gs)
            return sum(stat[(pid, gid)]["xp"] for gid in gs) / lx if gs and lx > 0 else 0.0

        le = e[(e["team"] == team) & (e["player_id"] == lead)]
        non_lead_opps = gt[gt["player_id"] != lead]["opps"].sum()
        for pid, bp in gt[gt["player_id"] != lead].groupby("player_id"):
            played = [gid for gid in gids if stat[(pid, gid)]["played"]]
            co = [gid for gid in played if gid in lead_full]
            own_xp_pg = (sum(stat[(pid, gid)]["xp"] for gid in co) / len(co)) if co else np.nan
            ir = (team, pid) in on_ir
            sidelined = ir or not full_games(pid, recent)   # IR, or no full game in the last 3
            if on_roster is not None and (team, pid) not in on_roster:
                role = "left_team"
            elif sidelined and xp_per_full(pid, gids) >= lead_xp_pg:
                role = "injured_starter"                    # e.g. a starter listed out, not on IR
            elif ir:
                role = "ir"
            elif committee_ratio(pid) >= COMMITTEE:
                role = "committee"
            else:
                role = "backup"
            be = e[(e["team"] == team) & (e["player_id"] == pid)]
            bcar = be[be["kind"] == "carry"]
            both = set(bcar["game_id"]) & set(le.loc[le["kind"] == "carry", "game_id"]) & lead_full
            bc = bcar[bcar["neutral"] & bcar["game_id"].isin(both)]
            lc = le[(le["kind"] == "carry") & le["neutral"] & le["game_id"].isin(both)]
            sr_diff = bc["success"].mean() - lc["success"].mean() if len(bc) >= 10 and len(lc) >= 10 else np.nan
            neut = bcar[bcar["neutral"]]
            snaps_b = pat[pat["player_id"] == pid]["offense_snaps"].sum()
            rows.append(dict(
                season=season, team=team, player_id=pid, lead_id=lead, role=role,
                games=len(played), co_games=len(co), played_last=stat[(pid, gids[-1])]["played"],
                carries=int(bp["carries"].sum()), targets=int(bp["targets"].sum()),
                opps=int(bp["opps"].sum()), own_xp_pg=own_xp_pg, own_xp_per_full=xp_per_full(pid, gids),
                recent_xp_per_full=recent_rate.get(pid, np.nan), committee_ratio=committee_ratio(pid),
                lead_xp_pg=lead_xp_pg, lead_recent_xp_pg=recent_rate[lead],
                inherited_xp_pg=own_xp_pg + CARRY_TRANSFER * lead_carry_xp_pg + TARGET_TRANSFER * lead_target_xp_pg,
                lead_touch_pg=lead_touch_pg, team_rb_xp_pg=team_rb_xp_pg,
                sr_diff=sr_diff, n_sr_carries=len(bc),
                success_rate=neut["success"].mean() if len(neut) >= 10 else np.nan,
                explosive_rate=bcar["explosive"].mean() if len(bcar) >= 10 else np.nan,
                targets_per_snap=bp["targets"].sum() / snaps_b if snaps_b >= 30 else np.nan,
                share_of_non_lead=bp["opps"].sum() / non_lead_opps if non_lead_opps else np.nan,
                lead_out_games=len(lead_absent), lead_out_now=lead_out_now,
                lead_out_pts_pg=(bp[bp["game_id"].isin(lead_absent)]["pts"].sum() / len(lead_absent)
                                 if lead_absent else np.nan),
            ))
    return pd.DataFrame(rows), pd.DataFrame(leads)


def attach_draft(df: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    d = players.drop_duplicates("gsis_id").set_index("gsis_id")
    df = df.copy()
    df["name"] = df["player_id"].map(d["display_name"])
    df["draft_pick"] = df["player_id"].map(d["draft_pick"]).fillna(UDFA_PICK)
    df["draft_round"] = df["player_id"].map(d["draft_round"])
    df["birth_date"] = df["player_id"].map(d["birth_date"])
    return df


# --------------------------------------------------------------------------- outcomes
def later_outcomes(ev_rb, tg, season, cutoff, last_week=18, big_opps=15, min_ppo_opps=30):
    """Rest-of-regular-season outcomes per (team, player), same team only.

    ros_pts_ptg : half-PPR points per TEAM game after the cutoff (zeros kept) -> stash value
    big_games   : games with >= big_opps opportunities -> did he get a starter's chance
    pts_per_opp : points per opportunity after the cutoff, if >= min_ppo_opps opportunities
    """
    e = ev_rb[(ev_rb["season"] == season) & (ev_rb["week"] > cutoff) & (ev_rb["week"] <= last_week)]
    g = tg[(tg["season"] == season) & (tg["week"] > cutoff) & (tg["week"] <= last_week)]
    n_tg = g.groupby("team")["game_id"].nunique()
    pg = e.groupby(["team", "player_id", "game_id"]).agg(opps=("kind", "size"), pts=("pts", "sum")).reset_index()
    out = pg.groupby(["team", "player_id"]).agg(
        later_pts=("pts", "sum"), later_opps=("opps", "sum"),
        big_games=("opps", lambda o: int((o >= big_opps).sum()))).reset_index()
    out["ros_pts_ptg"] = out["later_pts"] / out["team"].map(n_tg)
    out["pts_per_opp"] = np.where(out["later_opps"] >= min_ppo_opps, out["later_pts"] / out["later_opps"], np.nan)
    return out


# --------------------------------------------------------------------------- stats
def spearman(a, b):
    m = pd.concat([pd.Series(a).reset_index(drop=True), pd.Series(b).reset_index(drop=True)], axis=1).dropna()
    if len(m) < 8:
        return np.nan, len(m)
    return m.iloc[:, 0].rank().corr(m.iloc[:, 1].rank()), len(m)


def cluster_bootstrap_ci(a, b, groups, n=2000, seed=0):
    """90% interval for Spearman rho, resampling whole clusters (e.g. player)."""
    m = pd.DataFrame({"a": pd.Series(a).values, "b": pd.Series(b).values,
                      "g": pd.Series(groups).values}).dropna()
    if len(m) < 8:
        return (np.nan, np.nan)
    ids = m["g"].unique()
    by = {k: v for k, v in m.groupby("g")}
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        s = pd.concat([by[k] for k in rng.choice(ids, len(ids))])
        out.append(s["a"].rank().corr(s["b"].rank()))
    return tuple(np.nanpercentile(out, [5, 95]))
