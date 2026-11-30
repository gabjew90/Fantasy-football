"""Known-answer tests for sched_bt.py. Run from this folder: python -m unittest test_sched_bt   (SRC=<dir with wr.py>, default ../src)"""
import os, sys, unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.environ.get("SRC", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")))
import wr as W
import sched_bt as B

PAIRS = [(("A", "B"), ("C", "D")), (("A", "C"), ("B", "D")), (("A", "D"), ("B", "C"))]


def league(late, unplayed=()):
    """Four teams, each playing the other three twice in weeks 1-6, then A-B and C-D in week 15. Receivers score 20 against B
    and 10 against everyone else through week 6; `late` = {(offense, defense): points} for week 15, 10 where not given;
    `unplayed` = (week, home, away) games on the schedule with no result."""
    sched, stats = [], []
    for week in list(range(1, 7)) + [15]:
        for home, away in PAIRS[(week - 1) % 3] if week <= 6 else PAIRS[0]:
            sched.append(dict(season=2020, game_type="REG", week=week, home_team=home, away_team=away, result=1.0))
            for off, de in ((home, away), (away, home)):
                pts = (20 if de == "B" else 10) if week <= 6 else late.get((off, de), 10)
                stats.append(dict(season=2020, week=week, season_type="REG", team=off, position="WR", fantasy_points=pts, fantasy_points_ppr=pts))
    for week, home, away in unplayed:
        sched.append(dict(season=2020, game_type="REG", week=week, home_team=home, away_team=away, result=np.nan))
    return pd.DataFrame(stats), pd.DataFrame(sched)


class SeasonRows(unittest.TestCase):
    def setUp(self):
        self.stats, self.sched = league({("A", "B"): 30, ("C", "D"): 18})
        self.teams, self.defs, self.missing = B.season_rows(W, self.stats, self.sched, 2020, cut=6)
        self.t = {r["team"]: r for r in self.teams}
        self.d = {r["team"]: r for r in self.defs}

    def test_defense_numbers_through_the_cutoff(self):
        # B allowed 6 x 20 = 120 against usuals of 2 x 3 x 12 = 72 (each offense's other five games: 20 + 4 x 10)
        self.assertEqual(self.d["B"]["sched"], 0.667)
        # A allowed 6 x 10 = 60 against usuals of 2 x (10 + 14 + 14) = 76
        self.assertEqual((self.d["A"]["sched"], self.d["C"]["sched"], self.d["D"]["sched"]), (-0.211, -0.211, -0.211))

    def test_team_schedule_number_is_its_late_opponents_number(self):
        self.assertEqual({r["pos"] for r in self.teams}, {"WR"})                 # nobody scored at the other positions: no number, no row
        self.assertEqual(self.missing, [])
        self.assertEqual((self.t["A"]["sched"], self.t["B"]["sched"], self.t["C"]["sched"], self.t["A"]["games"]), (0.667, -0.211, -0.211, 1))

    def test_the_usual_leaves_out_early_games_against_a_late_opponent(self):
        self.assertAlmostEqual(self.t["A"]["out"], 2.0)                          # 30 against 10 a game vs C and D; with the two games vs B (20 each) it would be 13.33 and +1.25
        self.assertAlmostEqual(self.t["B"]["out"], 0.0)                          # 10 against 10 a game vs C and D
        self.assertAlmostEqual(self.t["C"]["out"], 0.2)                          # 18 against 15 a game vs A (10) and B (20)
        self.assertAlmostEqual(self.t["D"]["out"], 10 / 15 - 1)

    def test_defense_outcome_uses_the_same_usual(self):
        self.assertAlmostEqual(self.d["B"]["out"], 2.0)                          # allowed 30 to A, whose usual away from B is 10
        self.assertAlmostEqual(self.d["A"]["out"], 0.0)
        self.assertAlmostEqual(self.d["D"]["out"], 0.2)                          # allowed 18 to C (usual 15)
        self.assertAlmostEqual(self.d["C"]["out"], 10 / 15 - 1)

    def test_a_team_with_an_unplayed_late_game_is_left_out(self):
        stats, sched = league({("A", "B"): 30}, unplayed=[(16, "A", "C")])
        t, d, _ = B.season_rows(W, stats, sched, 2020, cut=6)
        self.assertEqual(sorted(r["team"] for r in t), ["B", "D"])               # A's and C's numbers count an opponent they never met
        self.assertEqual(sorted(r["team"] for r in d), ["A", "B", "C", "D"])     # a defense row needs no schedule number

    def test_no_late_game_or_no_number_gives_no_row(self):
        t, d, _ = B.season_rows(W, self.stats, self.sched[self.sched["week"] <= 6], 2020, cut=6)
        self.assertEqual((t, d), ([], []))
        t, d, _ = B.season_rows(W, self.stats, self.sched, 2020, cut=3)          # three games each: under the four a number needs
        self.assertEqual((t, d), ([], []))

    def test_result_in_the_boards_shape(self):
        res = dict(seasons="2016–2025", cutoff=11, schedule=dict(WR=dict(n=3, seasons=1, slope=0.5, lo=0.1, hi=0.9, holds=True, gap=0.05, gap_lo=0.0, gap_hi=0.1, spearman=0.2)))
        self.assertEqual(B.sched_test(res), dict(seasons="2016–2025", cutoff=11, WR=dict(n=3, slope=0.5, lo=0.1, hi=0.9, holds=True, gap=0.05, gap_lo=0.0, gap_hi=0.1)))


class Stats(unittest.TestCase):
    def frame(self, seasons=(1, 2)):
        rows = []
        for s in seasons:
            for i, (x, y) in enumerate([(-0.2, -0.1), (-0.1, -0.05), (0.0, 0.0), (0.1, 0.05), (0.2, 0.1), (0.3, 0.15)]):
                rows.append(dict(season=s, team=f"T{i}", pos="WR", sched=x, out=y))
        return pd.DataFrame(rows)

    def test_slope_gap_and_rank_correlation(self):
        d = self.frame()
        self.assertAlmostEqual(B.slope(d), 0.5)
        self.assertAlmostEqual(B.spearman(d), 1.0)
        self.assertAlmostEqual(B.third_gap(d), (0.1 + 0.15) / 2 - (-0.1 - 0.05) / 2)   # top two minus bottom two of six
        self.assertTrue(np.isnan(B.third_gap(d[d["team"].isin(["T0", "T1"])])))        # two rows a season: no thirds

    def test_interval_resamples_seasons(self):
        d = self.frame()
        self.assertEqual(B.interval(d, B.slope, draws=50), [0.5, 0.5])           # identical seasons: every draw gives the same slope
        e = pd.concat([d, self.frame(seasons=(3,)).assign(out=lambda x: -x["out"])])   # one season runs the other way
        lo, hi = B.interval(e, B.slope, draws=200)
        self.assertTrue(-0.5 <= lo < hi <= 0.5)
        self.assertEqual(B.interval(e, B.slope, draws=200), [lo, hi])            # same seed, same answer

    def test_summary_and_the_holds_rule(self):
        s = B.summarize(self.frame(), draws=50)["WR"]
        self.assertEqual((s["n"], s["seasons"], s["slope"], s["lo"], s["hi"], s["holds"], s["spearman"]), (12, 2, 0.5, 0.5, 0.5, True, 1.0))
        flat = B.summarize(self.frame().assign(out=0.0), draws=50)["WR"]
        self.assertEqual((flat["slope"] + 0.0, flat["holds"]), (0.0, False))     # an interval that touches 0 does not hold


if __name__ == "__main__":
    unittest.main()
