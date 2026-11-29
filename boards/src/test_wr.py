import json, os, sys, unittest
import numpy as np, pandas as pd
sys.path.insert(0, ".")
import stash as S
import wr as W
import tempfile


class Shares(unittest.TestCase):
    def setUp(self):
        # team AAA: week 1 targets: A x3 (air 10 each), B x1 (air 5); week 2: B x4 (air 5 each), A absent
        rows = [dict(week=1, game_id="g1", team="AAA", player_id="A", air=10.0)] * 3 \
             + [dict(week=1, game_id="g1", team="AAA", player_id="B", air=5.0)] \
             + [dict(week=2, game_id="g2", team="AAA", player_id="B", air=5.0)] * 4
        self.t = pd.DataFrame(rows)
        self.part = pd.DataFrame([dict(week=1, team="AAA", player_id="A", offense_snaps=40),
                                  dict(week=1, team="AAA", player_id="B", offense_snaps=30),
                                  dict(week=2, team="AAA", player_id="A", offense_snaps=0),
                                  dict(week=2, team="AAA", player_id="B", offense_snaps=50),
                                  dict(week=2, team="AAA", player_id="C", offense_snaps=20)])

    def test_share_only_games_played(self):
        s = W.shares(self.t, self.part).set_index("player_id")
        self.assertAlmostEqual(s.loc["A", "tgt_share"], 3 / 4)          # week 2 excluded (0 snaps)
        self.assertEqual(s.loc["A", "games"], 1)
        self.assertAlmostEqual(s.loc["B", "tgt_share"], 5 / 8)
        self.assertAlmostEqual(s.loc["A", "air_share"], 30 / 35)
        self.assertAlmostEqual(s.loc["B", "air_share"], 25 / 55)
        self.assertAlmostEqual(s.loc["A", "wopr"], 1.5 * 0.75 + 0.7 * 30 / 35)
        self.assertAlmostEqual(s.loc["C", "tgt_share"], 0.0)           # played, no targets
        self.assertAlmostEqual(s.loc["B", "tpg"], 2.5)

    def test_air_denominator_all_attempts(self):
        tair = pd.DataFrame([dict(team="AAA", week=1, ta=50.0), dict(team="AAA", week=2, ta=20.0)])
        s = W.shares(self.t, self.part, tair).set_index("player_id")
        self.assertAlmostEqual(s.loc["A", "air_share"], 30 / 50)
        self.assertAlmostEqual(s.loc["B", "air_share"], 25 / 70)

    def test_traded_player_pooled(self):
        t = pd.concat([self.t, pd.DataFrame([dict(week=3, game_id="g3", team="BBB", player_id="A", air=0.0),
                                             dict(week=3, game_id="g3", team="BBB", player_id="Z", air=0.0)])])
        part = pd.concat([self.part, pd.DataFrame([dict(week=3, team="BBB", player_id="A", offense_snaps=30)])])
        s = W.shares(t, part).set_index("player_id")
        self.assertAlmostEqual(s.loc["A", "tgt_share"], (3 + 1) / (4 + 2))
        self.assertEqual(s.loc["A", "team"], "BBB")


class GroupNames(unittest.TestCase):
    def test_plain_names(self):
        self.assertEqual(W.GROUPS, ("Snaps and targets both up", "Snaps up, targets not yet", "Targets up, snaps flat", "Snaps down"))


class LastN(unittest.TestCase):
    """shares(last_n=3): his last three full games by week; byes, missed games and games he left early don't count."""
    def setUp(self):
        # A plays weeks 1, 2, 3, 6 and 7; team bye in week 4 (no team rows); he misses week 5 (no snap, no target)
        # and leaves week 6 early. Per week: his targets, his air yards, team targets, team air yards.
        rows, tair = [], []
        for w, a, air, tt, ta in [(1, 1, 5, 10, 50), (2, 2, 10, 10, 50), (3, 3, 20, 10, 50), (5, 0, 0, 10, 40), (6, 0, 0, 10, 50), (7, 4, 30, 10, 60)]:
            rows += [dict(week=w, game_id=f"g{w}", team="AAA", player_id="A", air=air / a if a else 0.0)] * a
            rows += [dict(week=w, game_id=f"g{w}", team="AAA", player_id="Z", air=0.0)] * (tt - a)
            tair.append(dict(team="AAA", week=w, ta=float(ta)))
        self.t, self.tair = pd.DataFrame(rows), pd.DataFrame(tair)
        self.part = pd.DataFrame([dict(week=w, team="AAA", player_id="A", offense_snaps=s) for w, s in [(1, 40), (2, 40), (3, 40), (6, 3), (7, 40)]])
        self.ex = {("AAA", 6, "A")}

    def test_last_three_full_games(self):
        s = W.shares(self.t, self.part, self.tair, self.ex, last_n=3).set_index("player_id").loc["A"]
        self.assertEqual(s["games_full"], 3)                               # weeks 2, 3, 7
        self.assertAlmostEqual(s["tgt_share"], 9 / 30)
        self.assertAlmostEqual(s["air_share"], 60 / 160)
        self.assertAlmostEqual(s["wopr"], 1.5 * 9 / 30 + 0.7 * 60 / 160)
        self.assertEqual((s["targets"], s["games"]), (10, 5))              # counts keep every game played

    def test_before_the_window(self):
        s = W.shares(self.t, self.part, self.tair, self.ex, before_last=3).set_index("player_id").loc["A"]
        self.assertEqual(s["games_full"], 1)                               # week 1 only: 2, 3, 7 are the window
        self.assertAlmostEqual(s["tgt_share"], 1 / 10)
        self.assertAlmostEqual(s["air_share"], 5 / 50)

    def test_before_with_a_pending_exit(self):
        ex = self.ex | {("AAA", 7, "A")}                                     # week 7 left out as a pending exit
        s = W.shares(self.t, self.part, self.tair, ex, before_last=2).set_index("player_id").loc["A"]
        self.assertEqual(s["games_full"], 1)                               # full games 1, 2, 3; before the last two: week 1
        self.assertAlmostEqual(s["tgt_share"], 1 / 10)
        with self.assertRaises(ValueError):
            W.shares(self.t, self.part, self.tair, self.ex, last_n=3, before_last=3)

    def test_season_unchanged_without_last_n(self):
        s = W.shares(self.t, self.part, self.tair, self.ex).set_index("player_id").loc["A"]
        self.assertEqual(s["games_full"], 4)
        self.assertAlmostEqual(s["tgt_share"], 10 / 40)

    def test_weekly_rows_pick_the_same_games(self):
        r = W.share_trend(self.t, self.part, exits=self.ex).set_index("player_id").loc["A"]
        self.assertEqual([w[0] for w in W.last_full_weeks(r["weekly"], 3)], [2, 3, 7])

    def test_fewer_games_than_n(self):
        part = self.part[self.part["week"] <= 2]
        t = self.t[self.t["week"] <= 2]
        s = W.shares(t, part, self.tair, last_n=3).set_index("player_id").loc["A"]
        self.assertEqual(s["games_full"], 2)
        self.assertAlmostEqual(s["tgt_share"], 3 / 20)


class PendingExit(unittest.TestCase):
    """Waddle, week 9: 19% of snaps after 60s-70s, Sleeper Out (Head), next report not out yet."""
    def setUp(self):
        self.part = pd.DataFrame([dict(season=2026, week=w, team="DEN", player_id=p, offense_snaps=s, offense_pct=f)
                                  for p, rows in [("W", [(7, 40, .56), (8, 30, .45), (9, 12, .19)]), ("S", [(7, 50, .70), (8, 55, .81), (9, 20, .25)]),
                                                  ("Q", [(7, 40, .60), (8, 42, .62), (9, 41, .61)])] for w, s, f in rows])

    def test_hurt_now_and_few_snaps(self):
        got = W.pending_exits(self.part, {"W": ("DEN", "Out"), "S": ("DEN", None), "Q": ("DEN", "Questionable")}, {"DEN": 9})
        self.assertEqual(got, {("DEN", 9, "W")})                          # S healthy, Q played his usual snaps

    def test_already_flagged_or_other_team(self):
        self.assertEqual(W.pending_exits(self.part, {"W": ("DEN", "Out")}, {"DEN": 9}, exits={("DEN", 9, "W")}), set())
        self.assertEqual(W.pending_exits(self.part, {"W": ("DEN", "Out")}, {"KC": 9}), set())

    def test_not_listed_hurt_codes(self):
        self.assertEqual(W.pending_exits(self.part, {"W": ("DEN", "Sus")}, {"DEN": 9}), set())


class L3Fields(unittest.TestCase):
    def test_fields(self):
        wk_ = [[1, 2, 10, 0, 70, 0, 80], [2, 3, 10, 0, 70, 1, 80], [3, 1, 10, 1, 20, 0, None], [4, 4, 10, 0, 75, 0, 85], [5, 0, 10, 0, 19, 0, 16]]
        f, ok = W.l3_fields(wk_, 0.4567, 3, 4, skip={5})
        self.assertTrue(ok)
        self.assertEqual(f, dict(wopr_l3=0.457, l3_weeks=[1, 2, 4], l3_mate=[2], l3_skip=[5], wopr_before=None, l3_change=None))   # left early (3) and pending (5) out

    def test_change_vs_earlier_games(self):
        wk_ = [[w, 2, 10, 0, 70, 0, 80] for w in range(1, 7)]
        f, ok = W.l3_fields(wk_, 0.60, 3, 6, before=0.45, before_games=3)
        self.assertEqual((f["wopr_before"], f["l3_change"]), (0.45, 0.15))
        f, ok = W.l3_fields(wk_, 0.60, 3, 5, before=0.45, before_games=2)   # two earlier games: no comparison
        self.assertEqual((f["wopr_before"], f["l3_change"]), (None, None))

    def test_blank_under_minimum_or_no_wopr(self):
        wk_ = [[1, 2, 10, 0, 70, 0, 80]] * 3
        self.assertEqual(W.l3_fields(wk_, 0.4, 3, 3), (dict(wopr_l3=None, l3_weeks=[], l3_mate=[], l3_skip=[], wopr_before=None, l3_change=None), True))
        self.assertIsNone(W.l3_fields(wk_, float("nan"), 3, 5)[0]["wopr_l3"])

    def test_disagreeing_games_blank_not_crash(self):
        wk_ = [[w, 2, 10, 0, 70, 0, 80] for w in range(1, 6)]
        f, ok = W.l3_fields(wk_, 0.4, 2, 5)
        self.assertFalse(ok)
        self.assertIsNone(f["wopr_l3"])


