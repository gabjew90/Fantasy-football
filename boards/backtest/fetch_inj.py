"""One-off: regular-season injury reports 2016-2025 for gap_bt.py. Older files have game_type, not season_type; hurt_next needs only REG rows."""
import nflreadpy as nfl
import pandas as pd
import polars as pl

out = []
for s in range(2016, 2026):
    d = nfl.load_injuries([s]).filter(pl.col("game_type") == "REG").select(["season", "team", "week", "gsis_id", "report_status"]).to_pandas()
    out.append(d)
    print("injuries", s, d.shape, d["report_status"].value_counts().head(4).to_dict())
pd.concat(out).dropna(subset=["week"]).to_parquet("data/injuries.parquet")
