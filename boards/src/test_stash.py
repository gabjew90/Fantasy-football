"""Known-answer tests on synthetic play-by-play."""
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
import stash as S
import rb_extra as X


def play(**kw):
    base = dict(season=2030, season_type="REG", week=1, game_id="G1", posteam="AAA",
                play_type="run", two_point_attempt=0, qb_kneel=0, qb_spike=0, aborted_play=0,
                rush_attempt=1, pass_attempt=0, sack=0, rusher_player_id=None, receiver_player_id=None,
                rushing_yards=0.0, receiving_yards=np.nan, complete_pass=0, touchdown=0, td_player_id=None,
                fumble_lost=0, fumbled_1_player_id=None, yardline_100=50, wp=0.5, success=1.0,
                down=1, qtr=1, half_seconds_remaining=900, score_differential=0)
    base.update(kw)
    return base


class Events(unittest.TestCase):
    def test_scoring_and_filters(self):
        pbp = pd.DataFrame([
            play(rusher_player_id="L", rushing_yards=12, touchdown=1, td_player_id="L", yardline_100=4),
            play(play_type="pass", rush_attempt=0, pass_attempt=1, receiver_player_id="B",
                 receiving_yards=8, complete_pass=1, yardline_100=30),
            play(play_type="pass", rush_attempt=0, pass_attempt=1, receiver_player_id="B",
                 receiving_yards=0, complete_pass=0, yardline_100=8),
            play(rusher_player_id="B", rushing_yards=3, fumble_lost=1, fumbled_1_player_id="B"),
            play(rusher_player_id="L", two_point_attempt=1),          # excluded
            play(rusher_player_id="L", qb_kneel=1),                   # excluded
            play(play_type="no_play", rusher_player_id="L", rushing_yards=40),  # nullified
            play(rusher_player_id="L", season_type="POST"),           # excluded
            play(play_type="pass", rush_attempt=0, pass_attempt=1, sack=1, receiver_player_id=None),
        ])
        ev = S.build_events(pbp)
        self.assertEqual(len(ev), 4)
        pts = ev.groupby("player_id")["pts"].sum()
        self.assertAlmostEqual(pts["L"], 1.2 + 6)
        self.assertAlmostEqual(pts["B"], 0.8 + 0.5 + 0 + 0.3 - 2)
        b = dict(zip(zip(ev["player_id"], ev["kind"], ev["yl"]), ev["bucket"]))
        self.assertEqual(b[("L", "carry", 4)], "carry_1_5")
        self.assertEqual(b[("B", "target", 8)], "target_in10")
        self.assertEqual(b[("B", "target", 30)], "target_out10")

    def test_td_credited_only_to_scorer(self):
        # pass TD where td_player_id is the receiver; a rush play with TD by someone else gets none
        pbp = pd.DataFrame([play(rusher_player_id="B", touchdown=1, td_player_id="X")])
        ev = S.build_events(pbp)
        self.assertAlmostEqual(ev["pts"].iloc[0], 0.0)


