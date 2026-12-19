"""Add the opponent's game-by-game allowed numbers, its league rank, and its defensive injuries to legs.json.
Plain nflverse history (play-by-play, weekly rosters, injury report); nothing here feeds the calculator.
Usage: python matchup.py <legs.json> <nflverse data dir>"""
import json, sys
import pandas as pd

legs_path, D = sys.argv[1], sys.argv[2]
d = json.load(open(legs_path))
pbp = pd.read_parquet(f"{D}/pbp.parquet")
ros = pd.read_parquet(f"{D}/rosters_weekly.parquet")
inj = pd.read_parquet(f"{D}/injuries.parquet")
p = pbp[(pbp["season_type"] == "REG") & pbp["play_type"].isin(["pass", "run"]) & (pbp["two_point_attempt"].fillna(0) == 0)]
pos = ros.sort_values("week").drop_duplicates(["gsis_id", "season"], keep="last").set_index("gsis_id")["position"]
DEF = {"CB", "S", "SS", "FS", "DB", "LB", "ILB", "OLB", "MLB", "DE", "DT", "NT", "DL", "EDGE"}
# per market: which plays, whose position, the workload and the stat allowed
SPEC = {
    "rush_yds": ("rusher_player_id", "rush_attempt", "rushing_yards", "carries", "rushing yards"),
    "receptions": ("receiver_player_id", "pass_attempt", "complete_pass", "targets", "catches"),
    "rec_yds": ("receiver_player_id", "pass_attempt", "receiving_yards", "targets", "receiving yards"),
    "pass_yds": ("passer_player_id", "pass_attempt", "passing_yards", "attempts", "passing yards"),
}
for L in d["legs"]:
    if not L.get("ready"):
        continue
    who = (L.get("opp_row") or {}).get("who", "").replace(" to ", "").strip().rstrip("s") or "QB"
    idc, flag, stat, wname, sname = SPEC[L["market"]]
    q = p[(p[flag] == 1) & p[idc].notna() & (p["season"] == L["season"]) & (p["week"] < L["week"])].copy()
    q = q[(q["sack"].fillna(0) == 0)] if L["market"] != "rush_yds" else q
    q = q[q[idc].map(pos) == who]
    q[stat] = q[stat].fillna(0)
    g = q.groupby(["defteam", "week", "posteam"]).agg(work=(stat, "size"), stat=(stat, "sum")).reset_index()
    per = g.groupby("defteam")["stat"].mean().sort_values(ascending=False)          # most allowed = rank 1
    opp = L["opp"]
    og = g[g["defteam"] == opp].sort_values("week")
    i = inj[(inj["team"] == opp) & (inj["week"] == L["week"]) & inj["report_status"].isin(["Out", "Doubtful", "Questionable"])
            & inj["position"].isin(DEF)]
    L["matchup"] = dict(
        pos=who, work_name=wname, stat_name=sname,
        games=[dict(week=int(r.week), vs=r.posteam, work=int(r.work), stat=float(r.stat)) for r in og.itertuples()],
        avg=float(per.get(opp, float("nan"))), rank=int(list(per.index).index(opp)) + 1 if opp in per.index else None, of=len(per),
        league_avg=float(per.mean()),
        injuries=[dict(name=r.full_name, pos=r.position, status=r.report_status, injury=r.report_primary_injury) for r in i.itertuples()])
json.dump(d, open(legs_path, "w"))
print("matchup added:", sum("matchup" in L for L in d["legs"]))
