"""scripts/yahoo_export.py: the readable Yahoo snapshot and its publish step (DECISIONS #255).

The payloads below are cut down from what Yahoo returned for Keefamania on 2026-11-29: lists of one-key
dicts padded with empty lists, collections keyed "0", "1", ... with a "count".
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import yahoo_export as X  # noqa: E402

LK, ME, OPP = "470.l.49649", "470.l.49649.t.3", "470.l.49649.t.1"


class Cfg:
    league_name = "keefamania"

    def __init__(self, me=ME):
        self._me = me

    def get(self, k, d=None):
        return {"me": {"user_id": self._me}, "platform": "yahoo"}.get(k, d)


def player(key, name, pos, team="KC", status=None, slot=None, owned=None, delta="0", own=None, note=None):
    info = [{"player_key": key}, {"name": {"full": name}}, {"editorial_team_abbr": team}, [], {"display_position": pos},
            {"eligible_positions": [{"position": pos}]}, {"bye_weeks": {"week": "5"}}]
    if status:
        info += [{"status": status}, {"status_full": "Questionable" if status == "Q" else status}]
    if note:
        info.append({"injury_note": note})
    p = [info]
    if slot:
        p.append({"selected_position": [{"coverage_type": "week", "week": "12"}, {"position": slot}, {"is_flex": 0}]})
    if owned is not None or own:
        po = [{"coverage_type": "week", "week": 12}] + ([{"value": owned}] if owned else []) + [{"delta": delta}]
        p.append({"percent_owned": po})
        p.append({"ownership": own or {"ownership_type": "freeagents"}})
    return {"player": p}


def coll(rows):
    return {**{str(i): r for i, r in enumerate(rows)}, "count": len(rows)}


def team(key, name, mgr, pts, proj, wp):
    return {"team": [[{"team_key": key}, {"team_id": key[-1]}, {"name": name}, [], {"managers": [{"manager": {"nickname": mgr, "guid": "--hidden--"}}]}],
                     {"win_probability": wp, "team_points": {"total": pts}, "team_projected_points": {"total": proj}}]}


def roster_body(key, name, rows):
    return {"fantasy_content": {"team": [[{"team_key": key}, {"name": name}], {"roster": {"coverage_type": "week", "week": "12", "0": {"players": coll(rows)}}}]}}


def standing(key, name, managers, rank, w, l, t, pf, pa, streak):
    """One team as Yahoo's standings send it (2026-12-13): counts as strings, ties and points against as numbers."""
    st = {"rank": rank, "playoff_seed": rank, "outcome_totals": {"wins": w, "losses": l, "ties": t, "percentage": ".500"}, "points_for": pf, "points_against": pa}
    if streak:
        st["streak"] = {"type": streak[0], "value": streak[1]}
    ms = [{"manager": {"manager_id": "1", "nickname": n, "guid": "GUID-X", "email": "x@example.com", "image_url": "https://photo"}} for n in managers]
    return {"team": [[{"team_key": key}, {"team_id": key[-1]}, {"name": name}, [], {"managers": ms}, []],
                     {"team_points": {"coverage_type": "season", "total": pf}}, {"team_standings": st}]}


TABLE = [standing(ME, "JJ", ["Gabriel"], "2", "5", "8", 0, "1452.14", 1466.1399999999999, ("win", "1")),
         standing(OPP, "QuAck Attack", ["Simon", "Sam"], "1", "11", "2", 1, "1642.28", 1425.96, ("loss", "6"))]


