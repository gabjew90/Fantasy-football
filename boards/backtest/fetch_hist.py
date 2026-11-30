"""One-off: nflverse 2016-2025 for gap_bt.py, only the columns it reads. Run from boards-rb/backtest."""
import os
import nflreadpy as nfl
import pandas as pd

SEASONS = list(range(2016, 2026))
D = "data"
os.makedirs(D, exist_ok=True)
PBP = ["season", "week", "season_type", "game_id", "play_type", "pass_attempt", "two_point_attempt", "sack", "receiver_player_id",
       "air_yards", "posteam", "qb_dropback", "receiving_yards"]
ROSTER = ["season", "week", "team", "gsis_id", "position", "status"]
SNAPS = ["season", "week", "game_type", "team", "pfr_player_id", "offense_snaps", "offense_pct"]
INJ = ["season", "season_type", "team", "week", "gsis_id", "report_status"]
STATS = ["season", "week", "season_type", "player_id", "fantasy_points", "fantasy_points_ppr"]
SCHED = ["season", "week", "game_type", "game_id", "home_team", "away_team"]


def per_season(load, cols, name, optional=False):
    """A failed pull stops the run, except an optional file, where the season is named as missing."""
    out = []
    for s in SEASONS:
        try:
            d = load([s]).select(cols).to_pandas()
        except Exception as e:
            if not optional:
                raise
            print("DATA MISSING:", name, s, e)
            continue
        out.append(d)
        print(name, s, d.shape)
    pd.concat(out).to_parquet(f"{D}/{name}.parquet")


per_season(nfl.load_pbp, PBP, "pbp")
per_season(nfl.load_rosters_weekly, ROSTER, "rosters_weekly")
per_season(nfl.load_snap_counts, SNAPS, "snaps")
per_season(nfl.load_injuries, INJ, "injuries", optional=True)
per_season(lambda s: nfl.load_player_stats(s, summary_level="week"), STATS, "player_stats")
sch = nfl.load_schedules().to_pandas()
sch[sch["season"].isin(SEASONS)][SCHED].to_parquet(f"{D}/schedule.parquet")
