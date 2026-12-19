"""'Last time the job opened' for the prop board. For each main teammate who is listed Out, Doubtful or
Questionable for the priced week, or is on IR: his games for his current team (this season and last,
before the priced week) where that teammate took no offensive snap or left early, beside his average
in games the teammate played in full. Plain history from the calculator's loaded data; nothing here
feeds the calculator or changes a card number.

Main teammates come from the calculator's own picker (player.main_teammates), by bet: a rushing bet
reads the running backs' lead carrier; a catches or receiving-yards bet reads the top 3 pass catchers
(WR/TE), plus the lead carrier for a running back; every bet but passing yards adds the starting QB.

Left early = the stash boards' rule: under half his usual snap share in his other games for the team
that season, AND listed Out, Doubtful or Questionable, or on IR, for the team's next game."""
import pandas as pd

from props.calc import player

HURT = {"Out", "Doubtful", "Questionable"}
EARLY_SHARE = 0.5          # the calculator's fewer_snaps_share
WORK = {"rush_yds": "carries", "receptions": "targets", "rec_yds": "targets", "pass_yds": "completions"}
STAT = {"rush_yds": "rush_yds", "receptions": "receptions", "rec_yds": "rec_yds", "pass_yds": "pass_yds"}


def teammates(b, gsis, team, pos, season, week, market):
    """The main teammates whose absence could open this bet's work (see the module note)."""
    if market == "pass_yds":
        return []
    if market == "rush_yds":
        mates = player.main_teammates(b, gsis, team, "RB", season, week) if pos == "RB" else []
    else:
        mates = player.main_teammates(b, gsis, team, "WR", season, week)
        if pos == "RB":
            mates += [m for m in player.main_teammates(b, gsis, team, "RB", season, week) if m not in mates]
    qb = player.current_starter(b.schedule, team, season, week)
    if qb and qb != gsis and qb not in mates:
        mates.append(qb)
    return mates


def report_note(b, team, season, week):
    """The calculator's sentence when the priced week's report cannot say who is out (DECISIONS #248), else ''."""
    rep = b.injury_report(season)
    if rep is None:
        return "Injury report not read: teammates out today are not known."
    r = rep[(rep["season"] == season) & (rep["week"] == week) & (rep["team"] == team)]
    return "" if len(r) else "Injury report not yet published: teammates out today are not known."


def _status_today(b, team, season, week):
    """gsis_id -> 'Out' / 'Doubtful' / 'Questionable' / 'on IR' for the priced week (IR wins)."""
    rep = b.injury_report(season)
    st = {}
    if rep is not None:
        r = rep[(rep["season"] == season) & (rep["week"] == week) & (rep["team"] == team)]
        st = {g: s for g, s in zip(r["gsis_id"], r["report_status"]) if s in HURT}
    ros = b.rosters
    latest = ros[(ros["season"] == season) & (ros["week"] <= week)].sort_values("week").drop_duplicates("gsis_id", keep="last")
    ir = latest[(latest["team"] == team) & latest["status"].astype(str).str.startswith("RES")]
    st.update({g: "on IR" for g in ir["gsis_id"]})
    return st


def _listed(b, team, m, seasons):
    """(season, week) where m was listed hurt on the report for team, or on IR with team."""
    out = set()
    for s in seasons:
        rep = b.injury_report(s)
        if rep is not None:
            r = rep[(rep["season"] == s) & (rep["team"] == team) & (rep["gsis_id"] == m) & rep["report_status"].isin(HURT)]
            out |= set(zip(r["season"].astype(int), r["week"].astype(int)))
    ros = b.rosters
    r = ros[(ros["gsis_id"] == m) & (ros["team"] == team) & ros["status"].astype(str).str.startswith("RES")]
    return out | set(zip(r["season"].astype(int), r["week"].astype(int)))


def _next_week(b, team, season):
    """week -> the team's next regular-season game week that season."""
    s = b.schedule[(b.schedule["season"] == season) & ((b.schedule["home_team"] == team) | (b.schedule["away_team"] == team))]
    ws = sorted({int(w) for w in s["week"]})
    return dict(zip(ws, ws[1:]))


def job_open(b, gsis, team, pos, season, week, market, n_recent=4):
    """A list, one entry per teammate listed today whose absence is a change: he played a full game in
    one of the player's last `n_recent` games (the calculator's usual_games; a teammate out for weeks
    is already in the recent numbers). Each entry: name, status, games (his games without him: season,
    week, work, stat, how = 'out' or 'left early', mate_pct), with_avg / with_n (his average workload
    in games the teammate played in full). Empty when no such teammate is listed."""
    st = _status_today(b, team, season, week)
    mates = [m for m in teammates(b, gsis, team, pos, season, week, market) if m in st]
    if not mates:
        return []
    seasons = [season - 1, season]
    G = b.games
    mine = b.cut(G[(G["gsis_id"] == gsis) & G["season"].isin(seasons) & (G["team"] == team)], season, week, "his games")
    mine = mine.sort_values(["season", "week"])
    pct = dict(zip(zip(b.snap_share["game_id"], b.snap_share["gsis_id"]), b.snap_share["offense_pct"]))
    names = dict(zip(b.rosters["gsis_id"], b.rosters["full_name"]))
    w, s = WORK[market], STAT[market]
    recent = set(zip(mine["season"].astype(int).tail(n_recent), mine["week"].astype(int).tail(n_recent)))
    out = []
    for m in mates:
        ros = b.rosters
        rostered = set(zip(*ros[(ros["gsis_id"] == m) & (ros["team"] == team)][["season", "week"]].astype(int).T.values)) \
            if len(ros) else set()
        his = b.cut(G[(G["gsis_id"] == m) & (G["team"] == team) & G["season"].isin(seasons)], season, week, "teammate games")
        mp = {(yr, wk): pct.get((gid, m)) for gid, yr, wk in zip(his["game_id"], his["season"], his["week"])}
        listed, nxt = _listed(b, team, m, seasons), {yr: _next_week(b, team, yr) for yr in seasons}
        games, full = [], []
        for _, g in mine.iterrows():
            yr, wk = int(g["season"]), int(g["week"])
            if (yr, wk) not in rostered:
                continue                          # not on the team that week: not "without him"
            p = mp.get((yr, wk))
            if (yr, wk) not in mp:
                how = "out"
            else:
                other = [v for (y2, w2), v in mp.items() if y2 == yr and w2 != wk and v is not None and pd.notna(v)]
                avg = sum(other) / len(other) if other else None
                early = (p is not None and pd.notna(p) and avg is not None and p < EARLY_SHARE * avg
                         and (yr, nxt[yr].get(wk)) in listed)
                how = "left early" if early else None
            row = dict(season=yr, week=wk, work=int(g[w]), stat=float(g[s]), how=how,
                       mate_pct=None if p is None or pd.isna(p) else round(float(p) * 100))
            (games if how else full).append(row)
        if not any((r["season"], r["week"]) in recent for r in full):
            continue                              # not a change: he was already missing from the recent games
        out.append(dict(id=m, name=names.get(m, m), status=st[m], games=games,
                        with_games=[dict(season=r["season"], week=r["week"], work=r["work"]) for r in full],
                        with_n=len(full), with_avg=round(sum(r["work"] for r in full) / len(full), 1) if full else None))
    return out