def fake_get(pool, matchups=None, calls=None, week="12", end_week="17", table=None):
    """A stand-in for yahoo_api.get over a fixed league: `pool` is the available players in Yahoo's order."""
    matchups = [[team(OPP, "QuAck Attack", "Simon", "40.00", "111.65", 0.77), team(ME, "JJ", "Gabriel", "55.50", "98.10", 0.23)]] if matchups is None else matchups

    def get(path):
        if calls is not None:
            calls.append(path)
        if path == f"league/{LK}":
            return {"fantasy_content": {"league": [{"league_key": LK, "name": "Keefamania", "season": "2026", "current_week": week, "num_teams": 10,
                                                    "start_week": "1", "end_week": end_week, "is_finished": 0}]}}
        if path == f"team/{ME}/roster;week=12":
            return roster_body(ME, "JJ", [player("470.p.1", "Patrick Mahomes", "QB", slot="QB"), player("470.p.2", "Jahmyr Gibbs", "RB", "Det", status="Q", slot="RB", note="Knee"),
                                          player("470.p.3", "Bench Guy", "WR", slot="BN"), player("470.p.4", "Hurt Guy", "TE", status="IR", slot="IR")])
        if path == f"team/{OPP}/roster;week=12":
            return roster_body(OPP, "QuAck Attack", [player("470.p.9", "Josh Allen", "QB", "Buf", slot="QB")])
        if path == f"league/{LK}/scoreboard;week=12":
            ms = coll([{"matchup": {"week": "12", "week_start": "2026-11-24", "week_end": "2026-11-30", "status": "midevent", "is_playoffs": "0",
                                    "is_consolation": "0", "0": {"teams": coll(m)}}} for m in matchups])
            return {"fantasy_content": {"league": [{"league_key": LK}, {"scoreboard": {"week": "12", "0": {"matchups": ms}}}]}}
        if path == f"league/{LK}/standings":
            return {"fantasy_content": {"league": [{"league_key": LK}, {"standings": [{"teams": coll(TABLE if table is None else table)}]}]}}
        m = __import__("re").fullmatch(rf"league/{LK}/players;status=A;sort=AR;start=(\d+);count=25;out=percent_owned,ownership", path)
        assert m, path
        page = pool[int(m.group(1)):int(m.group(1)) + 25]
        return {"fantasy_content": {"league": [{"league_key": LK}, {"players": coll(page) if page else []}]}}

    return get


def pool_of(n):
    """n available players whose percent rostered is NOT in Yahoo's order: i * 7 mod 101, and none for 0."""
    return [player(f"470.p.{100 + i}", f"Avail {i:03d}", "WR", owned=(i * 7) % 101,
                   own={"ownership_type": "waivers", "waiver_date": "2026-12-02"} if i % 3 == 0 else None) for i in range(n)]


def test_the_roster_carries_slot_and_injury_status():
    out = X.pull(Cfg(), fake_get(pool_of(3)))
    r = {p["name"]: p for p in out["roster.json"]["players"]}
    assert out["roster.json"]["team_key"] == ME and out["roster.json"]["week"] == 12
    assert r["Patrick Mahomes"] == {"player_key": "470.p.1", "name": "Patrick Mahomes", "team": "KC", "position": "QB", "eligible_positions": ["QB"],
                                    "status": "", "status_full": "", "injury_note": "", "bye_week": 5, "slot": "QB", "starting": True}
    assert (r["Jahmyr Gibbs"]["status"], r["Jahmyr Gibbs"]["status_full"], r["Jahmyr Gibbs"]["injury_note"]) == ("Q", "Questionable", "Knee")
    assert [r[n]["starting"] for n in ("Bench Guy", "Hurt Guy")] == [False, False]      # BN and IR are not starters
    assert out["league.json"]["current_week"] == 12 and out["league.json"]["name"] == "Keefamania"


def test_the_matchup_is_mine_whichever_side_yahoo_lists_me_on():
    other = [team("470.l.49649.t.5", "A", "x", "1", "2", 0.5), team("470.l.49649.t.6", "B", "y", "3", "4", 0.5)]
    mine = [team(OPP, "QuAck Attack", "Simon", "40.00", "111.65", 0.77), team(ME, "JJ", "Gabriel", "55.50", "98.10", 0.23)]
    m = X.pull(Cfg(), fake_get(pool_of(1), matchups=[other, mine]))["matchup.json"]
    assert m["found"] and m["me"]["team_key"] == ME and m["me"]["points"] == 55.5 and m["me"]["projected_points"] == 98.1
    assert m["opponent"]["name"] == "QuAck Attack" and m["opponent"]["win_probability"] == 0.77
    assert "manager" not in m["opponent"] and "Simon" not in json.dumps(m) and "Gabriel" not in json.dumps(m)   # a public repo: team names only
    assert [p["name"] for p in m["opponent"]["players"]] == ["Josh Allen"]              # the opponent's roster rides along
    assert (m["week_start"], m["status"], m["is_playoffs"]) == ("2026-11-24", "midevent", False)


