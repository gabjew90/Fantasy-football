"""Download fresh nflverse data for the boards into $NFL_DATA (default ./data).
Usage: python fetch.py [season]   (season defaults to the latest season in the schedule)"""
import os, sys
import nflreadpy as nfl
import wr

D = os.environ.get("NFL_DATA", "data"); os.makedirs(D, exist_ok=True)
sched = nfl.load_schedules().to_pandas()
season = int(sys.argv[1]) if len(sys.argv) > 1 else int(sched["season"].max())
save = lambda df, name: (df.to_pandas().to_parquet(f"{D}/{name}.parquet"), print(name, df.shape))
sched[sched["season"] == season].to_parquet(f"{D}/schedule.parquet"); print("schedule", season)
save(nfl.load_pbp([season]), "pbp")
save(nfl.load_rosters_weekly([season]), "rosters_weekly")
save(nfl.load_players(), "players")
save(nfl.load_snap_counts([season]), "snaps")
save(nfl.load_injuries([season]), "injuries")
save(nfl.load_player_stats([season], summary_level="week"), "player_stats")
try:   # one pull per NFL week, as SumerSports permitted
    print("sumer", "downloaded" if wr.sumer_pull(season) else "cached, already pulled this NFL week")
except Exception as e:
    print("DATA MISSING: SumerSports routes not pulled, the board keeps its last pull or the estimate:", e)
try:   # route % by week: one pull per NFL week, as HeatRadar permitted
    print("heatradar", "downloaded" if wr.heatradar_pull(season) else "cached, already pulled this NFL week")
except Exception as e:
    print("DATA MISSING: HeatRadar routes not pulled, the board keeps its last pull or the season line:", e)
try:   # current injury status: the weekly roster above lags
    print("sleeper players", wr.sleeper_pull(f"{D}/sleeper_status.json"))
except Exception as e:
    print("DATA MISSING: Sleeper status not pulled, the board keeps its last pull or the labeled roster status:", e)
save(nfl.load_ff_opportunity(list(range(2012, season + 1)), "weekly"), "ffopp_weekly")   # career efficiency needs 2012+