class TargetsPerRoute(unittest.TestCase):
    def test_rates_and_pooled_average(self):
        per, avg = W.targets_per_route({"a": 30, "b": 10, "c": 5, "d": 40}, {"a": 100, "b": 40, "c": 20, "d": 200},
                                       {"a": "WR", "b": "WR", "c": "TE", "d": "TE"}, min_routes=50, avg_min=100)
        self.assertEqual(per, {"a": 0.3, "b": None, "c": None, "d": 0.2})        # under 50 routes: blank
        self.assertEqual(avg, {"WR": 0.3, "TE": 0.2})                          # pooled over 100+ routes only

    def test_no_big_players(self):
        self.assertEqual(W.targets_per_route({"a": 3}, {"a": 60}, {"a": "TE"}, min_routes=50, avg_min=100)[1], {"TE": None})


class Trend(unittest.TestCase):
    def test_trend(self):
        # A plays weeks 1-4 (team bye week 5 = no row). targets/team: 1/10, 2/10, 3/10, 6/10
        rows = []
        for w, a in [(1, 1), (2, 2), (3, 3), (4, 6)]:
            rows += [dict(week=w, game_id=f"g{w}", team="AAA", player_id="A", air=0.0)] * a
            rows += [dict(week=w, game_id=f"g{w}", team="AAA", player_id="Z", air=0.0)] * (10 - a)
        part = pd.DataFrame([dict(week=w, team="AAA", player_id="A", offense_snaps=30, offense_pct=0.5) for w in (1, 2, 3, 4)])
        r = W.share_trend(pd.DataFrame(rows), part).set_index("player_id").loc["A"]
        self.assertEqual(r["weekly"], [[1, 1, 10, 0, 50], [2, 2, 10, 0, 50], [3, 3, 10, 0, 50], [4, 6, 10, 0, 50]])


def rice():
    """Rashee Rice, 2026 weeks 1-4: targets 2/25, 6/43, 9/23, 0/27; snaps 83%, 79%, 77%, 10% (hurt in week 4)."""
    rows = []
    for w, a, tt in [(1, 2, 25), (2, 6, 43), (3, 9, 23), (4, 0, 27)]:
        rows += [dict(week=w, game_id=f"g{w}", team="KC", player_id="R", air=0.0)] * a
        rows += [dict(week=w, game_id=f"g{w}", team="KC", player_id="Z", air=0.0)] * (tt - a)
    part = pd.DataFrame([dict(season=2026, week=w, team="KC", player_id="R", offense_snaps=s, offense_pct=p)
                         for w, s, p in [(1, 57, .83), (2, 63, .79), (3, 40, .77), (4, 6, .10)]])
    return pd.DataFrame(rows), part


def wk(snaps, shares, early=(), mate=()):
    """Weekly rows from snap % and target share % lists (team targets 100 each week)."""
    return [[i + 1, s, 100, int(i + 1 in early), p, int(i + 1 in mate)] for i, (p, s) in enumerate(zip(snaps, shares))]


class RoleGroup(unittest.TestCase):
    def test_four_readings(self):
        self.assertEqual(W.role_group(wk([50, 55, 60, 65], [10, 12, 14, 16]))[0], W.GROUPS[0])           # +5 / +2
        self.assertEqual(W.role_group(wk([50, 55, 60, 65], [10, 10, 11, 10]))[0], W.GROUPS[1])  # +5 / +0.1
        self.assertEqual(W.role_group(wk([80, 81, 80, 81], [10, 14, 18, 22]))[0], W.GROUPS[2])
        self.assertEqual(W.role_group(wk([80, 75, 70, 65], [20, 20, 20, 20]))[0], W.GROUPS[3])
        self.assertIsNone(W.role_group(wk([80, 80, 80, 80], [20, 18, 16, 14]))[0])   # flat snaps, falling targets: none

    def test_meyers_is_more_targets_same_snaps(self):
        g, s, t, n = W.role_group(wk([65, 90, 81, 82, 85, 75], [10, 4, 30, 17, 8, 24]))
        self.assertEqual((g, s, t, n), (W.GROUPS[2], 1.0, 2.0, 6))   # rounded shares: 34.5 / 17.5

    def test_excluded_weeks_and_minimum(self):
        rows = wk([50, 55, 5, 60, 65], [10, 12, 0, 14, 16], early=(3,))           # left early: out of the trend
        self.assertEqual(W.role_group(rows)[3], 4)
        rows = wk([50, 55, 90, 60, 65], [10, 12, 40, 14, 16], mate=(3,))          # a top target earner out: out
        self.assertEqual(W.role_group(rows)[:2], (W.GROUPS[0], 5.0))
        self.assertEqual(W.role_group(wk([50, 60, 70], [10, 12, 14])), (None, None, None, 3))   # under 4 full games

    def test_under_floor(self):
        self.assertTrue(W.snaps_up_under_floor(wk([40, 54], [10, 16]), 2))        # Lane: 54 vs 40, the team's latest game
        self.assertFalse(W.snaps_up_under_floor(wk([40, 48], [10, 16]), 2))       # +8 only
        self.assertFalse(W.snaps_up_under_floor(wk([20, 35], [10, 16]), 2))       # +15 but under 40%
        self.assertFalse(W.snaps_up_under_floor(wk([54], [16]), 1))               # no earlier game
        self.assertFalse(W.snaps_up_under_floor(wk([40, 54], [10, 16]), 6))       # the jump was weeks ago (IR since)
        self.assertFalse(W.snaps_up_under_floor(wk([40, 82, 10], [10, 16, 0], mate=(3,)), 3))   # latest game not a full one

    def test_flag_mate_out(self):
        out = {"AAA": [("X", {2}), ("P", {3})]}
        rows = [[1, 1, 10, 0, 80], [2, 1, 10, 0, 80], [3, 1, 10, 0, 80]]
        self.assertEqual([r[5] for r in W.flag_mate_out(rows, "AAA", "P", out)], [0, 1, 0])   # his own absence is not a flag


class Last2Tpg(unittest.TestCase):
    def test_last_two_games(self):
        self.assertEqual(W.last2_tpg([[1, 9, 27, 0, 70], [7, 10, 29, 0, 85], [8, 12, 25, 0, 96]]), 11.0)

    def test_skips_a_game_he_left_early(self):
        self.assertEqual(W.last2_tpg([[6, 7, 29, 0, 82], [7, 5, 29, 0, 64], [8, 1, 31, 1, 12]]), 6.0)

    def test_needs_two_games(self):
        self.assertIsNone(W.last2_tpg([[6, 7, 29, 0, 82], [7, 1, 29, 1, 12]]))
        self.assertIsNone(W.last2_tpg([]))


class RouteYards(unittest.TestCase):
    def setUp(self):
        base = dict(season=2026, season_type="REG", posteam="AAA", play_type="pass", pass_attempt=1, two_point_attempt=0, sack=0, qb_dropback=1)
        rows = [dict(base, week=1, receiver_player_id="A", receiving_yards=5.0)] * 60        # 60 targets, 300 yards
        rows += [dict(base, week=1, receiver_player_id="T", receiving_yards=2.0)] * 20       # 20 targets, 40 yards
        rows += [dict(base, week=1, receiver_player_id=None, receiving_yards=np.nan)] * 16   # throwaways
        rows += [dict(base, week=1, sack=1, pass_attempt=0, receiver_player_id=None, receiving_yards=np.nan)] * 2
        rows += [dict(base, week=1, play_type="run", pass_attempt=0, receiver_player_id=None, receiving_yards=np.nan)] * 2   # scrambles: 100 dropbacks
        rows += [dict(base, week=1, play_type="run", pass_attempt=0, qb_dropback=0, receiver_player_id=None, receiving_yards=np.nan)] * 30
        rows += [dict(base, week=1, play_type="no_play", receiver_player_id=None, receiving_yards=np.nan)] * 5    # penalty: not a dropback
        rows += [dict(base, week=1, two_point_attempt=1, receiver_player_id="A", receiving_yards=2.0)]            # 2-pt: not a dropback or yards
        rows += [dict(base, week=2, receiver_player_id="A", receiving_yards=50.0)] * 3       # the game he left early
        self.pbp = pd.DataFrame(rows)
        self.part = pd.DataFrame([dict(week=1, team="AAA", player_id="A", offense_snaps=70, offense_pct=1.0),
                                  dict(week=1, team="AAA", player_id="T", offense_snaps=35, offense_pct=0.5),
                                  dict(week=1, team="AAA", player_id="S", offense_snaps=28, offense_pct=0.4),
                                  dict(week=2, team="AAA", player_id="A", offense_snaps=9, offense_pct=0.1)])
        self.pos = {"A": "WR", "T": "TE", "S": "WR"}

    def test_known_answers(self):
        a = W.route_yards(self.pbp, self.part, self.pos, 2026, 8, {("AAA", 2, "A")})
        self.assertAlmostEqual(a.loc["A", "routes"], 100 / 0.933)
        self.assertAlmostEqual(a.loc["A", "yds"], 300)                  # early-exit week and 2-pt left out
        self.assertAlmostEqual(a.loc["A", "yprr"], 300 / (100 / 0.933))
        self.assertAlmostEqual(a.loc["T", "routes"], 50 / 0.985)
        self.assertAlmostEqual(a.loc["T", "yprr"], 40 / (50 / 0.985))

    def test_blank_under_the_route_floor(self):
        a = W.route_yards(self.pbp, self.part, self.pos, 2026, 8, {("AAA", 2, "A")})
        self.assertAlmostEqual(a.loc["S", "routes"], 40 / 0.933)        # 42.9 estimated routes
        self.assertTrue(np.isnan(a.loc["S", "yprr"]))

    def test_cutoff_and_early_exit_counted_when_not_flagged(self):
        a = W.route_yards(self.pbp, self.part, self.pos, 2026, 8)
        self.assertAlmostEqual(a.loc["A", "yds"], 450)
        self.assertAlmostEqual(a.loc["A", "routes"], (100 + 0.1 * 3) / 0.933)
        b = W.route_yards(self.pbp, self.part, self.pos, 2026, 1)
        self.assertAlmostEqual(b.loc["A", "yds"], 300)