def test_a_week_with_no_matchup_says_so_instead_of_failing():
    m = X.pull(Cfg(), fake_get(pool_of(1), matchups=[[team("470.l.49649.t.5", "A", "x", "1", "2", 0.5), team("470.l.49649.t.6", "B", "y", "3", "4", 0.5)]]))["matchup.json"]
    assert m["found"] is False and "No matchup" in m["note"]


def test_the_standings_carry_every_team_in_rank_order():
    s = X.pull(Cfg(), fake_get(pool_of(1)))["standings.json"]
    assert s["week"] == 12 and [t["rank"] for t in s["teams"]] == [1, 2]                # Yahoo listed them the other way round here
    assert s["teams"][1] == {"rank": 2, "team_key": ME, "name": "JJ", "manager": "Gabriel", "record": "5-8-0", "wins": 5, "losses": 8, "ties": 0,
                             "points_for": 1452.14, "points_against": 1466.14, "streak": "W1"}
    top = s["teams"][0]
    assert (top["manager"], top["record"], top["streak"]) == ("Simon, Sam", "11-2-1", "L6")   # co-managers, a tie, a losing streak


def test_the_standings_take_only_the_managers_nickname():
    """The repo is public: Yahoo's payload also holds an email, a guid and a photo link."""
    text = json.dumps(X.pull(Cfg(), fake_get(pool_of(1))))
    assert "Simon" in text and not [w for w in ("GUID-X", "example.com", "photo", "guid", "email", "image_url") if w in text]


def test_a_hidden_manager_is_left_blank():
    table = [standing(ME, "JJ", ["--hidden--"], "1", "5", "8", 0, "1", 1, ("win", "1")), standing(OPP, "Q", ["--hidden--", "Sam"], "2", "5", "8", 0, "1", 1, ("tie", "2"))]
    s = X.pull(Cfg(), fake_get(pool_of(1), table=table))["standings.json"]["teams"]
    assert [(t["manager"], t["streak"]) for t in s] == [("", "W1"), ("Sam", "T2")]


def test_standings_before_the_first_game_and_with_no_teams():
    table = [standing(ME, "JJ", ["Gabriel"], "", "0", "0", 0, "0", 0, None), standing(OPP, "QuAck Attack", [], "", "0", "0", 0, "0", 0, None)]
    s = X.pull(Cfg(), fake_get(pool_of(1), table=table))["standings.json"]["teams"]
    assert [t["name"] for t in s] == ["JJ", "QuAck Attack"]                              # unranked: Yahoo's order
    assert (s[0]["rank"], s[0]["record"], s[0]["streak"], s[0]["points_for"], s[1]["manager"]) == (None, "0-0-0", "", 0.0, "")
    with pytest.raises(X.ExportError, match="no teams"):                                # an empty table is a bad answer, not a league without teams
        X.pull(Cfg(), fake_get(pool_of(1), table=[]))


def test_the_scoreboard_carries_every_matchup_from_one_call():
    other = [team("470.l.49649.t.5", "A", "x", "1", "2", 0.5), team("470.l.49649.t.6", "B", "y", "3", "4", 0.5)]
    mine = [team(OPP, "QuAck Attack", "Simon", "40.00", "111.65", 0.77), team(ME, "JJ", "Gabriel", "55.50", "98.10", 0.23)]
    calls = []
    out = X.pull(Cfg(), fake_get(pool_of(1), matchups=[other, mine], calls=calls))
    b = out["scoreboard.json"]
    assert b["week"] == 12 and [[t["name"] for t in m["teams"]] for m in b["matchups"]] == [["A", "B"], ["QuAck Attack", "JJ"]]
    assert b["matchups"][0] == {"week_start": "2026-11-24", "week_end": "2026-11-30", "status": "midevent", "is_playoffs": False, "is_consolation": False,
                                "teams": [{"team_key": "470.l.49649.t.5", "name": "A", "points": 1.0, "projected_points": 2.0, "win_probability": 0.5},
                                          {"team_key": "470.l.49649.t.6", "name": "B", "points": 3.0, "projected_points": 4.0, "win_probability": 0.5}]}
    assert out["matchup.json"]["me"] == b["matchups"][1]["teams"][1]                    # the two files cannot disagree
    assert len([c for c in calls if "scoreboard" in c]) == 1
    assert "players" not in json.dumps(b) and "Simon" not in json.dumps(b)               # score lines only, though matchup.json adds the opponent's roster
    with pytest.raises(X.ExportError, match="week 12 came back with no matchups"):      # a bad answer must not replace the last good file
        X.pull(Cfg(), fake_get(pool_of(1), matchups=[]))


