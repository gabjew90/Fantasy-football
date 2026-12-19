"""Known-answer tests for jobopen on a stub bundle. Run from the release directory (props.calc importable):
python -m unittest test_jobopen"""
import sys
import unittest
from unittest import mock

import pandas as pd

sys.path.insert(0, ".")
import jobopen as J

P, M = "P", "M"          # the player (an RB) and his lead back


class Stub:
    """Montgomery-and-Marks: HOU weeks 1-5 played, week 6 priced, bye in week 3."""
    def __init__(self, m_pct=(.50, .55, None, .60, .14), report=(("M", 6, "Out"),), roster_weeks=range(1, 7),
                 m_res=()):
        weeks = [1, 2, 4, 5]
        self.schedule = pd.DataFrame([dict(season=2026, week=w, home_team="HOU", away_team="OPP") for w in weeks + [6]])
        self.rosters = pd.DataFrame(
            [dict(season=2026, week=w, team="HOU", gsis_id=P, full_name="Woody Marks", status="ACT") for w in range(1, 7)]
            + [dict(season=2026, week=w, team="HOU", gsis_id=M, full_name="David Montgomery",
                    status="RES" if w in m_res else "ACT") for w in roster_weeks])
        self._report = pd.DataFrame([dict(season=2026, week=w, team="HOU", gsis_id=g, report_status=s) for g, w, s in report],
                                    columns=["season", "week", "team", "gsis_id", "report_status"])
        carries = {1: 6, 2: 8, 4: 7, 5: 15}
        rows = [dict(game_id=f"g{w}", season=2026, week=w, team="HOU", gsis_id=P, carries=c, rush_yds=4.0 * c,
                     targets=2, receptions=1, rec_yds=8.0, completions=0, pass_yds=0.0) for w, c in carries.items()]
        snaps = []
        for w, p in zip([1, 2, 3, 4, 5], m_pct):
            if p is not None and w in weeks:
                rows.append(dict(game_id=f"g{w}", season=2026, week=w, team="HOU", gsis_id=M, carries=15, rush_yds=60.0,
                                 targets=2, receptions=1, rec_yds=8.0, completions=0, pass_yds=0.0))
                snaps.append(dict(game_id=f"g{w}", gsis_id=M, offense_pct=p))
        self.games = pd.DataFrame(rows)
        self.snap_share = pd.DataFrame(snaps, columns=["game_id", "gsis_id", "offense_pct"])

    def injury_report(self, season):
        return self._report

    def cut(self, df, season, week, name):
        return df[(df["season"] < season) | ((df["season"] == season) & (df["week"] < week))]


def run(b, market="rush_yds", pos="RB"):
    with mock.patch.object(J.player, "main_teammates", lambda b_, g, t, p, s, w: [M] if p == "RB" else []), \
         mock.patch.object(J.player, "current_starter", lambda *a: None):
        return J.job_open(b, P, "HOU", pos, 2026, 6, market)


class JobOpen(unittest.TestCase):
    def test_lead_back_left_early_and_is_out(self):
        r = run(Stub())
        self.assertEqual(len(r), 1)
        e = r[0]
        self.assertEqual((e["name"], e["status"]), ("David Montgomery", "Out"))
        self.assertEqual([(g["week"], g["work"], g["how"], g["mate_pct"]) for g in e["games"]], [(5, 15, "left early", 14)])
        self.assertEqual((e["with_n"], e["with_avg"]), (3, 7.0))          # weeks 1, 2, 4: (6 + 8 + 7) / 3

    def test_low_snaps_without_a_listing_is_a_full_game(self):
        # week-2 dip to 20% with no injury listing for week 4 (the next game, after the bye): not an exit
        r = run(Stub(m_pct=(.50, .20, None, .60, .14)))
        self.assertEqual([g["week"] for g in r[0]["games"]], [5])
        self.assertEqual(r[0]["with_n"], 3)

    def test_did_not_play(self):
        r = run(Stub(m_pct=(.50, None, None, .60, .55)))
        self.assertEqual([(g["week"], g["how"]) for g in r[0]["games"]], [(2, "out")])

    def test_not_listed_today_shows_nothing(self):
        self.assertEqual(run(Stub(report=())), [])

    def test_out_for_weeks_is_not_a_change(self):
        # no full game from him in the player's last 4 (weeks 1, 2, 4, 5): already in the recent numbers
        self.assertEqual(run(Stub(m_pct=(None, None, None, None, None), report=(), m_res=(5, 6))), [])

    def test_games_before_he_joined_do_not_count(self):
        r = run(Stub(m_pct=(None, .55, None, .60, .14), roster_weeks=range(2, 7)))
        self.assertEqual([g["week"] for g in r[0]["games"]], [5])         # week 1: not on the team yet

    def test_ir_today(self):
        r = run(Stub(report=(), m_res=(6,)))
        self.assertEqual(r[0]["status"], "on IR")

    def test_his_later_games_do_not_set_his_usual_share(self):
        # week 5 at 25% vs 50/55/60 (avg 55%): left early. A week-6 game at 5% (the priced week) must not
        # drag the average down to 42.5%, which would make week 5 a full game.
        b = Stub(m_pct=(.50, .55, None, .60, .25))
        b.games = pd.concat([b.games, pd.DataFrame([dict(game_id="g6", season=2026, week=6, team="HOU", gsis_id=M, carries=1,
                                                         rush_yds=1.0, targets=0, receptions=0, rec_yds=0.0, completions=0, pass_yds=0.0)])])
        b.snap_share = pd.concat([b.snap_share, pd.DataFrame([dict(game_id="g6", gsis_id=M, offense_pct=.05)])])
        self.assertEqual([(g["week"], g["how"]) for g in run(b)[0]["games"]], [(5, "left early")])

    def test_report_note(self):
        self.assertEqual(J.report_note(Stub(), "HOU", 2026, 6), "")
        self.assertEqual(J.report_note(Stub(report=()), "HOU", 2026, 6),
                         "Injury report not yet published: teammates out today are not known.")
        b = Stub(); b.injury_report = lambda s: None
        self.assertEqual(J.report_note(b, "HOU", 2026, 6), "Injury report not read: teammates out today are not known.")

    def test_markets(self):
        self.assertEqual(run(Stub(), market="pass_yds", pos="QB"), [])
        self.assertEqual(run(Stub(), market="rush_yds", pos="WR"), [])   # a receiver's carries: only the QB
        self.assertEqual(len(run(Stub(), market="receptions", pos="RB")), 1)   # an RB's catches: also the lead back


if __name__ == "__main__":
    unittest.main()