class RouteParticipation(unittest.TestCase):
    def test_share_of_dropbacks_capped_at_100(self):
        pbp = pd.DataFrame([dict(season=2026, season_type="REG", posteam="AAA", week=1, play_type="pass", pass_attempt=1,
                                 two_point_attempt=0, sack=0, qb_dropback=1, receiver_player_id="A", receiving_yards=5.0)] * 100)
        part = pd.DataFrame([dict(week=1, team="AAA", player_id="A", offense_snaps=70, offense_pct=1.0),
                             dict(week=1, team="AAA", player_id="B", offense_snaps=35, offense_pct=0.5)])
        a = W.route_yards(pbp, part, {"A": "WR", "B": "WR"}, 2026, 8)
        self.assertEqual(a.loc["A", "route_pct"], 1.0)                  # 1.0 / 0.933 is over 100%
        self.assertAlmostEqual(a.loc["B", "route_pct"], 0.5 / 0.933)


class HalfPprPpg(unittest.TestCase):
    def test_full_games_with_a_snap(self):
        base = dict(season=2026, season_type="REG", player_id="A")
        stats = pd.DataFrame([dict(base, week=1, fantasy_points=10.0, fantasy_points_ppr=16.0),   # 13 half-PPR
                              dict(base, week=2, fantasy_points=50.0, fantasy_points_ppr=50.0),   # left early: not counted
                              dict(base, week=4, fantasy_points=99.0, fantasy_points_ppr=99.0),   # past the cutoff
                              dict(base, week=1, season_type="POST", fantasy_points=99.0, fantasy_points_ppr=99.0)])
        part = pd.DataFrame([dict(week=1, team="AAA", player_id="A", offense_snaps=40),
                             dict(week=2, team="AAA", player_id="A", offense_snaps=5),
                             dict(week=3, team="AAA", player_id="A", offense_snaps=30),           # snaps, no stat row: 0 points
                             dict(week=4, team="AAA", player_id="A", offense_snaps=30)])
        got = W.half_ppr_ppg(stats, part, 2026, 3, {("AAA", 2, "A")})
        self.assertAlmostEqual(got["A"], 6.5)


Q = '\\"'   # the page's escaped JSON quote


def sumer_row(first, last, jersey, code, routes, yds):
    return (f'{Q}footballName{Q}:{Q}{first}{Q},{Q}lastName{Q}:{Q}{last}{Q},{Q}jerseyNumber{Q}:{jersey},{Q}position{Q}:{Q}WR{Q},'
            f'{Q}sumerTeam{Q}:{{{Q}teamCode{Q}:{Q}{code}{Q},{Q}longName{Q}:{Q}x{Q}}},{Q}routesRun{Q}:{routes},{Q}receptions{Q}:9,{Q}receivingYards{Q}:{yds},{Q}targetShare{Q}:1')


class Sumer(unittest.TestCase):
    def test_parse_and_team_codes(self):
        h = sumer_row("Trey", "McBride", 85, "ARZ", 337, 544) + sumer_row("Ja'Marr", "Chase", "null", "CIN", 238, 492)
        self.assertEqual(W.sumer_parse(h), [dict(first="Trey", last="McBride", jersey=85, team="ARI", routes=337, yds=544),
                                       dict(first="Ja'Marr", last="Chase", jersey=None, team="CIN", routes=238, yds=492)])

    def test_parse_null_first_name(self):
        q = Q
        h = sumer_row("Ann", "Lee", 1, "SEA", 10, 20) + (f'{q}footballName{q}:null,{q}lastName{q}:{q}Roe{q},{q}jerseyNumber{q}:7,{q}position{q}:{q}WR{q},'
            f'{q}sumerTeam{q}:{{{q}teamCode{q}:{q}NE{q}}},{q}routesRun{q}:30,{q}receptions{q}:3,{q}receivingYards{q}:40,')
        got = W.sumer_parse(h)
        self.assertEqual(got[0]["last"], "Lee")
        self.assertEqual(got[1], dict(first="", last="Roe", jersey=7, team="NE", routes=30, yds=40))   # not merged into the row before

    def test_parse_traded_player_uses_current_team(self):
        q = Q
        h = (f'{q}footballName{q}:{q}Marvin{q},{q}lastName{q}:{q}Harrison{q},{q}currentTeamCode{q}:{q}HST{q},{q}jerseyNumber{q}:18,'
             f'{q}sumerTeam{q}:null,{q}routesRun{q}:159,{q}receptions{q}:9,{q}receivingYards{q}:125,')
        self.assertEqual(W.sumer_parse(h), [dict(first="Marvin", last="Harrison", jersey=18, team="HOU", routes=159, yds=125)])

    def test_parse_refuses_rows_it_cannot_read(self):
        with self.assertRaises(ValueError):
            W.sumer_parse(sumer_row("A", "B", 1, "SEA", 10, 20) + f'{Q}routesRun{Q}:5')

    def test_norm(self):
        self.assertEqual(W.sumer_norm("D.K. Metcalf"), W.sumer_norm("DK Metcalf"))
        self.assertEqual(W.sumer_norm("Harold Fannin Jr."), W.sumer_norm("Harold Fannin"))
        self.assertEqual(W.sumer_norm("Jaxon Smith-Njigba"), "jaxon smith njigba")

    def test_match(self):
        roster = [dict(gsis_id="F", team="CLE", jersey_number=44, full_name="Harold Fannin Jr.", last_name="Fannin"),
                  dict(gsis_id="T", team="BUF", jersey_number=2, full_name="DJ Moore", last_name="Moore"),
                  dict(gsis_id="N", team="SEA", jersey_number=8, full_name="Nick Nickname", last_name="Nickname"),
                  dict(gsis_id="X", team="DAL", jersey_number=9, full_name="Wrong Join", last_name="Join"),
                  dict(gsis_id="A1", team="LV", jersey_number=None, full_name="Al Same", last_name="Same"),
                  dict(gsis_id="A2", team="LV", jersey_number=None, full_name="Bo Same", last_name="Same")]
        rows = [dict(first="Harold", last="Fannin", jersey=44, team="CLE", routes=261, yds=411),   # suffix
                dict(first="D.J.", last="Moore", jersey=2, team="CHI", routes=100, yds=258),       # traded: last name + jersey
                dict(first="Nicholas", last="Nickname", jersey=None, team="SEA", routes=80, yds=90),   # last name + team
                dict(first="Wrong", last="Join", jersey=9, team="DAL", routes=50, yds=500),        # yards too far off
                dict(first="Cy", last="Same", jersey=None, team="LV", routes=50, yds=5)]           # two fit: no guess
        got, rep = W.sumer_match(rows, roster, dict(F=411, T=250, N=90, X=100))
        self.assertEqual(got, {"F": dict(routes=261, yds=411), "T": dict(routes=100, yds=258), "N": dict(routes=80, yds=90)})
        self.assertEqual(rep["unmatched"], ["Cy Same LV"])
        self.assertEqual(rep["off"], ["Wrong Join DAL: 500 vs 100"])
        self.assertAlmostEqual(rep["agree"], 2 / 3)                     # Moore is 8 yards off

    def test_pull_once_per_nfl_week(self):
        tue = W.SUMER_WEEK_START + 2900 * W.SUMER_WEEK                  # a Tuesday at the turnover
        page = sumer_row("A", "B", 1, "SEA", 10, 20)
        with tempfile.TemporaryDirectory() as d:
            keep, W.SUMER_CACHE = W.SUMER_CACHE, d
            try:
                calls = []
                get = lambda u: (calls.append(u), page)[1]
                self.assertTrue(W.sumer_pull(2026, now=tue + 86400, fetch=get))          # Wednesday
                self.assertEqual(len(calls), 2)                         # one page per position
                self.assertFalse(W.sumer_pull(2026, now=tue + 6 * 86400, fetch=get))     # Monday: same NFL week
                self.assertEqual(len(calls), 2)
                self.assertTrue(W.sumer_pull(2026, now=tue + 7 * 86400 + 60, fetch=get)) # next Tuesday, 6 days after the last pull
                self.assertEqual(len(calls), 4)
                self.assertFalse(W.sumer_pull(2026, now=tue + 8 * 86400, fetch=get))
            finally:
                W.SUMER_CACHE = keep

    def test_bad_page_keeps_the_last_pull(self):
        tue = W.SUMER_WEEK_START + 2900 * W.SUMER_WEEK
        good = sumer_row("A", "B", 1, "SEA", 10, 20)
        with tempfile.TemporaryDirectory() as d:
            keep, W.SUMER_CACHE = W.SUMER_CACHE, d
            try:
                W.sumer_pull(2026, now=tue, fetch=lambda u: good)
                with self.assertRaises(ValueError):
                    W.sumer_pull(2026, now=tue + 7 * 86400, fetch=lambda u: "<html>error</html>")
                rows, _ = W.sumer_load(2026)
                self.assertEqual(rows["WR"][0]["routes"], 10)
                self.assertTrue(W.sumer_pull(2026, now=tue + 7 * 86400, fetch=lambda u: good))   # the failed try didn't use up the week
            finally:
                W.SUMER_CACHE = keep