def test_available_players_are_the_100_most_rostered_of_the_whole_pool():
    """Yahoo cannot sort by percent rostered, so every page is read and the sort is ours."""
    calls = []
    a = X.pull(Cfg(), fake_get(pool_of(130), calls=calls))["available_players.json"]
    assert len([c for c in calls if "players;status=A" in c]) == 7                      # 130 players: five full pages, a short one, then the empty one that ends it
    assert (a["shown"], a["available_in_league"], a["complete"]) == (100, 130, True)
    owned = [p["percent_owned"] for p in a["players"]]
    assert owned == sorted(owned, reverse=True) and owned[0] == 100
    want = sorted(((i * 7) % 101 for i in range(130)), reverse=True)[:100]
    assert owned == want                                                                # nobody above the cut is missing
    assert all(p["percent_owned"] is not None for p in a["players"])                     # 0% (Yahoo sends no value) is 0, not missing
    first = a["players"][0]
    assert first["availability"] in ("free agent", "waivers") and "position" in first and "status" in first
    assert {p["availability"] for p in a["players"]} == {"free agent", "waivers"}
    assert next(p for p in a["players"] if p["availability"] == "waivers")["waiver_date"] == "2026-12-02"


def test_a_pool_that_ends_on_a_full_page_still_ends(monkeypatch):
    a = X.pull(Cfg(), fake_get(pool_of(50)))["available_players.json"]                   # two full pages, then an empty one
    assert (a["shown"], a["complete"]) == (50, True)
    monkeypatch.setattr(X, "MAX_PAGES", 2)                                              # the guard: stop, and say the list may be short
    a = X.pull(Cfg(), fake_get(pool_of(80)))["available_players.json"]
    assert a["complete"] is False and "may miss" in a["note"] and a["available_in_league"] == 50


def test_a_short_page_in_the_middle_does_not_end_the_list():
    """Only an empty page ends it: Yahoo can return 24 of 25 mid-pool, and stopping there would call a tenth of the pool complete."""
    pool = pool_of(60)
    real = fake_get(pool)

    def get(path):
        body = real(path)
        if "start=25;" in path:                                                         # the second page comes back one short
            players = body["fantasy_content"]["league"][1]["players"]
            del players["24"]
            players["count"] = 24
        return body

    a = X.pull(Cfg(), get)["available_players.json"]
    assert (a["available_in_league"], a["complete"]) == (59, True)


def test_the_week_never_passes_the_leagues_last():
    out = X.pull(Cfg(), fake_get(pool_of(1), week="12", end_week="12"))
    assert out["league.json"]["current_week"] == 12
    calls = []
    with pytest.raises(AssertionError):                                                 # week 18 of 17 would ask the fake for week 18: it must ask for 17
        X.pull(Cfg(), fake_get(pool_of(1), calls=calls, week="18", end_week="17"))
    assert f"team/{ME}/roster;week=17" in calls and not any("week=18" in c for c in calls)


def test_a_dropped_connection_is_retried_and_a_refusal_is_not():
    class Dropped(Exception):
        pass

    seen, naps = [], []

    def flaky(path):
        seen.append(path)
        if len(seen) < 3:
            raise Dropped()
        return {"ok": path}

    assert X.retrying(flaky, (Dropped,), sleep=naps.append)("a") == {"ok": "a"} and len(seen) == 3 and naps == [2.0, 2.0]

    def down(path):
        raise Dropped()

    with pytest.raises(Dropped):
        X.retrying(down, (Dropped,), sleep=naps.append)("a")

    def refused(path):
        seen.append("refused")
        raise RuntimeError("Yahoo 401")

    with pytest.raises(RuntimeError):
        X.retrying(refused, (Dropped,), sleep=naps.append)("a")
    assert seen.count("refused") == 1                                                   # asked once: not a network error


def test_a_repeated_player_across_pages_is_kept_once():
    pool = pool_of(30)
    pool[25] = pool[0]                                                                  # the pool shifted between two calls
    a = X.pull(Cfg(), fake_get(pool))["available_players.json"]
    assert a["available_in_league"] == 29 and len({p["player_key"] for p in a["players"]}) == 29