class Snapshot(unittest.TestCase):
    def setUp(self):
        rows = []
        # team AAA plays 3 games. Lead L plays G1,G2 (10 carries each, outside 10).
        # Backup B plays all three: 2 carries G1,G2 ; 15 carries G3 (lead absent).
        for g, w in [("G1", 1), ("G2", 2), ("G3", 3)]:
            if g != "G3":
                rows += [play(game_id=g, week=w, rusher_player_id="L", rushing_yards=5, success=1.0)] * 10
                rows += [play(game_id=g, week=w, rusher_player_id="B", rushing_yards=5, success=0.0)] * 2
                rows += [play(game_id=g, week=w, play_type="pass", rush_attempt=0, pass_attempt=1,
                              receiver_player_id="L", receiving_yards=10, complete_pass=1)] * 2
            else:
                rows += [play(game_id=g, week=w, rusher_player_id="B", rushing_yards=4)] * 15
        pbp = pd.DataFrame(rows)
        ev = S.build_events(pbp)
        ev["pos"] = "RB"
        self.ev = ev
        self.tg = S.team_games(ev)
        self.part = pd.DataFrame([
            dict(season=2030, week=w, team="AAA", player_id=p, offense_snaps=s, offense_pct=s / 60)
            for (w, p, s) in [(1, "L", 40), (2, "L", 40), (3, "L", 0),
                              (1, "B", 10), (2, "B", 10), (3, "B", 50)]])
        self.means = S.bucket_means(ev)

    def test_lead_absence_and_inheritance(self):
        b, leads = S.snapshot(self.ev, self.part, self.tg, 2030, range(1, 4), self.means)
        self.assertEqual(leads["lead_id"].iloc[0], "L")
        self.assertEqual(leads["lead_absent_games"].iloc[0], ["G3"])
        row = b.set_index("player_id").loc["B"]
        self.assertEqual(row["games"], 3)
        self.assertEqual(row["lead_out_games"], 1)
        self.assertAlmostEqual(row["lead_out_pts_pg"], 15 * 0.4)
        m = self.means
        # own workload only from games where the lead also played (G1, G2): 2 carries each
        own = 4 * m["carry_out10"] / 2
        lead_c = 20 * m["carry_out10"] / 2
        lead_t = 4 * m["target_out10"] / 2
        self.assertAlmostEqual(row["inherited_xp_pg"], own + 0.7 * lead_c + 0.5 * lead_t)
        self.assertAlmostEqual(row["share_of_non_lead"], 1.0)
        self.assertTrue(row["lead_out_now"])
        self.assertEqual(row["co_games"], 2)
        self.assertEqual(row["role"], "backup")   # fill-in start in G3 does not make him committee

    def test_cameo_game_is_not_lead_played(self):
        # lead plays 5 snaps (8%) in G2: G2 must not count as a lead-present game for B
        part = self.part.copy()
        part.loc[(part.week == 2) & (part.player_id == "L"), ["offense_snaps", "offense_pct"]] = [5, 5 / 60]
        b, leads = S.snapshot(self.ev, part, self.tg, 2030, range(1, 4), self.means)
        row = b.set_index("player_id").loc["B"]
        self.assertEqual(row["co_games"], 1)
        self.assertEqual(leads["lead_absent_games"].iloc[0], ["G2", "G3"])

    def test_ir_player_never_lead_and_role(self):
        rost = pd.DataFrame([dict(season=2030, week=3, team="AAA", gsis_id="L", status="RES"),
                             dict(season=2030, week=3, team="AAA", gsis_id="B", status="ACT")])
        b, leads = S.snapshot(self.ev, self.part, self.tg, 2030, range(1, 4), self.means, rost)
        self.assertEqual(leads["lead_id"].iloc[0], "B")
        self.assertEqual(b.set_index("player_id").loc["L", "role"], "injured_starter")

    def test_sidelined_starter_not_on_ir(self):
        # L leads G1-G2 then sits G3-G5 (listed active, not IR); B starts G3-G5.
        ev = self.ev.copy()
        extra = S.build_events(pd.DataFrame([play(game_id=g, week=w, rusher_player_id="B", rushing_yards=4)
                                             for g, w in [("G4", 4), ("G5", 5)] for _ in range(12)]))
        extra["pos"] = "RB"; ev = pd.concat([ev, extra], ignore_index=True)
        part = pd.concat([self.part, pd.DataFrame([dict(season=2030, week=w, team="AAA", player_id=p, offense_snaps=s, offense_pct=s / 60)
                                                    for w in (4, 5) for p, s in (("B", 50), ("L", 0))])])
        rost = pd.DataFrame([dict(season=2030, week=5, team="AAA", gsis_id=p, status="ACT") for p in ("L", "B")])
        b, leads = S.snapshot(ev, part, S.team_games(ev), 2030, range(1, 6), S.bucket_means(ev), rost)
        self.assertEqual(leads["lead_id"].iloc[0], "B")
        self.assertEqual(b.set_index("player_id").loc["L", "role"], "injured_starter")

    def test_left_team(self):
        rost = pd.DataFrame([dict(season=2030, week=3, team="AAA", gsis_id="L", status="ACT")])
        b, _ = S.snapshot(self.ev, self.part, self.tg, 2030, range(1, 4), self.means, rost)
        self.assertEqual(b.set_index("player_id").loc["B", "role"], "left_team")

    def test_committee(self):
        # give B ~90% of L's expected points in G1 and G2 -> committee (L stays lead)
        extra = [play(game_id=g, week=w, rusher_player_id="B", rushing_yards=5) for g, w in [("G1", 1), ("G2", 2)] for _ in range(13)]
        pbp_ev = S.build_events(pd.DataFrame(extra)); pbp_ev["pos"] = "RB"
        ev = pd.concat([self.ev, pbp_ev], ignore_index=True)
        part = self.part.copy(); part.loc[part.player_id == "B", "offense_pct"] = 0.5
        b, leads = S.snapshot(ev, part, S.team_games(ev), 2030, range(1, 4), S.bucket_means(ev))
        lead = leads["lead_id"].iloc[0]
        other = "B" if lead == "L" else "L"
        self.assertEqual(b.set_index("player_id").loc[other, "role"], "committee")

    def test_missing_snaps_not_absence(self):
        part = self.part[self.part["week"] != 3]  # no snap data for G3 at all
        _, leads = S.snapshot(self.ev, part, self.tg, 2030, range(1, 4), self.means)
        self.assertEqual(leads["lead_absent_games"].iloc[0], [])

    def test_cutoff_excludes_future(self):
        b, _ = S.snapshot(self.ev, self.part, self.tg, 2030, range(1, 3), self.means)
        self.assertEqual(b.set_index("player_id").loc["B", "carries"], 4)

    def test_later_outcome(self):
        out = S.later_outcomes(self.ev, self.tg, 2030, 2, big_opps=15, min_ppo_opps=10).set_index("player_id")
        self.assertEqual(out.loc["B", "big_games"], 1)
        self.assertAlmostEqual(out.loc["B", "ros_pts_ptg"], 6.0)   # 1 later team game
        self.assertAlmostEqual(out.loc["B", "pts_per_opp"], 0.4)
        self.assertNotIn("L", out.index)  # no later events -> absent, caller fills 0

    def test_outcome_same_team_only(self):
        ev = self.ev.copy()
        ev.loc[ev["game_id"] == "G3", "team"] = "BBB"   # B traded before G3
        tg = S.team_games(ev)
        out = S.later_outcomes(ev, tg, 2030, 2)
        self.assertEqual(set(out["team"]), {"BBB"})

    def test_fullback_override(self):
        ev = self.ev.drop(columns="pos")
        rosters = pd.DataFrame([dict(season=2030, week=w, team="AAA", gsis_id=p, position="RB")
                                for w in (1, 2, 3) for p in ("L", "B")])
        players = pd.DataFrame(dict(gsis_id=["L", "B"], position=["RB", "FB"]))
        out = S.attach_position(ev, rosters, players)
        self.assertEqual(set(out.loc[out["player_id"] == "B", "pos"]), {"FB"})
        self.assertEqual(set(out.loc[out["player_id"] == "L", "pos"]), {"RB"})