class RealRoutes(unittest.TestCase):
    def test_known_answers(self):
        base = dict(season=2026, season_type="REG", posteam="AAA", play_type="pass", two_point_attempt=0, qb_dropback=1)
        pbp = pd.DataFrame([dict(base, week=1)] * 100 + [dict(base, week=2)] * 50 + [dict(base, week=3)] * 40
                           + [dict(base, week=1, qb_dropback=0, play_type="run")] * 30 + [dict(base, week=1, play_type="no_play")] * 5)
        part = pd.DataFrame([dict(week=1, team="AAA", player_id="A", offense_snaps=60),
                             dict(week=2, team="AAA", player_id="A", offense_snaps=9),     # left early: routes still count
                             dict(week=3, team="AAA", player_id="A", offense_snaps=0),     # no snap: not his dropbacks
                             dict(week=1, team="AAA", player_id="B", offense_snaps=60)])
        a = W.real_routes({"A": dict(routes=120, yds=240), "B": dict(routes=40, yds=100), "C": dict(routes=70, yds=70)}, pbp, part, 2026, 8)
        self.assertAlmostEqual(a.loc["A", "route_pct"], 120 / 150)
        self.assertAlmostEqual(a.loc["A", "yprr"], 2.0)
        self.assertTrue(np.isnan(a.loc["B", "yprr"]))                   # under the route floor
        self.assertTrue(np.isnan(a.loc["C", "route_pct"]))              # no snap row


class RoleUsual(unittest.TestCase):
    def row(self, wopr, yprr, ppg, pos="WR", pct=0.8):
        return dict(pos=pos, wopr=wopr, yprr=yprr, ppg=ppg, route_pct=pct)

    def test_exact_line(self):
        rows = [self.row(w / 10, y, round(2 + 10 * (w / 10) + 3 * y, 1)) for w, y in zip(range(1, 13), [1, 2, 1, 3, 2, 2.5, 1, 3, 2, 1.5, 1.2, 2.2])]
        W.role_usual(rows)
        for r in rows:
            self.assertAlmostEqual(r["usual"], r["ppg"], places=1)
            self.assertEqual(r["gap"], round(r["ppg"] - r["usual"], 1))

    def test_off_the_chart_or_too_few_get_none(self):
        rows = [self.row(w / 10, 1 + w / 7 % 1, w + 1.0) for w in range(12)] + [self.row(0.3, 2.0, 5.0, pct=0.1), self.row(None, 2.0, 5.0), self.row(0.3, 2.0, 5.0, pos="TE")]
        W.role_usual(rows)
        self.assertIsNotNone(rows[0]["usual"])
        self.assertTrue(all(r["usual"] is None and r["gap"] is None for r in rows[-3:]))


class CurrentStatus(unittest.TestCase):
    def test_healthy(self):
        self.assertEqual(W.current_status("HOU", ["HOU", None, None]), dict(text="", ir=False, out=False))

    def test_ir_names_the_injury(self):
        self.assertEqual(W.current_status("HOU", ["HOU", "IR", "Toe"]), dict(text="IR (Toe)", ir=True, out=True))

    def test_out_is_not_ir(self):
        self.assertEqual(W.current_status("TEN", ["TEN", "Out", "Shoulder"]), dict(text="Out (Shoulder)", ir=False, out=True))

    def test_questionable_still_plays(self):
        self.assertEqual(W.current_status("GB", ["GB", "Questionable", "Undisclosed"]), dict(text="Questionable", ir=False, out=False))

    def test_new_team_and_hurt(self):
        self.assertEqual(W.current_status("PIT", ["NE", "Out", "Knee"])["text"], "Now NE · Out (Knee)")

    def test_no_team(self):
        self.assertEqual(W.current_status("PIT", [None, None, None]), dict(text="No team", ir=False, out=True))


class RbBoardStatus(unittest.TestCase):
    """The RB board's (status, inj) fields from Sleeper: its IR filter keys on status == "Reserve/IR"."""
    def test_healthy(self):
        self.assertEqual(W.rb_board_status("DET", ["DET", None, None]), ("", ""))

    def test_out_goes_in_the_injury_tag(self):   # Goodson: the roster showed him healthy
        self.assertEqual(W.rb_board_status("DAL", ["DAL", "Out", "Knee"]), ("", "Out (Knee)"))

    def test_ir_is_the_status_the_filter_reads(self):
        self.assertEqual(W.rb_board_status("MIA", ["MIA", "IR", "Knee - ACL"]), ("Reserve/IR", ""))

    def test_undisclosed_body_part_is_dropped(self):
        self.assertEqual(W.rb_board_status("PHI", ["PHI", "Questionable", "Undisclosed"]), ("", "Questionable"))

    def test_new_team(self):   # Kendre Miller: NO in nflverse, DAL on Sleeper
        self.assertEqual(W.rb_board_status("NO", ["DAL", None, None]), ("Now DAL", ""))

    def test_new_team_on_ir_keeps_the_ir_tag(self):
        self.assertEqual(W.rb_board_status("NO", ["DAL", "IR", "Foot"]), ("Now DAL", "IR (Foot)"))

    def test_no_team_drops_the_stale_tag(self):   # Dameon Pierce: cut, Sleeper still lists him Questionable
        self.assertEqual(W.rb_board_status("PHI", [None, "Questionable", "Undisclosed"]), ("Off roster", ""))

    def test_outside_text_cannot_carry_markup(self):
        st, tag = W.rb_board_status("A", ["A", "Out", '</script><img src=x onerror="a()">'])
        self.assertNotIn("<", tag)
        self.assertNotIn('"', tag)

    def test_team_code_cannot_carry_markup(self):
        st, tag = W.rb_board_status("A", ['<img src=x onerror="a()">', None, None])
        self.assertNotIn("<", st)
        self.assertNotIn('"', st)

    def test_apostrophe_kept(self):   # AJ Dillon
        self.assertEqual(W.rb_board_status("CAR", ["CAR", "Out", "Coach's Decision"]), ("", "Out (Coach's Decision)"))

    def test_codes_spelled_out(self):
        self.assertEqual(W.rb_board_status("A", ["A", "Sus", None]), ("", "Suspended"))
        self.assertEqual(W.rb_board_status("A", ["A", "PUP", "Knee"]), ("Reserve/IR", ""))


class CurrentStatusText(unittest.TestCase):
    def test_outside_text_cannot_carry_markup(self):
        s = W.current_status("A", ["A", "Out", '</script><img src=x onerror="a()">'])["text"]
        self.assertNotIn("<", s)
        self.assertNotIn('"', s)


def hr_page(rows, season=2026):
    return f'<html><script id="routes-data" type="application/json">{json.dumps(dict(season=season, weeks=[1], players=rows))}</script></html>'


def hr_row(player="Al Bo", team="AAA", position="WR", week=1, routes=30, targets=5):
    return dict(player=player, team=team, position=position, week=week, routes=routes, targets=targets, slot_rate=20, headshot="x")


class HeatRadarParse(unittest.TestCase):
    def test_keeps_wr_te_rb_and_the_needed_fields(self):
        rows = W.heatradar_parse(hr_page([hr_row(player=f"P{i}") for i in range(50)] + [hr_row(position="TE"), hr_row(position="RB"), hr_row(position="QB")]), 2026)
        self.assertEqual(len(rows), 52)
        self.assertEqual(sorted(rows[0]), sorted(W.HEATRADAR_KEEP))
        self.assertEqual({r["position"] for r in rows}, {"WR", "TE", "RB"})

    def test_bad_pages_raise(self):
        good = [hr_row(player=f"P{i}") for i in range(60)]
        rb_only = [hr_row(player=f"P{i}", position="RB") for i in range(60)]   # RB rows alone are not a good page
        for page in ("<html></html>", hr_page(good, season=2025), hr_page(good[:10]), hr_page(good + [hr_row(routes=None)]), hr_page(rb_only)):
            with self.assertRaises(ValueError):
                W.heatradar_parse(page, 2026)