def test_a_good_run_writes_every_file_and_meta_says_ok(tmp_path):
    assert X.run(Cfg(), fake_get(pool_of(3)), tmp_path, "2026-11-29T11:00:00Z") is True
    assert sorted(p.name for p in tmp_path.iterdir()) == ["available_players.json", "league.json", "matchup.json", "meta.json", "roster.json", "scoreboard.json",
                                                          "standings.json"]
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["ok"] is True and meta["pulled_at_utc"] == "2026-11-29T11:00:00Z" and meta["week"] == 12
    assert meta["counts"] == {"roster_players": 4, "standings_teams": 2, "matchups": 1, "available_players": 3, "available_in_league": 3}
    assert b"\r" not in (tmp_path / "roster.json").read_bytes()                          # LF on every host: the blob is hashed as written


def test_a_failed_pull_changes_only_meta_and_never_quotes_yahoo(tmp_path):
    X.run(Cfg(), fake_get(pool_of(3)), tmp_path, "2026-11-29T11:00:00Z")
    before = (tmp_path / "roster.json").read_bytes()

    class YahooAuthError(RuntimeError):
        pass

    def refused(path):
        raise YahooAuthError('token endpoint 400: {"error":"invalid_grant","refresh_token":"SECRET-VALUE"}')

    assert X.run(Cfg(), refused, tmp_path, "2026-11-29T13:00:00Z") is False
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["ok"] is False and meta["pulled_at_utc"] == "2026-11-29T13:00:00Z" and "nothing was pushed" in meta["note"]
    assert "HTTP 400" in meta["error"] and "refused the token" in meta["error"]
    assert "SECRET" not in json.dumps(meta) and "invalid_grant" not in json.dumps(meta)  # the kind and the status, never the body
    assert (tmp_path / "roster.json").read_bytes() == before                             # the last good pull stays


def test_describe_names_the_kind_only():
    class YahooScopeError(RuntimeError):
        pass

    assert X.describe(YahooScopeError("Yahoo 401: abc")) == "Yahoo says the app has no Fantasy Sports permission [YahooScopeError, HTTP 401]"

    class YahooAuthError(RuntimeError):
        pass

    # the status is the one after the path, not the game key 470 inside it; Yahoo throttles with 999
    assert X.describe(YahooAuthError("league/470.l.49649/players;status=A;start=0: 999 Request denied")).endswith("[YahooAuthError, HTTP 999]")
    assert X.describe(KeyError("fantasy_content")) == "unexpected error while reading Yahoo's answer [KeyError]"
    assert X.describe(X.ExportError("no Yahoo credentials on this computer")) == "no Yahoo credentials on this computer"
    with pytest.raises(X.ExportError, match="no Yahoo team key"):
        X.keys(Cfg(me=""))


# ---------------------------------------------------------------- publishing