class EarlyExit(unittest.TestCase):
    """Under half his average snap share in his other games of the season = left early."""
    def part(self, pcts, pid="P", season=2030):
        return pd.DataFrame([dict(season=season, week=w, team="AAA", player_id=pid, offense_snaps=5 if p != p else round(p * 60), offense_pct=p)
                             for w, p in enumerate(pcts, start=1)])

    def test_starter_exit(self):
        self.assertEqual(S.early_exits(self.part([.80, .80, .10])), {("AAA", 3, "P")})

    def test_relative_to_his_own_usage(self):
        self.assertEqual(S.early_exits(self.part([.20, .20, .08])), {("AAA", 3, "P")})   # 8% < half of 20%
        self.assertEqual(S.early_exits(self.part([.20, .20, .12])), set())             # 12% is not
        self.assertEqual(S.early_exits(self.part([.20, .20, .10])), set())             # exactly half is not

    def test_nothing_to_compare(self):
        self.assertEqual(S.early_exits(self.part([.10])), set())                       # one game
        p = self.part([.80, .80, np.nan]); p.loc[2, "offense_snaps"] = 5
        self.assertEqual(S.early_exits(p), set())                                      # no snap share
        p = self.part([.80, 0.0, .80]); p.loc[1, "offense_snaps"] = 0
        self.assertEqual(S.early_exits(p), set())                                      # 0 snaps = did not play

    def test_seasons_compared_separately(self):
        p = pd.concat([self.part([.80, .80], season=2029), self.part([.30, .30, .12], season=2030)])
        self.assertEqual(S.early_exits(p), {("AAA", 3, "P")})                          # 12% vs 30%, not vs 80%

    def test_needs_an_injury_listing_when_given(self):
        p = self.part([.16, .18, .56, .89])                                            # rookie whose role grew
        self.assertEqual(S.early_exits(p), {("AAA", 1, "P"), ("AAA", 2, "P")})         # snap share alone
        self.assertEqual(S.early_exits(p, hurt=set()), set())                          # not hurt: kept in
        self.assertEqual(S.early_exits(self.part([.80, .80, .10]), hurt={("AAA", 3, "P")}), {("AAA", 3, "P")})

    def test_hurt_next_uses_the_teams_next_game(self):
        sched = pd.DataFrame(dict(game_type="REG", week=[3, 4, 6], home_team=["AAA", "BBB", "AAA"],
                                  away_team=["CCC", "CCC", "BBB"]))                       # AAA: wk 3, bye 4-5, wk 6
        inj = pd.DataFrame(dict(season_type="REG", team=["AAA", "AAA", "CCC"], week=[6, 4, 4], gsis_id=["R", "X", "C"],
                                report_status=["Out", "Out", None]))
        ros = pd.DataFrame(dict(team=["BBB"], week=[6], gsis_id=["B"], status=["RES"]))
        h = S.hurt_next(sched, inj, ros)
        self.assertEqual(h, {("AAA", 3, "R"), ("BBB", 4, "B")})   # AAA wk3 -> wk6 report; BBB wk4 -> wk6 IR
        # X listed in AAA's bye week: no AAA game that week, so nothing; C: no game status

    def test_drop(self):
        df = pd.DataFrame(dict(team=["AAA", "AAA"], week=[1, 2], player_id=["P", "P"]))
        self.assertEqual(S.drop_early_exits(df, {("AAA", 2, "P")})["week"].tolist(), [1])
        self.assertIs(S.drop_early_exits(df, set()), df)