class HeatRadarPull(unittest.TestCase):
    def setUp(self):
        self.was = W.HEATRADAR_CACHE
        W.HEATRADAR_CACHE = tempfile.mkdtemp()
        self.calls = 0

    def tearDown(self):
        W.HEATRADAR_CACHE = self.was

    def page(self):
        self.calls += 1
        return hr_page([hr_row(player=f"P{i}") for i in range(60)])

    def test_once_per_nfl_week(self):
        tue = W.SUMER_WEEK_START + 1000 * W.SUMER_WEEK + 100
        self.assertTrue(W.heatradar_pull(2026, now=tue, fetch=self.page))
        self.assertFalse(W.heatradar_pull(2026, now=tue + 6 * 86400, fetch=self.page))
        self.assertEqual(self.calls, 1)
        self.assertTrue(W.heatradar_pull(2026, now=tue + W.SUMER_WEEK, fetch=self.page))
        self.assertEqual(self.calls, 2)

    def test_a_pull_from_before_rb_rows_is_pulled_again_once(self):
        tue = W.SUMER_WEEK_START + 1000 * W.SUMER_WEEK + 100
        with open(os.path.join(W.HEATRADAR_CACHE, "pulled.json"), "w", encoding="utf-8") as f:
            json.dump({"season": 2026, "at": tue}, f)                       # the old stamp: no positions, WR and TE only
        self.assertTrue(W.heatradar_pull(2026, now=tue + 3600, fetch=self.page))
        self.assertFalse(W.heatradar_pull(2026, now=tue + 7200, fetch=self.page))
        self.assertEqual(self.calls, 1)
        with open(os.path.join(W.HEATRADAR_CACHE, "pulled.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["pos"], ["RB", "TE", "WR"])

    def test_a_bad_page_keeps_the_last_pull(self):
        tue = W.SUMER_WEEK_START + 1000 * W.SUMER_WEEK + 100
        W.heatradar_pull(2026, now=tue, fetch=self.page)
        with self.assertRaises(ValueError):
            W.heatradar_pull(2026, now=tue + W.SUMER_WEEK, fetch=lambda: "<html></html>")
        rows, at = W.heatradar_load(2026)
        self.assertEqual((len(rows), at), (60, tue))

    def test_an_unreadable_pull_is_no_pull(self):
        W.heatradar_pull(2026, now=1000, fetch=self.page)
        with open(os.path.join(W.HEATRADAR_CACHE, "rows.json"), "w", encoding="utf-8") as f:
            f.write("{cut sho")
        self.assertEqual(W.heatradar_load(2026), (None, None))

    def test_no_pull_and_another_season(self):
        self.assertEqual(W.heatradar_load(2026), (None, None))
        W.heatradar_pull(2025, now=1000, fetch=lambda: hr_page([hr_row(player=f"P{i}") for i in range(60)], season=2025))
        self.assertEqual(W.heatradar_load(2026), (None, None))


class HeatRadarMatch(unittest.TestCase):
    roster = [dict(gsis_id="a", team="AAA", full_name="Al Bo"), dict(gsis_id="a", team="BBB", full_name="Al Bo"), dict(gsis_id="c", team="WAS", full_name="Chig Okonkwo"),
              dict(gsis_id="d", team="DDD", full_name="D.K. Lee Jr."), dict(gsis_id="s1", team="AAA", full_name="Sam Roe"), dict(gsis_id="s2", team="BBB", full_name="Sam Roe"),
              dict(gsis_id="r1", team="EEE", full_name="Ty Fox"), dict(gsis_id="r2", team="EEE", full_name="Bo Fox")]
    db = {(t, w): 40 for t in ("AAA", "BBB", "WAS", "XXX", "EEE") for w in range(1, 10)}

    def match(self, rows, targets, **k):
        return W.heatradar_match(rows, self.roster, targets, self.db, 8, **k)

    def test_route_percent_is_routes_over_dropbacks(self):
        out, rep = self.match([hr_row(), hr_row(week=2, team="BBB", routes=21), hr_row(player="DK Lee", team="XXX", routes=40, week=3)], {("a", 1): 5, ("a", 2): 5, ("d", 3): 5})
        self.assertEqual(out, dict(a={1: 75, 2: 52}, d={3: 100}))
        self.assertEqual(rep["routes"], dict(a={1: 30, 2: 21}, d={3: 40}))   # the route counts behind the percents
        self.assertEqual((rep["players"], rep["rows"], rep["agree"], rep["through"]), (2, 3, 1.0, 3))

    def test_split_totals_kept_when_their_targets_add_up(self):
        rows = [hr_row(week=w, routes=22 / 3, targets=5 / 3) for w in (1, 2, 3)] + [hr_row(week=4, routes=9, targets=2)]
        out, rep = self.match(rows, {("a", 1): 0, ("a", 2): 1, ("a", 3): 4, ("a", 4): 2})
        self.assertEqual(rep["routes"], dict(a={4: 9}))                       # week by week: only the real game
        self.assertAlmostEqual(sum(rep["split_routes"]["a"].values()), 22)    # the three split rows are a real 22-route total
        self.assertEqual(sorted(rep["split_routes"]["a"]), [1, 2, 3])
        _, off = self.match(rows, {("a", 1): 0, ("a", 2): 1, ("a", 3): 1, ("a", 4): 2})   # 5 split targets against 2: not his total
        self.assertEqual(off["split_routes"], {})

    def test_capped_at_100_and_no_dropbacks_named(self):
        db = {("AAA", 1): 5}
        out, rep = W.heatradar_match([hr_row(routes=6), hr_row(week=2, routes=7)], self.roster, {("a", 1): 5, ("a", 2): 5}, db, 8)
        self.assertEqual(out, dict(a={1: 100}))
        self.assertEqual(rep["no_dropbacks"], ["AAA week 2"])

    def test_shared_name_needs_the_team(self):
        out, rep = self.match([hr_row(player="Sam Roe", team="BBB"), hr_row(player="Sam Roe", team="ZZZ", routes=11)], {("s2", 1): 5})
        self.assertEqual(out, dict(s2={1: 75}))
        self.assertEqual(rep["unmatched"], ["Sam Roe ZZZ"])

    def test_nickname_joins_on_last_name_and_team_when_only_one(self):
        out, rep = self.match([hr_row(player="Chigoziem Okonkwo", team="WAS"), hr_row(player="Tyrone Fox", team="EEE", routes=11)], {("c", 1): 5})
        self.assertEqual(out, dict(c={1: 75}))
        self.assertEqual(rep["unmatched"], ["Tyrone Fox EEE"])

    def test_weeks_past_the_cutoff_stay_out(self):
        self.assertEqual(self.match([hr_row(week=9)], {("a", 9): 5})[0], {})

    def test_far_off_targets_are_dropped_and_near_ones_count(self):
        out, rep = self.match([hr_row(targets=9), hr_row(week=2, targets=7, routes=31), hr_row(week=3, targets=5, routes=32)], {("a", 1): 5, ("a", 2): 5, ("a", 3): 5})
        self.assertEqual(out, dict(a={2: 78, 3: 80}))
        self.assertEqual(len(rep["off"]), 1)
        self.assertEqual(rep["agree"], 0.5)

    def test_spread_rows_are_left_off_and_counted(self):
        rows = [hr_row(week=1, routes=17 + 2 / 3, targets=3), hr_row(week=2, routes=17 + 2 / 3, targets=3), hr_row(week=3, routes=17 + 2 / 3, targets=3), hr_row(week=4, routes=20, targets=2)]
        out, rep = self.match(rows, {("a", 1): 0, ("a", 2): 8, ("a", 3): 1, ("a", 4): 2})
        self.assertEqual(out, dict(a={4: 50}))
        self.assertEqual(rep["spread"], {1: 1, 2: 1, 3: 1})

    def test_two_real_games_with_the_same_numbers_stay(self):
        rows = [hr_row(week=5, routes=31, targets=6), hr_row(week=6, routes=31, targets=6)]
        self.assertEqual(self.match(rows, {("a", 5): 6, ("a", 6): 6})[0], dict(a={5: 78, 6: 78}))
        self.assertEqual(self.match(rows, {("a", 5): 6, ("a", 6): 4})[0], {})

    def test_with_routes(self):
        w = [[1, 2, 30, 0, 80, 0], [2, 3, 30, 0, 90, 1]]
        self.assertEqual(W.with_routes(w, "a", dict(a={2: 95})), [[1, 2, 30, 0, 80, 0, None], [2, 3, 30, 0, 90, 1, 95]])
        self.assertEqual(W.with_routes(w, "z", {})[0][6], None)


class HeatRadarSpread(unittest.TestCase):
    def test_whole_number_split_is_caught(self):
        rows = [hr_row(week=w, routes=16, targets=2) for w in (1, 2, 3)] + [hr_row(week=4, routes=30, targets=6)]
        self.assertEqual({k[2] for k in W.heatradar_spread(rows)}, {1, 2, 3})

    def test_fraction_alone_is_caught(self):
        self.assertEqual(W.heatradar_spread([hr_row(week=1, routes=16.5, targets=2), hr_row(week=2, routes=30, targets=2)]), {("Al Bo", "AAA", 1)})
        self.assertEqual(W.heatradar_spread([hr_row(week=1, routes=16, targets=0.5)]), {("Al Bo", "AAA", 1)})

    def test_real_weeks_and_other_players_pass(self):
        rows = [hr_row(week=1, routes=30, targets=5), hr_row(week=2, routes=31, targets=5), hr_row(player="Cy Doe", week=2, routes=31, targets=5), hr_row(player="Cy Doe", team="BBB", week=3, routes=31, targets=5)]
        self.assertEqual(W.heatradar_spread(rows), set())


class SleeperPull(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "s.json")

    def test_keeps_positions_and_maps_teams(self):
        raw = {str(i): dict(position="WR", team="LAR", injury_status="IR", injury_body_part="Toe") for i in range(600)}
        raw["k"] = dict(position="K", team="LAR")
        self.assertEqual(W.sleeper_pull(self.path, now=5, fetch=lambda: json.dumps(raw)), 600)
        s = W.sleeper_load(self.path)
        self.assertEqual(s["at"], 5)
        self.assertEqual(s["rows"]["3"], ["LA", "IR", "Toe"])
        self.assertNotIn("k", s["rows"])

    def test_an_empty_list_keeps_the_last_file(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write('{"at": 1, "rows": {"a": ["X", null, null]}}')
        with self.assertRaises(ValueError):
            W.sleeper_pull(self.path, fetch=lambda: "{}")
        self.assertEqual(W.sleeper_load(self.path)["at"], 1)

    def test_no_file(self):
        self.assertIsNone(W.sleeper_load(self.path))


class TeamEnv(unittest.TestCase):
    def play(self, week, kind, qb=None, team="AAA", **k):
        d = dict(season=2026, week=week, season_type="REG", posteam=team, play_type=kind, two_point_attempt=0,
                 qb_dropback=1 if kind == "pass" else 0, passer_id=qb, pass_oe=10.0 if kind == "pass" else -10.0)
        d.update(k)
        return d

    def setUp(self):
        P = self.play
        rows = ([P(1, "pass", "q1")] * 3 + [P(1, "run")]
                + [P(2, "pass", "q1")] * 2 + [P(2, "run")] * 2
                + [P(3, "pass", "q2")] * 4 + [P(3, "pass", "q1")] + [P(3, "run")]
                + [P(3, "pass", "q2", two_point_attempt=1), P(3, "no_play", "q2"), P(4, "pass", "q1"), P(3, "pass", "q9", season_type="POST")])
        self.pbp = pd.DataFrame(rows)
        self.t = pd.DataFrame([dict(team="AAA", week=w) for w, n in ((1, 3), (2, 2), (3, 4)) for _ in range(n)])

    def test_season_and_current_quarterback(self):
        e = W.team_env(self.pbp, 2026, 3, self.t)["AAA"]
        self.assertEqual((e["games"], e["qb_id"], e["qb_games"], e["qb_weeks"]), (3, "q2", 1, [3]))
        self.assertEqual(e["qbs"], [[1, "q1"], [2, "q1"], [3, "q2"]])
        self.assertEqual((e["db_pg"], e["plays_pg"], e["tgt_pg"], e["proe"]), (3.3, 4.7, 3.0, 4.3))     # 10 dropbacks, 14 plays, 60 / 14
        self.assertEqual((e["db_pg_qb"], e["plays_pg_qb"], e["tgt_pg_qb"], e["proe_qb"]), (5.0, 6.0, 4.0, 6.7))

    def test_same_quarterback_every_game(self):
        e = W.team_env(self.pbp, 2026, 2, self.t)["AAA"]                            # the cutoff stops before the change
        self.assertEqual((e["games"], e["qb_id"], e["qb_games"]), (2, "q1", 2))
        self.assertEqual((e["db_pg"], e["db_pg_qb"], e["proe"], e["proe_qb"]), (2.5, 2.5, 2.5, 2.5))

    def test_tie_goes_to_the_lower_id_and_no_dropback_is_no_quarterback(self):
        P = self.play
        pbp = pd.DataFrame([P(1, "pass", "qb"), P(1, "pass", "qa"), P(1, "run", team="BBB")])
        out = W.team_env(pbp, 2026, 1, self.t)
        self.assertEqual(out["AAA"]["qb_id"], "qa")
        self.assertEqual((out["BBB"]["qb_id"], out["BBB"]["qb_games"], out["BBB"]["db_pg_qb"], out["BBB"]["tgt_pg"]), (None, 0, None, 0.0))


class TeamGrid(unittest.TestCase):
    def stacks(self):
        t = pd.DataFrame(dict(team="A", week=[1] * 8 + [2] * 8 + [3] * 8, player_id=["a"] * 5 + ["b"] * 2 + ["c"] + ["a"] * 5 + ["b"] * 3 + ["b"] * 6 + ["c"] * 2, air=0.0))
        part = pd.DataFrame(dict(team="A", week=[1, 1, 1, 2, 2, 2, 3, 3], player_id=["a", "b", "c", "a", "b", "c", "b", "c"], offense_snaps=50, offense_pct=[0.9, 0.9, 0.5, 0.9, 0.9, 0.1, 0.9, 0.9]))
        return W.team_stacks(t, part, dict(a="WR", b="WR", c="TE"), dict(a="Al", b="Bo", c="Cy"), grid_min=3)["A"]

    def test_rows_and_cells(self):
        s = self.stacks()
        self.assertEqual(s["weeks"], [1, 2, 3])
        self.assertEqual([g["id"] for g in s["grid"]], ["b", "a", "c"])
        a = next(g for g in s["grid"] if g["id"] == "a")
        self.assertEqual(a["cells"], [[0.625, "full"], [0.625, "full"], [0.0, "out"]])
        c = next(g for g in s["grid"] if g["id"] == "c")
        self.assertEqual(c["cells"][1], [0.0, "limited"])

    def test_floor_drops_a_small_role(self):
        t = pd.DataFrame(dict(team="A", week=1, player_id=["a"] * 6 + ["z"], air=0.0))
        part = pd.DataFrame(dict(team="A", week=[1, 1], player_id=["a", "z"], offense_snaps=50, offense_pct=0.9))
        self.assertEqual([g["id"] for g in W.team_stacks(t, part, dict(a="WR", z="WR"), dict(a="Al", z="Zed"))["A"]["grid"]], ["a"])

    def test_a_fresh_riser_gets_a_row(self):
        t = pd.DataFrame(dict(team="A", week=[1] * 6 + [2] * 6, player_id=["a"] * 6 + ["a"] * 4 + ["n"] * 2, air=0.0))
        part = pd.DataFrame(dict(team="A", week=[1, 2, 2], player_id=["a", "a", "n"], offense_snaps=50, offense_pct=0.9))
        self.assertEqual([g["id"] for g in W.team_stacks(t, part, dict(a="WR", n="WR"), dict(a="Al", n="Ned"))["A"]["grid"]], ["a", "n"])

    def test_key_shares(self):
        k = self.stacks()["key"]
        self.assertEqual(k[0]["id"], "b")
        self.assertAlmostEqual(k[0]["share"], 11 / 24, places=3)


def stack_of(states, tg, tt=10):
    """One team_stacks entry from {player: "ffoof"} states (f full, l limited, o out) and {player: targets by week}."""
    n = len(next(iter(states.values())))
    word = dict(f="full", l="limited", o="out")
    return dict(weeks=list(range(1, n + 1)), games=[dict(week=w, team_targets=tt) for w in range(1, n + 1)],
                grid=[dict(id=p, name=p.upper() + " WR", cells=[[tg[p][i] / tt, word[c]] for i, c in enumerate(st)], tg=tg[p]) for p, st in states.items()])


class Returning(unittest.TestCase):
    def one(self, states, tg=None, here=True, hurt=()):
        tg = tg or [3 if c == "f" else 0 for c in states]
        return W.returning(stack_of(dict(a=states), dict(a=tg)), dict(a=here), set(hurt))

    def test_back_after_missing_games(self):
        r = self.one("fffoof")[0]
        self.assertEqual((r["state"], r["since"], r["missed"], r["played"], r["kinds"]), ("back", 6, [4, 5], [1, 2, 3, 6], ["out", "out"]))
        self.assertEqual((r["share"], r["recent"], r["missed_after"]), (0.3, True, [4, 5]))

    def test_new_has_no_full_game_before_his_last_missed_week(self):
        r = self.one("oolfff")[0]
        self.assertEqual((r["state"], r["since"], r["kinds"], r["missed_after"]), ("new", 4, ["out", "out", "limited"], []))
        r = self.one("oofffoof")[0]                                    # weeks before his first full game are not an absence
        self.assertEqual((r["state"], r["missed"], r["missed_after"]), ("back", [1, 2, 6, 7], [6, 7]))

    def test_an_old_return_is_not_recent(self):
        r = self.one("foofffff")[0]
        self.assertEqual((r["state"], r["since"], r["recent"]), ("back", 4, False))
        self.assertTrue(self.one("foooofff")[0]["recent"])   # his run started in the team's third-last game

    def test_due_needs_the_injury_listing(self):
        self.assertEqual(self.one("ffffoo"), [])                       # sat out with no listing: a lost role or a rest
        r = self.one("ffffoo", hurt=["a"])[0]
        self.assertEqual((r["state"], r["since"], r["recent"]), ("due", None, True))
        self.assertEqual(self.one("fffflo", hurt=["a"])[0]["kinds"], ["limited", "out"])

    def test_who_is_left_out(self):
        self.assertEqual(self.one("fffoof", here=False), [])           # out now, or on another team
        self.assertEqual(W.returning(stack_of(dict(a="fffoof"), dict(a=[3, 3, 3, 0, 0, 3])), {}), [])   # no status for him
        self.assertEqual(self.one("ooooff"), [])                       # two full games: a fill-in
        self.assertEqual(self.one("ffffof"), [])                       # one missed game
        self.assertEqual(self.one("fffoof", tg=[1, 1, 1, 0, 0, 2]), [])   # 5 of 40 targets in his full games: under 15%
        self.assertEqual(self.one("ffffff"), [])

    def test_share_counts_only_his_full_games_and_the_biggest_comes_first(self):
        s = stack_of(dict(a="fffoolf", b="foofff"+"f"), dict(a=[2, 2, 2, 0, 0, 9, 2], b=[5, 0, 0, 5, 5, 5, 5]))
        out = W.returning(s, dict(a=True, b=True))
        self.assertEqual([(r["id"], r["share"]) for r in out], [("b", 0.5), ("a", 0.2)])   # a's 9 targets came in a limited game

    def test_team_stacks_grid_carries_targets(self):
        t = pd.DataFrame(dict(team="A", week=[1] * 4 + [2] * 4, player_id=["a"] * 3 + ["b"] + ["b"] * 4, air=0.0))
        part = pd.DataFrame(dict(team="A", week=[1, 1, 2], player_id=["a", "b", "b"], offense_snaps=50, offense_pct=0.9))
        g = {x["id"]: x for x in W.team_stacks(t, part, dict(a="WR", b="WR"), dict(a="Al", b="Bo"), grid_min=1)["A"]["grid"]}
        self.assertEqual((g["a"]["tg"], g["b"]["tg"]), ([3, 0], [1, 4]))


class WithWithout(unittest.TestCase):
    def setUp(self):
        # team A, four weeks, 10 targets a week. m plays weeks 1 and 2 only; b's targets double without him.
        tg = {1: dict(m=5, b=2, c=3), 2: dict(m=5, b=2, c=3), 3: dict(b=4, c=6), 4: dict(b=4, c=6)}
        self.t = pd.DataFrame([dict(team="A", week=w, player_id=p, air=10.0) for w, d in tg.items() for p, n in d.items() for _ in range(n)]
                              + [dict(team="Z", week=1, player_id="z", air=10.0)])
        self.part = pd.DataFrame([dict(team="A", week=w, player_id=p, offense_snaps=50) for w in (1, 2, 3, 4) for p in ("b", "c")]
                                 + [dict(team="A", week=w, player_id="m", offense_snaps=50) for w in (1, 2)])
        self.mate = dict(id="m", name="M WR", state="back", since=None, played=[1, 2], missed=[3, 4], missed_after=[3, 4], recent=True)

    def test_each_side_is_shares_over_its_weeks(self):
        ww = W.with_without(self.t, self.part, None, frozenset(), "A", self.mate)
        b = ww["b"]
        self.assertEqual((b["share_with"], b["share_without"], b["n_with"], b["n_without"], b["tpg_with"], b["tpg_without"]), (0.2, 0.4, 2, 2, 2.0, 4.0))
        self.assertEqual((b["wopr_with"], b["wopr_without"]), (0.44, 0.88))   # air share = target share here: 2.2 x share
        self.assertEqual((ww["m"]["n_with"], ww["m"]["n_without"], ww["m"]["wopr_without"]), (2, 0, None))
        self.assertEqual((b["share_team"], b["wopr_team"], b["n_team"], b["tpg_team"]), (0.3, 0.66, 4, 3.0))   # all four of the team's games
        self.assertNotIn("z", ww)

    def test_a_game_he_left_early_stays_out(self):
        ww = W.with_without(self.t, self.part, None, frozenset({("A", 3, "b")}), "A", self.mate)
        self.assertEqual((ww["b"]["n_without"], ww["b"]["share_without"]), (1, 0.4))

    def test_a_game_the_returning_player_left_early_is_on_neither_side(self):
        ww = W.with_without(self.t, self.part, None, frozenset({("A", 2, "m"), ("Z", 1, "m"), ("A", 1, "c")}), "A", self.mate)
        self.assertEqual((ww["b"]["n_with"], ww["b"]["n_without"], ww["b"]["n_team"]), (1, 2, 4))
        self.assertEqual(ww["c"]["n_with"], 0)                         # c left week 1 early himself, and week 2 is off the with side

    def test_back_fields(self):
        ww = W.with_without(self.t, self.part, None, frozenset(), "A", self.mate)["b"]
        f = W.back_fields(0.88, [2, 3, 4], self.mate, ww)              # the base is his WOPR in this team's games: 0.66
        self.assertEqual((f["over"], f["over_l3"], f["top"], f["l3_without"], f["flag"]), (0.22, 0.44, 0.44, 2, True))
        self.assertEqual((f["id"], f["state"], f["wopr_with"], f["n_without"], f["missed_after"]), ("m", "back", 0.44, 2, [3, 4]))
        f = W.back_fields(0.88, [1, 2], self.mate, dict(ww, wopr_team=0.5))   # his last three have no game without the teammate
        self.assertEqual((f["over"], f["over_l3"], f["top"], f["flag"]), (0.06, None, 0.06, False))
        self.assertFalse(W.back_fields(0.88, [2, 3, 4], dict(self.mate, recent=False), ww)["flag"])   # an old return
        self.assertTrue(W.back_fields(None, [], self.mate, dict(ww, wopr_team=0.54))["flag"])          # exactly the cutoff
        f = W.back_fields(None, [], self.mate, dict(ww, wopr_team=0.5))   # changed teams: last-3 blanked by the caller, the base is this team only
        self.assertEqual((f["over"], f["over_l3"], f["flag"]), (0.06, None, False))

    def test_back_fields_blank_without_two_games_on_each_side(self):
        thin = dict(W.WW_BLANK, wopr_with=0.2, n_with=1, wopr_without=0.9, n_without=5, wopr_team=0.9, n_team=6)
        for ww in (None, thin, dict(thin, n_with=2, n_without=1), dict(thin, n_with=2, wopr_with=None), dict(thin, n_with=2, wopr_without=None)):
            f = W.back_fields(0.9, [3, 4], self.mate, ww)
            self.assertEqual((f["over"], f["over_l3"], f["top"], f["flag"]), (None, None, None, False))
        self.assertEqual(W.back_fields(None, [], self.mate, dict(thin, n_with=2, wopr_team=None))["top"], None)   # no WOPR on this team
        self.assertEqual(W.back_fields(None, [], self.mate, dict(thin, n_with=2))["top"], 0.7)


class RouteAvg(unittest.TestCase):
    def test_pooled_over_players_at_the_floor(self):
        ry = pd.DataFrame([dict(pos="WR", yds=300.0, routes=100.0), dict(pos="WR", yds=100.0, routes=100.0),
                           dict(pos="WR", yds=99.0, routes=99.0), dict(pos="TE", yds=50.0, routes=60.0)])
        self.assertEqual(W.route_avg(ry, ("WR", "TE")), {"WR": 2.0, "TE": None})   # 400 / 200; no TE at 100+ yet


class LeadRef(unittest.TestCase):
    def test_average_of_each_teams_lead(self):
        sh = pd.DataFrame(dict(player_id=["a", "b", "c", "d", "e"], team=["AAA", "AAA", "BBB", "BBB", "CCC"],
                               pos=["TE", "TE", "TE", "WR", "TE"], targets=[30, 10, 20, 50, 20],
                               tgt_share=[0.20, 0.06, 0.12, 0.30, 0.13], wopr=[0.40, 0.10, 0.22, 0.60, 0.30]))
        r = W.lead_ref(sh, "TE")     # leads: a (AAA), c (BBB; the WR d is not a TE), e (CCC)
        self.assertEqual(r["teams"], 3)
        self.assertAlmostEqual(r["share"], 0.15)                       # (0.20 + 0.12 + 0.13) / 3
        self.assertAlmostEqual(r["wopr"], 0.30)                        # 0.3067 -> nearest 0.05


class EarlyExit(unittest.TestCase):
    def test_rice_week4_is_not_a_zero_share_game(self):
        t, part = rice()
        ex = S.early_exits(part, hurt={("KC", 4, "R")})                    # Out (hamstring) for KC's next game
        self.assertEqual(ex, {("KC", 4, "R")})
        s = W.shares(t, part, exits=ex).set_index("player_id").loc["R"]
        self.assertAlmostEqual(s["tgt_share"], 17 / 91)                  # 18.7%, weeks 1-3 only
        self.assertEqual((s["games"], s["games_full"], s["targets"]), (4, 3, 17))   # counts keep every game
        self.assertAlmostEqual(s["tpg"], 17 / 3)
        self.assertAlmostEqual(W.shares(t, part).set_index("player_id").loc["R", "tgt_share"], 17 / 118)   # old rule
        r = W.share_trend(t, part, exits=ex).set_index("player_id").loc["R"]
        self.assertEqual(r["weekly"][-1], [4, 0, 27, 1, 10])             # kept on the chart, flagged
        l3 = W.shares(t, part, exits=ex, last_n=3).set_index("player_id").loc["R"]
        self.assertAlmostEqual(l3["tgt_share"], 17 / 91)                 # last 3 FULL games = weeks 1-3
        self.assertEqual(W.last_full_weeks(r["weekly"], 3), r["weekly"][:3])


class FPOE(unittest.TestCase):
    def test_rec_fpoe(self):
        cols = dict(rec_yards_gained=30, rec_yards_gained_exp=20.0, receptions=3, receptions_exp=2.0,
                    rec_touchdown=1, rec_touchdown_exp=0.5, rec_attempt=4)
        d = pd.DataFrame([dict(season="2030", week=1, player_id="A", **cols),
                          dict(season="2029", week=5, player_id="A", rec_yards_gained=0, rec_yards_gained_exp=10.0,
                               receptions=0, receptions_exp=1.0, rec_touchdown=0, rec_touchdown_exp=0.0, rec_attempt=2),
                          dict(season="2030", week=9, player_id="A", **cols)])   # after cutoff
        f = W.rec_fpoe(d, 2030, 5).loc["A"]
        self.assertAlmostEqual(f["fpoe_nt"], (1.0 + 0.5) / 4)
        self.assertAlmostEqual(f["fpoe"], (1.5 + 3.0) / 4)
        self.assertTrue(np.isnan(f["fpoe_career_nt"]))                     # 6 career targets < 50
        self.assertAlmostEqual(W.rec_fpoe(d, 2030, 5, career_min=1).loc["A", "fpoe_career_nt"], (1.5 + (-1.0 - 0.5)) / 6)
        self.assertEqual(f["career_targets"], 6)


def sched_game(week, home, away, played=True, season=2026, game_type="REG"):
    return dict(season=season, game_type=game_type, week=week, home_team=home, away_team=away, result=3.0 if played else np.nan)


def stat_row(team, week, position, std, ppr, season=2026, season_type="REG"):
    return dict(season=season, week=week, season_type=season_type, team=team, position=position, fantasy_points=std, fantasy_points_ppr=ppr)


class ScheduleAhead(unittest.TestCase):
    """Three teams. Receiver points: wk1 A 20, B 10; wk2 A 30, C 12; wk3 B 14, C 6. Each offense's usual = its other game."""
    def setUp(self):
        self.sched = pd.DataFrame([sched_game(1, "A", "B"), sched_game(2, "C", "A"), sched_game(3, "B", "C"),
                                   sched_game(4, "A", "B", played=False), sched_game(15, "A", "C", played=False),
                                   sched_game(16, "B", "A", played=False), sched_game(17, "C", "B", played=False),
                                   sched_game(18, "A", "B", played=False), sched_game(16, "A", "C", played=False, game_type="POST")])
        self.stats = pd.DataFrame([stat_row("A", 1, "WR", 10, 14), stat_row("A", 1, "WR", 6, 10),   # two receivers: 12 + 8
                                   stat_row("B", 1, "WR", 8, 12), stat_row("B", 1, "QB", 30, 30),
                                   stat_row("A", 2, "WR", 28, 32), stat_row("C", 2, "WR", 10, 14),
                                   stat_row("B", 3, "WR", 12, 16), stat_row("C", 3, "WR", 5, 7), stat_row("C", 3, "TE", 3, 5),
                                   stat_row("A", 3, "WR", 99, 99, season_type="POST"), stat_row("A", 1, "WR", 50, 50, season=2025)])
        self.g, self.missing = W.pos_points(self.stats, self.sched, 2026, 3, positions=("WR", "TE"))

    def pts(self, team, week, pos):
        x = self.g[(self.g["team"] == team) & (self.g["week"] == week) & (self.g["pos"] == pos)]
        self.assertEqual(len(x), 1)
        return float(x["pts"].iloc[0]), x["opp"].iloc[0]

    def test_points_by_team_game_and_position(self):
        self.assertEqual((len(self.g), self.missing), (12, []))                 # 3 games x 2 teams x 2 positions
        self.assertEqual(self.pts("A", 1, "WR"), (20.0, "B"))                   # half-PPR, two players added up
        self.assertEqual(self.pts("B", 1, "WR"), (10.0, "A"))                   # the quarterback's points are not a receiver's
        self.assertEqual(self.pts("A", 2, "WR"), (30.0, "C"))                   # the other season and the playoff row are not counted
        self.assertEqual(self.pts("C", 3, "TE"), (4.0, "B"))
        self.assertEqual(self.pts("B", 3, "TE"), (0.0, "C"))                    # no tight end touched the ball: a real 0

    def test_only_games_played_through_the_cutoff(self):
        g, missing = W.pos_points(self.stats, self.sched, 2026, 2, positions=("WR",))
        self.assertEqual((sorted(set(g["week"])), len(g), missing), ([1, 2], 4, []))
        g, missing = W.pos_points(self.stats, self.sched, 2026, 4, positions=("WR",))   # week 4 has no result yet
        self.assertEqual((sorted(set(g["week"])), missing), ([1, 2, 3], []))

    def test_a_game_with_no_stat_rows_is_left_out_not_zero(self):
        g, missing = W.pos_points(self.stats[~((self.stats["team"] == "C") & (self.stats["week"] == 3))], self.sched, 2026, 3, positions=("WR",))
        self.assertEqual(missing, [("C", 3)])
        self.assertEqual(len(g[(g["team"] == "C") & (g["week"] == 3)]), 0)
        self.assertEqual(len(g[(g["team"] == "B") & (g["week"] == 3)]), 1)      # the other side of that game stays

    def test_defense_number_is_points_allowed_over_the_offenses_usual(self):
        d = W.def_vs_pos(self.g, min_games=2)
        self.assertEqual(d["A", "WR"], dict(n=2, allowed_pg=11.0, usual_pg=10.0, over=0.1))        # allowed 10 + 12 against usuals 14 + 6
        self.assertEqual(d["B", "WR"], dict(n=2, allowed_pg=13.0, usual_pg=21.0, over=-0.381))     # 20 + 6 against 30 + 12
        self.assertEqual(d["C", "WR"], dict(n=2, allowed_pg=22.0, usual_pg=15.0, over=0.467))      # 30 + 14 against 20 + 10
        self.assertEqual(d["B", "TE"]["over"], None)                            # the offenses' usual adds up to nothing (A and C: 0 in their other games)
        self.assertEqual(d["A", "TE"]["over"], -1.0)                            # allowed 0 where C's tight ends usually score 4

    def test_too_few_games_gives_no_number(self):
        d = W.def_vs_pos(self.g, min_games=3)
        self.assertEqual((d["A", "WR"]["n"], d["A", "WR"]["over"], d["A", "WR"]["allowed_pg"]), (2, None, 11.0))
        one = self.g[self.g["week"] == 1]                                       # every offense has one game: no usual, so no rows
        self.assertEqual(W.def_vs_pos(one, min_games=1), {})

    def test_schedule_ahead_and_playoff_average(self):
        d = W.def_vs_pos(self.g, min_games=2)
        s = W.sched_ahead(self.sched, 2026, 3, d, positions=("WR", "TE"))
        self.assertEqual(s["A"]["games"], [dict(week=4, opp="B", home=True, playoff=False), dict(week=15, opp="C", home=True, playoff=True),
                                           dict(week=16, opp="B", home=False, playoff=True)])   # no week 18, no playoff-round game, no bye row for 17
        self.assertEqual(s["A"]["WR"], dict(over=[-0.381, 0.467, -0.381], avg=0.043, rank=2, tier="neutral"))   # the average is weeks 15-17 only
        self.assertEqual(s["B"]["WR"], dict(over=[0.1, 0.1, 0.467], avg=0.284, rank=1, tier="neutral"))   # a quarter of three teams rounds down to none
        self.assertEqual(s["C"]["WR"], dict(over=[0.1, -0.381], avg=-0.141, rank=3, tier="neutral"))   # (0.1 - 0.381) / 2 = -0.1405, stored just below it
        self.assertEqual((s["A"]["TE"]["over"], s["A"]["TE"]["avg"], s["A"]["TE"]["rank"], s["A"]["TE"]["tier"]),
                         ([None, d["C", "TE"]["over"], None], None, None, None))   # a defense with no number: no average, no rank, no tier

    def test_tiers_are_the_two_ends_of_the_ranking(self):
        d = W.def_vs_pos(self.g, min_games=2)
        tiers = lambda share: {t: v["WR"]["tier"] for t, v in W.sched_ahead(self.sched, 2026, 3, d, positions=("WR",), tier_share=share).items()}
        self.assertEqual(tiers(0.34), dict(B="soft", A="neutral", C="hard"))    # one of three at each end
        self.assertEqual(tiers(0.9), dict(B="soft", A="neutral", C="hard"))     # capped at half: the ends never overlap
        self.assertEqual(tiers(0), dict(B="neutral", A="neutral", C="neutral"))
        teams = [f"T{i:02d}" for i in range(32)]                                # 32 teams, each playing one playoff-week game
        sched = pd.DataFrame([sched_game(15, a, b, played=False) for a, b in zip(teams[::2], teams[1::2])])
        s = W.sched_ahead(sched, 2026, 11, {(t, "WR"): dict(over=i / 100) for i, t in enumerate(teams)}, positions=("WR",))
        by_tier = {k: sorted(v["WR"]["rank"] for v in s.values() if v["WR"]["tier"] == k) for k in ("soft", "neutral", "hard")}
        self.assertEqual(by_tier, dict(soft=list(range(1, 9)), neutral=list(range(9, 25)), hard=list(range(25, 33))))   # 8, 16, 8
        teams = [f"T{i:03d}" for i in range(100)]                               # 100 x 0.29 is 28.999... in binary: still 29 at each end
        sched = pd.DataFrame([sched_game(15, a, b, played=False) for a, b in zip(teams[::2], teams[1::2])])
        s = W.sched_ahead(sched, 2026, 11, {(t, "WR"): dict(over=i / 1000) for i, t in enumerate(teams)}, positions=("WR",), tier_share=0.29)
        self.assertEqual([sum(v["WR"]["tier"] == k for v in s.values()) for k in ("soft", "neutral", "hard")], [29, 42, 29])

    def test_schedule_ahead_once_the_playoff_weeks_start(self):
        d = W.def_vs_pos(self.g, min_games=2)
        s = W.sched_ahead(self.sched, 2026, 15, d, positions=("WR",))
        self.assertEqual((s["A"]["games"], s["A"]["WR"]["avg"]), ([dict(week=16, opp="B", home=False, playoff=True)], -0.381))
        self.assertEqual(W.sched_ahead(self.sched, 2026, 17, d, positions=("WR",)), {})

    def test_block_for_the_boards(self):
        b = W.schedule_block(self.stats, self.sched, 2026, 3)
        self.assertEqual((sorted(b["sched"]), sorted(b["defense"]), b["missing"]), (["A", "B", "C"], ["A", "B", "C"], []))
        self.assertEqual(b["rules"], dict(weeks=[15, 16, 17], positions=["WR", "TE", "RB"], min_games=4, tier_share=0.25))
        self.assertEqual((b["defense"]["C"]["WR"]["n"], b["defense"]["C"]["WR"]["over"], b["sched"]["A"]["WR"]["avg"]), (2, None, None))   # under 4 games
        json.dumps(b)                                                           # plain values only

    def test_block_with_a_game_missing_from_the_stats(self):
        b = W.schedule_block(self.stats[~((self.stats["team"] == "C") & (self.stats["week"] == 3))], self.sched, 2026, 3)
        self.assertEqual(json.loads(json.dumps(b))["missing"], [["C", 3]])

    def test_a_number_that_rounds_to_nothing_is_not_negative_zero(self):
        g = pd.DataFrame([dict(team=t, opp=o, week=w, pos="WR", pts=p) for t, o, w, p in
                          [("A", "B", 1, 9999), ("A", "C", 2, 10000), ("C", "B", 3, 10000), ("C", "A", 4, 10000), ("B", "A", 5, 10000), ("B", "C", 6, 10000)]])
        d = W.def_vs_pos(g, min_games=2)
        self.assertEqual(str(d["B", "WR"]["over"]), "0.0")                      # 19,999 allowed against 20,000: -0.00005
        sched = pd.DataFrame([sched_game(15, "A", "B", played=False), sched_game(16, "A", "C", played=False)])
        s = W.sched_ahead(sched, 2026, 6, {("B", "WR"): dict(over=-0.0004), ("C", "WR"): dict(over=0.0)}, positions=("WR",))
        self.assertEqual(str(s["A"]["WR"]["avg"]), "0.0")

    def test_the_fixed_check_result_has_what_the_pages_read(self):
        t = W.SCHED_TEST
        if t is None:
            return
        self.assertEqual((isinstance(t["seasons"], str), isinstance(t["cutoff"], int)), (True, True))
        for pos in W.SCHED["positions"]:
            self.assertEqual(sorted(t[pos]), sorted(["n", "slope", "lo", "hi", "holds", "gap", "gap_lo", "gap_hi"]))
            self.assertEqual(t[pos]["holds"], t[pos]["lo"] > 0)
            self.assertTrue(t[pos]["lo"] <= t[pos]["slope"] <= t[pos]["hi"] and t[pos]["gap_lo"] <= t[pos]["gap"] <= t[pos]["gap_hi"])

    def test_the_check_word_reads_each_range(self):
        row = lambda lo, hi, gap_lo: dict(lo=lo, hi=hi, gap_lo=gap_lo)
        self.assertEqual([W.sched_verdict(row(0.1, 0.9, 0.02)), W.sched_verdict(row(0.1, 0.9, -0.02)), W.sched_verdict(row(0.1, 0.9, 0.0))], ["holds", "small", "small"])
        self.assertEqual([W.sched_verdict(row(-0.1, 0.9, 0.02)), W.sched_verdict(row(0.0, 0.9, 0.02)), W.sched_verdict(row(-0.9, -0.1, -0.2))], ["unproven", "unproven", "wrong"])
        fixed = W.SCHED_TEST
        try:                                                                    # no result yet: the pages get None and say "not checked"
            W.SCHED_TEST = None
            self.assertIsNone(W.sched_test_page())
        finally:
            W.SCHED_TEST = fixed
        if fixed is None:
            return
        p = W.sched_test_page()
        self.assertEqual((p["seasons"], p["cutoff"]), (W.SCHED_TEST["seasons"], W.SCHED_TEST["cutoff"]))
        for pos in W.SCHED["positions"]:
            self.assertEqual(p[pos], dict(W.SCHED_TEST[pos], verdict=W.sched_verdict(W.SCHED_TEST[pos])))
            self.assertNotIn("verdict", W.SCHED_TEST[pos])                      # the fixed result itself is left as it was run
        self.assertEqual({pos: p[pos]["verdict"] for pos in W.SCHED["positions"]}, dict(RB="holds", WR="small", TE="unproven"))
        json.dumps(p)


if __name__ == "__main__":
    unittest.main()