def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture()
def repos(tmp_path):
    """A bare 'origin' with one commit on main, and a clone that sits on another branch with uncommitted work."""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    subprocess.run(["git", "init", "--quiet", "--bare", "--initial-branch=main", str(origin)], check=True)
    subprocess.run(["git", "clone", "--quiet", str(origin), str(work)], check=True, capture_output=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        git(work, "config", k, v)
    (work / "code.py").write_text("x = 1\n", encoding="utf-8")
    (work / "data" / "yahoo" / "keefamania").mkdir(parents=True)
    (work / "data" / "yahoo" / "keefamania" / "stale.json").write_text("{}\n", encoding="utf-8")   # a file an older version wrote
    git(work, "add", "-A")
    git(work, "commit", "--quiet", "-m", "base")
    git(work, "push", "--quiet", "origin", "HEAD:main")
    git(work, "checkout", "--quiet", "-b", "feature")
    (work / "code.py").write_text("x = 2\n", encoding="utf-8")                           # unstaged work
    (work / "staged.py").write_text("y = 1\n", encoding="utf-8")
    git(work, "add", "staged.py")                                                        # staged work
    return origin, work


def test_publish_commits_only_the_export_onto_main_and_leaves_the_checkout_alone(repos, tmp_path):
    origin, work = repos
    out = tmp_path / "out"
    X.run(Cfg(), fake_get(pool_of(3)), out, "2026-11-29T11:00:00Z")
    head, status = git(work, "rev-parse", "HEAD"), git(work, "status", "--porcelain")
    commit = X.publish(work, out, "data/yahoo/keefamania", "yahoo: keefamania export")
    assert git(origin, "rev-parse", "main") == commit
    changed = git(origin, "diff", "--name-status", "main~1", "main").split("\n")
    assert sorted(changed) == sorted(["D\tdata/yahoo/keefamania/stale.json"] + [f"A\tdata/yahoo/keefamania/{n}" for n in (*X.DATA_FILES, X.META)])
    assert git(origin, "show", "main:code.py") == "x = 1"                               # main's own files are as they were
    assert git(origin, "show", "main:data/yahoo/keefamania/meta.json").startswith("{")
    assert (git(work, "rev-parse", "HEAD"), git(work, "status", "--porcelain"), git(work, "branch", "--show-current")) == (head, status, "feature")
    assert X.publish(work, out, "data/yahoo/keefamania", "again") == ""                 # the same files: no empty commit
    assert git(origin, "rev-parse", "main") == commit


def test_the_second_run_publishes_too_from_the_folder_inside_the_checkout(repos):
    """The layout the job runs in: the files live in the checkout, whose HEAD has never held them, and main holds the last run's.
    A plain `git rm --cached` on the private index refuses exactly that state."""
    origin, work = repos
    out = work / "data" / "yahoo" / "keefamania"
    X.run(Cfg(), fake_get(pool_of(3)), out, "2026-11-29T11:00:00Z")
    first = X.publish(work, out, "data/yahoo/keefamania", "run 1")
    X.run(Cfg(), fake_get(pool_of(5)), out, "2026-11-29T13:00:00Z")
    second = X.publish(work, out, "data/yahoo/keefamania", "run 2")
    assert first and second and first != second and git(origin, "rev-parse", "main") == second
    assert json.loads(git(origin, "show", "main:data/yahoo/keefamania/meta.json"))["pulled_at_utc"] == "2026-11-29T13:00:00Z"
    assert git(origin, "diff", "--name-only", "main~1", "main").split("\n") == ["data/yahoo/keefamania/available_players.json", "data/yahoo/keefamania/meta.json"]
    assert git(work, "branch", "--show-current") == "feature" and "staged.py" in git(work, "status", "--porcelain")


def test_a_failed_push_is_named_by_kind_never_by_gits_words(repos, tmp_path):
    origin, work = repos
    out = tmp_path / "out"
    X.run(Cfg(), fake_get(pool_of(3)), out, "2026-11-29T11:00:00Z")
    git(work, "remote", "set-url", "--push", "origin", str(tmp_path / "no-such-remote-SECRETTOKEN.git"))
    with pytest.raises(X.PublishError) as e:
        X.publish(work, out, "data/yahoo/keefamania", "m", tries=2)
    assert str(e.value) == "push to origin/main failed on each of 2 tries" and "SECRETTOKEN" not in str(e.value)


def test_publish_builds_on_whatever_main_is_now(repos, tmp_path):
    """main moves all day (the props capture); the export commit sits on the fetched tip, never on the local branch."""
    origin, work = repos
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "--quiet", str(origin), str(other)], check=True, capture_output=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.com")):
        git(other, "config", k, v)
    (other / "capture.txt").write_text("row\n", encoding="utf-8")
    git(other, "add", "-A")
    git(other, "commit", "--quiet", "-m", "props: capture")
    git(other, "push", "--quiet", "origin", "HEAD:main")
    out = tmp_path / "out"
    X.run(Cfg(), fake_get(pool_of(3)), out, "2026-11-29T11:00:00Z")
    commit = X.publish(work, out, "data/yahoo/keefamania", "yahoo: keefamania export")
    assert git(origin, "rev-parse", "main~1") == git(other, "rev-parse", "HEAD") and git(origin, "rev-parse", "main") == commit
    assert git(origin, "show", "main:capture.txt") == "row"


def test_publish_refuses_without_meta(repos, tmp_path):
    with pytest.raises(X.PublishError, match="no meta.json"):
        X.publish(repos[1], tmp_path / "empty", "data/yahoo/keefamania", "m")
