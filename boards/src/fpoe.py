"""Career half-PPR fantasy points over expected per opportunity (PLAN.md, Addendum B)."""
import numpy as np
import pandas as pd

import stash as S

ACT = {"yds": ["rec_yards_gained", "rush_yards_gained"], "td": ["rec_touchdown", "rush_touchdown"],
       "rec": ["receptions"], "two": ["rec_two_point_conv", "rush_two_point_conv"]}


def load_ffw(path=f"{S.DATA}/ffopp_weekly.parquet"):
    d = pd.read_parquet(path)
    d["season"] = d["season"].astype(int)
    d["week"] = d["week"].astype(int)
    def pts(suffix):
        f = lambda c: d[[x + suffix for x in c]].fillna(0).sum(axis=1)
        return 0.1 * f(ACT["yds"]) + 6 * f(ACT["td"]) + 0.5 * f(ACT["rec"]) + 2 * f(ACT["two"])
    d["actual"] = pts("")
    d["expected"] = pts("_exp")
    def pts_nt(suffix):   # no touchdowns, no two-point conversions
        f = lambda c: d[[x + suffix for x in c]].fillna(0).sum(axis=1)
        return 0.1 * f(ACT["yds"]) + 0.5 * f(ACT["rec"])
    d["actual_nt"] = pts_nt("")
    d["expected_nt"] = pts_nt("_exp")
    d["opps"] = d["rec_attempt"].fillna(0) + d["rush_attempt"].fillna(0)
    d = d[d["opps"] > 0]
    return d[["season", "week", "game_id", "player_id", "full_name", "position", "opps", "actual", "expected",
              "actual_nt", "expected_nt"]]


def career_fpoe(ffw, season, cutoff, min_opps=50):
    """Pooled over all prior seasons plus current-season weeks <= cutoff."""
    w = ffw[(ffw["season"] < season) | ((ffw["season"] == season) & (ffw["week"] <= cutoff))]
    g = w.groupby("player_id")[["opps", "actual", "expected"]].sum()
    g["career_fpoe"] = np.where(g["opps"] >= min_opps, (g["actual"] - g["expected"]) / g["opps"], np.nan)
    return g.rename(columns={"opps": "career_opps"})[["career_opps", "career_fpoe"]]


def season_fpoe(ffw, season, cutoff):
    w = ffw[(ffw["season"] == season) & (ffw["week"] <= cutoff)]
    g = w.groupby("player_id")[["opps", "actual", "expected"]].sum()
    g["season_fpoe"] = (g["actual"] - g["expected"]) / g["opps"]
    return g[["season_fpoe"]]


def reliability(ffw, max_season, min_half=75, positions=("RB",)):
    """Odd/even split of each player's career games (through max_season)."""
    w = ffw[(ffw["season"] <= max_season) & ffw["position"].isin(positions)].sort_values(["season", "week"])
    w = w.assign(k=w.groupby("player_id").cumcount() % 2)
    h = w.groupby(["player_id", "k"])[["opps", "actual", "expected"]].sum().reset_index()
    h = h[h["opps"] >= min_half]
    h["f"] = (h["actual"] - h["expected"]) / h["opps"]
    p = h.pivot(index="player_id", columns="k", values="f").dropna()
    return (p[0].corr(p[1]) if len(p) > 2 else np.nan), len(p)


def nt_rates(ffw, season, cutoff, career_min=50, season_min=20):
    """career_nt and season_nt (no-touchdown points over expected per opportunity)."""
    cw = ffw[(ffw["season"] < season) | ((ffw["season"] == season) & (ffw["week"] <= cutoff))]
    c = cw.groupby("player_id")[["opps", "actual_nt", "expected_nt"]].sum()
    c["career_nt"] = np.where(c["opps"] >= career_min, (c["actual_nt"] - c["expected_nt"]) / c["opps"], np.nan)
    sw = ffw[(ffw["season"] == season) & (ffw["week"] <= cutoff)]
    s = sw.groupby("player_id")[["opps", "actual_nt", "expected_nt"]].sum()
    s["season_nt"] = np.where(s["opps"] >= season_min, (s["actual_nt"] - s["expected_nt"]) / s["opps"], np.nan)
    return c[["career_nt"]].join(s[["season_nt"]], how="outer")


def reliability_nt(ffw, max_season, positions=("RB",)):
    """career_nt: odd/even career games, 75+ opps per half. season_nt: odd/even weeks within a
    season, 20+ opps per half."""
    w = ffw[(ffw["season"] <= max_season) & ffw["position"].isin(positions)].sort_values(["season", "week"])
    w = w.assign(k=w.groupby("player_id").cumcount() % 2)
    h = w.groupby(["player_id", "k"])[["opps", "actual_nt", "expected_nt"]].sum().reset_index()
    h = h[h["opps"] >= 75]; h["f"] = (h["actual_nt"] - h["expected_nt"]) / h["opps"]
    p = h.pivot(index="player_id", columns="k", values="f").dropna()
    out = {"career_nt": dict(r=p[0].corr(p[1]), n=len(p))}
    w2 = ffw[(ffw["season"] >= max_season - 2) & (ffw["season"] <= max_season) & ffw["position"].isin(positions)]
    w2 = w2[w2["week"] <= 18].assign(k=lambda x: x["week"] % 2)
    h2 = w2.groupby(["season", "player_id", "k"])[["opps", "actual_nt", "expected_nt"]].sum().reset_index()
    h2 = h2[h2["opps"] >= 20]; h2["f"] = (h2["actual_nt"] - h2["expected_nt"]) / h2["opps"]
    p2 = h2.pivot_table(index=["season", "player_id"], columns="k", values="f").dropna()
    out["season_nt"] = dict(r=p2[0].corr(p2[1]), n=len(p2))
    return out
