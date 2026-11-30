"""Harness checks for gap_bt.py on made-up panels. Run from boards-rb/backtest: python -m unittest test_gap_bt"""
import unittest

import numpy as np
import pandas as pd

import gap_bt as G


def panel(seed, planted, n=80):
    """Ten seasons of players. Planted: a stable talent drives WOPR, yards per route and later points, and points so far are a noisy read
    of it, so a low gap means bad luck. Not planted: later points depend only on points so far."""
    rng = np.random.default_rng(seed)
    rows = []
    for s in G.SEASONS:
        for i in range(n):
            t = rng.normal(10, 3)
            ppg = t + rng.normal(0, 2.5)
            wopr = (t - 2) / 16 + rng.normal(0, 0.04)
            yprr = 1 + (t - 10) * 0.12 + rng.normal(0, 0.2)
            rest = (t if planted else 3 + 0.7 * ppg) + rng.normal(0, 2)
            rows.append(dict(player_id=f"{s}-{i}", season=s, pos="WR", ppg=ppg, wopr=wopr, yprr=yprr, rest=rest))
    return G.add_gap(pd.DataFrame(rows))


class AddGap(unittest.TestCase):
    def test_exact_line_has_no_gap(self):
        d = pd.DataFrame(dict(season=2020, pos="WR", player_id=list("abcdef"), wopr=[.1, .2, .3, .4, .5, .7], yprr=[1, 2, 1, 3, 2, 2.5]))
        d["ppg"] = 2 + 10 * d["wopr"] + 3 * d["yprr"]
        g = G.add_gap(d)
        self.assertTrue(np.allclose(g["gap"], 0))
        self.assertTrue(np.allclose(g["usual"], d["ppg"]))

    def test_fit_is_per_season_and_position(self):
        d = pd.concat([pd.DataFrame(dict(season=s, pos=p, player_id=[f"{s}{p}{i}" for i in range(6)], wopr=[.1, .2, .3, .4, .5, .7], yprr=[1, 2, 1, 3, 2, 2.5]))
                       for s, p in ((2020, "WR"), (2020, "TE"), (2021, "WR"))], ignore_index=True)
        d["ppg"] = d["wopr"] * d["season"].map({2020: 10, 2021: 40}) * d["pos"].map({"WR": 1, "TE": 3})
        self.assertTrue(np.allclose(G.add_gap(d)["gap"], 0))

    def test_low_is_the_bottom_quarter(self):
        p = panel(0, True)
        self.assertAlmostEqual(p["low"].mean(), 0.25, delta=0.01)
        for _, s in p.groupby("season"):   # the quarter is per season
            self.assertLess(s[s["low"]]["gap"].max(), s[~s["low"]]["gap"].min())


class Loso(unittest.TestCase):
    def test_a_season_never_trains_itself(self):
        d = pd.DataFrame(dict(season=[1, 1, 1, 2, 2, 2], x=[0., 1., 2., 0., 1., 2.], y=[0., 1., 2., 100., 101., 102.]))
        self.assertTrue(np.allclose(G.loso(d, ["x"], "y"), [100, 101, 102, 0, 1, 2]))


class Edge(unittest.TestCase):
    def test_known_difference(self):
        e = G.edge([2, 2, 0, 0], [True, True, False, False], ["a", "b", "c", "d"])
        self.assertEqual(e["edge"], 2.0)
        self.assertEqual(e["n"], 2)

    def test_empty_group(self):
        self.assertIsNone(G.edge([1, 2], [False, False], ["a", "b"])["edge"])


class Verdict(unittest.TestCase):
    def test_planted_passes(self):
        self.assertEqual(sum(G.verdict(panel(s, True))["passed"] for s in range(5)), 5)

    def test_no_effect_fails(self):
        self.assertEqual(sum(G.verdict(panel(s, False))["passed"] for s in range(5)), 0)

    def test_shuffling_kills_a_planted_effect(self):
        self.assertFalse(G.verdict(G.shuffled(panel(0, True)))["passed"])


class Teams(unittest.TestCase):
    def test_old_codes_become_play_by_play_codes(self):
        d = G.same_teams(pd.DataFrame(dict(home_team=["OAK", "SD"], away_team=["LAR", "NE"])), ("home_team", "away_team"))
        self.assertEqual(d["home_team"].tolist(), ["LV", "LAC"])
        self.assertEqual(d["away_team"].tolist(), ["LA", "NE"])


class Rounding(unittest.TestCase):
    def test_edge_is_not_rounded(self):
        self.assertAlmostEqual(G.edge([0.496, 0], [True, False], ["a", "b"], n=50)["edge"], 0.496)


class MissingSeason(unittest.TestCase):
    def test_a_short_panel_cannot_pass(self):
        p = panel(0, True)
        r = G.verdict(p[p["season"] != 2016])
        self.assertFalse(r["checks"]["all_seasons"])
        self.assertFalse(r["passed"])


class Outcomes(unittest.TestCase):
    """Six-week season: cutoff 2, outcome weeks 3 to 5, week 6 left out."""

    def setUp(self):
        self.sched = pd.DataFrame(dict(season=2020, game_type="REG", week=range(1, 7), home_team="AAA", away_team="BBB", game_id=[f"g{i}" for i in range(1, 7)]))
        self.inj = pd.DataFrame(dict(season=[], team=[], week=[], gsis_id=[], report_status=[]))
        self.ros = pd.DataFrame(dict(season=[], team=[], week=[], gsis_id=[], status=[]))
        self.d = pd.DataFrame(dict(player_id=["p"], team=["AAA"]))
        self.stats = pd.DataFrame(dict(season=2020, season_type="REG", player_id="p", week=range(1, 7), fantasy_points=[100., 100., 3., 5., 7., 100.], fantasy_points_ppr=[100., 100., 5., 7., 9., 100.]))

    def part(self, weeks):
        return pd.DataFrame(dict(season=2020, week=weeks, team="AAA", player_id="p", offense_snaps=50, offense_pct=0.8))

    def test_window_skips_the_snapshot_and_the_last_week(self):
        r = G.outcomes(self.d, 2020, 2, self.part([1, 2, 3, 4, 5, 6]), self.stats, self.sched, self.inj, self.ros).iloc[0]
        self.assertEqual(r["rest_games"], 3)
        self.assertAlmostEqual(r["rest"], (4 + 6 + 8) / 3)
        self.assertAlmostEqual(r["rest_all"], (4 + 6 + 8) / 3)

    def test_missed_games_count_as_zero_only_in_rest_all(self):
        s = self.stats[self.stats["week"] != 5]
        r = G.outcomes(self.d, 2020, 2, self.part([1, 2, 3, 4]), s, self.sched, self.inj, self.ros).iloc[0]
        self.assertEqual(r["rest_games"], 2)
        self.assertAlmostEqual(r["rest"], (4 + 6) / 2)
        self.assertAlmostEqual(r["rest_all"], (4 + 6) / 3)


class Improved(unittest.TestCase):
    def test_counts_against_near_peers_only(self):
        d = pd.DataFrame(dict(season=2020, pos="WR", low=[True, False, False], ppg=[5., 5.5, 12.], rest=[6., 5., 13.]))
        self.assertEqual(G.improved_vs_peers(d), dict(low=1.0, peers=0.0, n=1))


if __name__ == "__main__":
    unittest.main()
