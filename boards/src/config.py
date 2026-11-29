"""Shared settings. SEASON/CUTOFF come from env, else auto: the latest week whose regular-season
games are all final in the schedule AND present in play-by-play, snap counts and ffopportunity."""
import os
import pandas as pd

DATA = os.environ.get("NFL_DATA", "data")
OUT = os.environ.get("BOARD_OUT", "out"); os.makedirs(OUT, exist_ok=True)
HERE = os.path.dirname(os.path.abspath(__file__))


def season_cutoff():
    s = pd.read_parquet(f"{DATA}/schedule.parquet"); s = s[s["game_type"] == "REG"]
    season = int(os.environ.get("SEASON", s["season"].max()))
    if os.environ.get("CUTOFF"):
        return season, int(os.environ["CUTOFF"])
    done = s.groupby("week")["result"].apply(lambda x: x.notna().all())
    full = [int(w) for w, ok in done.items() if ok]
    games = s.groupby("week")["game_id"].apply(set)
    have = None   # a week counts only when EVERY one of its games is in all three sources (snaps and
                  # ffopportunity for Monday night often land a day after play-by-play)
    for f in ("pbp", "snaps", "ffopp_weekly"):
        d = pd.read_parquet(f"{DATA}/{f}.parquet", columns=["season", "week", "game_id"])
        d = d[d["season"].astype(int) == season].dropna(subset=["week"])
        got = d.assign(week=d["week"].astype(int)).groupby("week")["game_id"].apply(set)
        wk = {int(w) for w in games.index if w in got.index and games[w] <= got[w]}
        have = wk if have is None else have & wk
    ok = [w for w in sorted(full) if w in have]
    cutoff = 0
    for w in ok:                       # contiguous from week 1
        if w == cutoff + 1: cutoff = w
    return season, cutoff