class Stats(unittest.TestCase):
    def test_cluster_bootstrap_runs(self):
        lo, hi = S.cluster_bootstrap_ci(range(20), range(20), [i // 2 for i in range(20)], n=200)
        self.assertAlmostEqual(lo, 1.0)

    def test_spearman(self):
        r, n = S.spearman(range(10), [x ** 3 for x in range(10)])
        self.assertAlmostEqual(r, 1.0)
        self.assertEqual(n, 10)


class PassRole(unittest.TestCase):
    tt = {("AAA", w): 30 for w in range(1, 9)}
    db = {("AAA", w): 40 for w in range(1, 9)}

    def test_all_games_listed(self):
        games = [("AAA", 1, 30), ("AAA", 2, 20)]
        r = X.pass_role(games, {1: 4, 2: 2}, self.tt, self.db, {1: 24, 2: 16})
        self.assertEqual((r["tshare"], r["routes"], r["route_filled"], r["route_rate"], r["tprr"]), (0.1, 40, 0.0, 0.5, 0.15))
        self.assertEqual((r["pass_games"], r["route_games"], r["route_span"], r["pass_targets"], r["route_targets"], r["pass_dropbacks"]), (2, 2, 2, 6, 6, 80))

    def test_unlisted_game_filled_from_his_own_routes_per_snap(self):
        games = [("AAA", 1, 30), ("AAA", 2, 20), ("AAA", 3, 10)]            # week 3 has no row: 10 snaps x 40/50 = 8 routes
        r = X.pass_role(games, {1: 4, 2: 2}, self.tt, self.db, {1: 24, 2: 16})
        self.assertEqual((r["routes"], r["route_filled"], r["route_rate"], r["tprr"]), (48, 0.17, 0.4, 0.125))
        self.assertEqual(r["tshare"], round(6 / 90, 3))                       # the unlisted game's team targets count

    def test_fill_capped_at_team_dropbacks(self):
        db = dict(self.db); db[("AAA", 2)] = 5
        r = X.pass_role([("AAA", 1, 50), ("AAA", 2, 50)], {1: 5}, self.tt, db, {1: 50}, min_routes=1, max_filled=1)
        self.assertEqual(r["routes"], 55)

    def test_blank_when_few_routes_mostly_filled_or_never_listed(self):
        few = X.pass_role([("AAA", 1, 30)], {1: 3}, self.tt, self.db, {1: 20})
        self.assertEqual((few["routes"], few["route_rate"], few["tprr"], few["tshare"]), (20, None, None, 0.1))
        games = [("AAA", w, 30) for w in range(1, 5)]
        filled = X.pass_role(games, {1: 3}, self.tt, self.db, {1: 20})          # 60 of 80 routes filled in
        self.assertEqual((filled["routes"], filled["route_filled"], filled["tprr"]), (80, 0.75, None))
        none = X.pass_role(games, {1: 3}, self.tt, self.db, {})
        self.assertEqual((none["routes"], none["route_games"], none["tprr"], none["tshare"]), (None, 0, None, round(3 / 120, 3)))

    def test_route_rate_at_most_one_and_a_traded_back(self):
        db = {("AAA", 1): 10, ("BBB", 2): 40}
        r = X.pass_role([("AAA", 1, 60), ("BBB", 2, 30)], {1: 2, 2: 2}, {("AAA", 1): 20, ("BBB", 2): 20}, db, {1: 45, 2: 15})
        self.assertEqual((r["routes"], r["route_rate"], r["tshare"]), (60, 1.0, 0.1))

    def test_route_numbers_stop_at_the_last_week_the_source_reaches(self):
        games = [("AAA", 1, 30), ("AAA", 2, 20), ("AAA", 3, 40)]            # the source reaches week 2; week 3 is not filled in
        r = X.pass_role(games, {1: 4, 2: 2, 3: 6}, self.tt, self.db, {1: 24, 2: 16}, through=2)
        self.assertEqual((r["routes"], r["route_filled"], r["route_span"], r["route_targets"], r["tprr"], r["route_rate"]), (40, 0.0, 2, 6, 0.15, 0.5))
        self.assertEqual((r["pass_games"], r["pass_targets"], r["tshare"]), (3, 12, round(12 / 90, 3)))   # target share keeps every game

    def test_listed_games_without_a_snap_count(self):
        r = X.pass_role([("AAA", 1, 0), ("AAA", 2, 0)], {1: 4, 2: 2}, self.tt, self.db, {1: 24, 2: 16})   # no snaps on file, every game listed
        self.assertEqual((r["routes"], r["route_filled"], r["tprr"]), (40, 0.0, 0.15))
        mixed = X.pass_role([("AAA", 1, 0), ("AAA", 2, 20), ("AAA", 3, 10)], {1: 4, 2: 2}, self.tt, self.db, {1: 24, 2: 16})
        self.assertEqual(mixed["routes"], 48)                                 # week 3 filled at 16/20 a snap: the no-snap game is not in the rate
        stuck = X.pass_role([("AAA", 1, 0), ("AAA", 2, 10)], {1: 4}, self.tt, self.db, {1: 40})   # nothing to scale week 2 by
        self.assertEqual((stuck["routes"], stuck["tprr"]), (None, None))

    def test_split_total_goes_on_the_weeks_he_played(self):
        self.assertEqual(X.split_in_games({1: 10, 2: 10, 3: 10}, {1: 0, 3: 0, 4: 0}), {1: 15.0, 3: 15.0})
        self.assertEqual(X.split_in_games({1: 10, 2: 10}, {5}), {})
        self.assertEqual(X.split_in_games({}, {1}), {})

    def test_pooled_averages(self):
        rows = [dict(route_rate=0.5, routes=40, pass_dropbacks=80, route_targets=6), dict(route_rate=0.25, routes=20, pass_dropbacks=80, route_targets=6),
                dict(route_rate=None, routes=10, pass_dropbacks=None, route_targets=9)]
        self.assertEqual(X.pass_avg(rows), (0.375, 0.2))
        self.assertEqual(X.pass_avg([]), (None, None))


class ParticipationFallback(unittest.TestCase):
    """Cody White, 2026: snap counts carry PFR id WhitCo05, which nflverse's player table lacks."""
    def snaps(self, rows):
        return pd.DataFrame([dict(season=2026, week=w, team=t, position=pos, player=n, pfr_player_id=pf, offense_snaps=sn, offense_pct=pc)
                             for w, t, pos, n, pf, sn, pc in rows])

    def setUp(self):
        self.players = pd.DataFrame([dict(gsis_id="G1", pfr_id="DaviA00"), dict(gsis_id="CW", pfr_id=None)])
        self.rosters = pd.DataFrame([dict(season=2026, week=1, team="LV", position="WR", full_name="Cody White", gsis_id="CW"),
                                     dict(season=2026, week=1, team="LV", position="WR", full_name="Al Davis", gsis_id="G1")])

    def test_unlinked_player_matched_by_team_position_name(self):
        s = self.snaps([(1, "LV", "WR", "Cody White", "WhitCo05", 11, .16), (9, "LV", "WR", "Cody White", "WhitCo05", 2, .04),
                        (1, "LV", "WR", "Al Davis", "DaviA00", 50, .70)])
        p = S.participation(s, self.players, self.rosters)
        self.assertEqual(sorted(p[p["player_id"] == "CW"]["week"]), [1, 9])        # every week, not only rostered weeks
        self.assertEqual(p.attrs["fallback"], ["Cody White"])
        self.assertEqual(len(S.participation(s, self.players)), 1)                    # without rosters: the old behavior

    def test_no_match_when_ambiguous_or_taken(self):
        r = pd.concat([self.rosters, pd.DataFrame([dict(season=2026, week=2, team="LV", position="WR", full_name="Cody White", gsis_id="CW2")])])
        s = self.snaps([(1, "LV", "WR", "Cody White", "WhitCo05", 11, .16)])
        self.assertEqual(len(S.participation(s, self.players, r)), 0)                 # two Cody Whites on the roster
        s2 = self.snaps([(1, "LV", "WR", "Al Davis", "DaviA99", 11, .16)])            # a second PFR id for a linked player
        self.assertEqual(len(S.participation(s2, self.players, self.rosters)), 0)
        s3 = self.snaps([(1, "KC", "WR", "Cody White", "WhitCo05", 11, .16)])         # other team
        self.assertEqual(len(S.participation(s3, self.players, self.rosters)), 0)

    def test_traded_player_only_rostered_team(self):
        s = self.snaps([(1, "LV", "WR", "Cody White", "WhitCo05", 11, .16), (5, "KC", "WR", "Cody White", "WhitCo05", 20, .30)])
        p = S.participation(s, self.players, self.rosters)                       # rostered with LV only
        self.assertEqual(p[["week", "team"]].values.tolist(), [[1, "LV"]])

    def test_duplicate_index_labels(self):
        s = self.snaps([(1, "LV", "WR", "Cody White", "WhitCo05", 11, .16), (1, "LV", "WR", "Al Davis", "DaviA00", 50, .70)])
        s.index = [0, 0]                                                           # as a concat without ignore_index
        p = S.participation(s, self.players, self.rosters).set_index("player_id")
        self.assertEqual(p.loc["G1", "offense_snaps"], 50)
        self.assertEqual(p.loc["CW", "offense_snaps"], 11)


if __name__ == "__main__":
    unittest.main()
