"""Export a Yahoo league to readable JSON and publish it to main (DECISIONS #255).

    python scripts/yahoo_export.py --league keefamania --creds-root <folder with .env and the Yahoo token> [--push]

What it writes, into data/yahoo/<league>/ (overwritten each run, one file per item):
  league.json             the league and its current week
  roster.json             my roster: every player's slot and injury status
  matchup.json            this week's matchup: both teams' points, projections, and the opponent's roster
  standings.json          every team's manager, rank, record, points for and against, and streak
  scoreboard.json         every matchup this week: both teams' points and projections
  available_players.json  the 100 most-rostered players nobody owns (free agents and players on waivers), from every page of the pool
  meta.json               when the pull ran (UTC) and whether it worked

Why a script of its own beside `python -m manager yahoo-sync`: the sync stores Yahoo's raw payloads under
state/<league>/yahoo/ for the fantasy commands to read on a host without credentials, and it does not
fetch free agents. This is a small readable snapshot for a reader with no Yahoo access at all.

Credentials: the client id and secret are read from <creds-root>/.env and the token from
<creds-root>/data/raw/yahoo/token.json by manager.yahoo_api, which also saves a refreshed token back to
that file. Nothing here prints, logs or writes any of them: an error is reported by its kind and HTTP
status only, never by Yahoo's response text.

Publishing (--push): the commit is built on top of the freshly fetched origin/main with a private index
file, so the checkout this runs from is never touched -- not its branch, not its index, not its working
tree -- and the commit can only contain the files under data/yahoo/<league>/. A normal `git commit` would
need a clean checkout of main; the scheduled job must not depend on one. If main moved during the run
(the props capture pushes every few minutes near a game) the commit is rebuilt on the new tip, up to
three times. If the pull fails, meta.json says so, the other files are left as the last good pull wrote
them, and nothing is committed or pushed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TOP_N = 100          # available players kept, by percent rostered
PAGE = 25            # Yahoo returns at most 25 players a call
MAX_PAGES = 80       # 2,000 players: about twice what a league's pool has held; a guard, not a setting
DATA_FILES = ("league.json", "roster.json", "matchup.json", "standings.json", "scoreboard.json", "available_players.json")
META = "meta.json"
BENCH_SLOTS = ("BN", "IR", "IR+", "NA")
HIDDEN = "--hidden--"                                       # what Yahoo sends for a field its owner keeps private


class ExportError(RuntimeError):
    """The pull could not be completed; the message is safe to write to meta.json."""


# ---------------------------------------------------------------- Yahoo's JSON

def flat(parts) -> dict:
    """Yahoo wraps an object as a list of one-key dicts, sometimes nested, with empty lists as padding."""
    out: dict = {}
    for p in parts if isinstance(parts, list) else [parts]:
        if isinstance(p, dict):
            out.update(p)
        elif isinstance(p, list):
            out.update(flat(p))
    return out


def items(coll, key: str) -> list:
    """The rows of a Yahoo collection: {"0": {key: ...}, "1": {...}, "count": 2}, or [] when it is empty."""
    if not isinstance(coll, dict):
        return []
    rows = [(int(k), v[key]) for k, v in coll.items() if k != "count" and isinstance(v, dict) and key in v]
    return [v for _, v in sorted(rows, key=lambda r: r[0])]


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _num(v):
    try:
        return round(float(v), 4)                           # Yahoo sends 0.22999999999999998 for 23%
    except (TypeError, ValueError):
        return None


def player_row(player: list) -> dict:
    """One player, the same fields in every file. status is Yahoo's short tag ("Q", "O", "IR", "NA" ...), "" when healthy."""
    info, extra = flat(player[0]), flat(player[1:])
    row = {
        "player_key": info.get("player_key"),
        "name": (info.get("name") or {}).get("full"),
        "team": info.get("editorial_team_abbr"),
        "position": info.get("display_position"),
        "eligible_positions": [e.get("position") for e in info.get("eligible_positions") or [] if isinstance(e, dict)],
        "status": info.get("status") or "",
        "status_full": info.get("status_full") or "",
        "injury_note": info.get("injury_note") or "",
        "bye_week": _int((info.get("bye_weeks") or {}).get("week")),
    }
    if "selected_position" in extra:                       # a roster row: where he is slotted this week
        slot = flat(extra["selected_position"]).get("position")
        row["slot"] = slot
        row["starting"] = bool(slot) and slot not in BENCH_SLOTS
    if "percent_owned" in extra:                           # an available-player row
        po = flat(extra["percent_owned"])
        row["percent_owned"] = _int(po.get("value")) or 0  # Yahoo leaves the value out at 0%
        row["percent_owned_change"] = _int(po.get("delta")) or 0
    if "ownership" in extra:
        own = extra["ownership"] if isinstance(extra["ownership"], dict) else flat(extra["ownership"])
        row["availability"] = {"freeagents": "free agent", "waivers": "waivers"}.get(own.get("ownership_type"), own.get("ownership_type"))
        row["waiver_date"] = own.get("waiver_date") or ""
    return row


def team_row(team: list) -> dict:
    """A team in a matchup: who it is and its score lines."""
    info, stats = flat(team[0]), flat(team[1:])
    return {                                                # no manager nickname: standings.json has it, beside the same team_key
        "team_key": info.get("team_key"),
        "name": info.get("name"),
        "points": _num((stats.get("team_points") or {}).get("total")),
        "projected_points": _num((stats.get("team_projected_points") or {}).get("total")),
        "win_probability": _num(stats.get("win_probability")),
    }


def matchup_row(m: dict) -> dict:
    """One matchup of the scoreboard: its dates, its state and both teams' score lines."""
    return {"week_start": m.get("week_start"), "week_end": m.get("week_end"), "status": m.get("status"),
            "is_playoffs": str(m.get("is_playoffs")) == "1", "is_consolation": str(m.get("is_consolation")) == "1",
            "teams": [team_row(t) for t in items((m.get("0") or {}).get("teams"), "team")]}


def standings_row(team: list) -> dict:
    """One team in the standings. Of the manager only the nickname is taken (the user's call, DECISIONS #257): Yahoo's payload also
    carries an email on the caller's own team, a guid and a photo link, and the repo is public."""
    info, st = flat(team[0]), flat(team[1:]).get("team_standings") or {}
    won = st.get("outcome_totals") or {}
    wins, losses, ties = (_int(won.get(k)) or 0 for k in ("wins", "losses", "ties"))
    streak = st.get("streak") or {}                         # absent before the first game
    kind = {"win": "W", "loss": "L", "tie": "T"}.get(streak.get("type"), "")
    names = [(m.get("manager") or {}).get("nickname") for m in info.get("managers") or [] if isinstance(m, dict)]
    return {
        "rank": _int(st.get("rank")),
        "team_key": info.get("team_key"),
        "name": info.get("name"),
        "manager": ", ".join(n for n in names if n and n != HIDDEN),       # co-managers share a team
        "record": f"{wins}-{losses}-{ties}", "wins": wins, "losses": losses, "ties": ties,
        "points_for": _num(st.get("points_for")),
        "points_against": _num(st.get("points_against")),
        "streak": f"{kind}{_int(streak.get('value')) or 0}" if kind else "",
    }


def roster_of(get, team_key: str, week: int) -> tuple[dict, list[dict]]:
    team = get(f"team/{team_key}/roster;week={week}")["fantasy_content"]["team"]
    info = flat(team[0])
    roster = flat(team[1:]).get("roster") or {}
    players = [player_row(p) for p in items((roster.get("0") or {}).get("players"), "player")]
    return {"team_key": info.get("team_key"), "name": info.get("name")}, players


# ---------------------------------------------------------------- the pull

def keys(cfg) -> tuple[str, str]:
    """(league key, my team key) from the league file: me.user_id is the Yahoo team key."""
    team_key = str((cfg.get("me") or {}).get("user_id") or "").strip()
    if ".t." not in team_key:
        raise ExportError(f"leagues/{cfg.league_name}.yaml has no Yahoo team key in me.user_id")
    return team_key.rsplit(".t.", 1)[0], team_key


def pull(cfg, get) -> dict[str, dict]:
    """Every file's content except meta.json. `get(path)` returns Yahoo's JSON for a resource path."""
    league_key, team_key = keys(cfg)
    lg = flat(get(f"league/{league_key}")["fantasy_content"]["league"][0])
    week = _int(lg.get("current_week"))
    if week is None:
        raise ExportError("Yahoo's league record has no current week")
    week = min(week, _int(lg.get("end_week")) or week)      # after the season the roster and scoreboard stay on the last week
    league = {k: lg.get(k) for k in ("league_key", "name", "season", "num_teams", "scoring_type", "start_week", "end_week",
                                     "start_date", "end_date", "is_finished", "url")}
    league["current_week"] = week

    me, players = roster_of(get, team_key, week)
    roster = {"week": week, **me, "players": players}

    board = flat(get(f"league/{league_key}/scoreboard;week={week}")["fantasy_content"]["league"][1:]).get("scoreboard") or {}
    matchup = {"week": week, "found": False, "note": "No matchup for this team this week (a bye, or the season is over)."}
    every = [matchup_row(m) for m in items((board.get("0") or {}).get("matchups"), "matchup")]
    if not every:                                           # the week is capped at the league's last, so there is always one
        raise ExportError(f"Yahoo's scoreboard for week {week} came back with no matchups")
    scoreboard = {"week": week, "matchups": every}
    for m in every:
        mine = [t for t in m["teams"] if t["team_key"] == team_key]
        if not mine:
            continue
        opp = next((t for t in m["teams"] if t["team_key"] != team_key), None)
        matchup = {"week": week, "found": True, **{k: v for k, v in m.items() if k != "teams"}, "me": mine[0], "opponent": opp}
        if opp and opp.get("team_key"):
            matchup["opponent"] = dict(opp, players=roster_of(get, opp["team_key"], week)[1])
        break

    table = flat(flat(get(f"league/{league_key}/standings")["fantasy_content"]["league"][1:]).get("standings"))
    rows = [standings_row(t) for t in items(table.get("teams"), "team")]
    if not rows:
        raise ExportError("Yahoo's standings came back with no teams")
    rows.sort(key=lambda r: r["rank"] or len(rows) + 1)     # Yahoo's order is kept for teams it has not ranked
    standings = {"week": week, "note": "Finished weeks only; this week's live scores are in scoreboard.json.", "teams": rows}

    # everyone nobody owns (free agents and waivers together), then the most-rostered 100: Yahoo cannot sort by it
    pool, pages, complete = [], 0, False
    for start in range(0, MAX_PAGES * PAGE, PAGE):
        body = get(f"league/{league_key}/players;status=A;sort=AR;start={start};count={PAGE};out=percent_owned,ownership")
        page = items(flat(body["fantasy_content"]["league"][1:]).get("players"), "player")
        pages += 1
        if not page:                                        # only an empty page ends it: a short one can come mid-pool
            complete = True
            break
        pool += [player_row(p) for p in page]
    seen, uniq = set(), []
    for p in pool:                                          # a page boundary can repeat a player while the pool changes
        if p["player_key"] not in seen:
            seen.add(p["player_key"])
            uniq.append(p)
    uniq.sort(key=lambda p: (-p.get("percent_owned", 0), p["name"] or ""))
    available = {"week": week, "sorted_by": "percent_owned, highest first", "shown": min(TOP_N, len(uniq)), "available_in_league": len(uniq),
                 "complete": complete, "players": uniq[:TOP_N]}
    if not complete:
        available["note"] = f"Stopped after {pages} pages: the list may miss a highly rostered player."
    return {"league.json": league, "roster.json": roster, "matchup.json": matchup, "standings.json": standings,
            "scoreboard.json": scoreboard, "available_players.json": available}


def retrying(call, on: tuple, tries: int = 3, pause: float = 2.0, sleep=time.sleep):
    """`call(path)`, tried again after a short pause when it raises one of `on` (network errors; never a refusal from Yahoo)."""
    def get(path: str) -> dict:
        for i in range(tries):
            try:
                return call(path)
            except on:
                if i == tries - 1:
                    raise
                sleep(pause)
    return get


def describe(e: BaseException) -> str:
    """What went wrong, in words safe to commit: the kind and an HTTP status, never Yahoo's response text."""
    if isinstance(e, ExportError):
        return str(e)
    kind = type(e).__name__
    # yahoo_api writes "<path>: 500 ...", "token endpoint 400: ..." or "Yahoo 401: ..."; the path itself holds the game key 470,
    # and Yahoo throttles with 999, so the number is taken from its place, not as the first 4xx in the text
    status = re.search(r"(?:endpoint|Yahoo|:)\s(\d{3})\b", str(e))
    what = {"YahooScopeError": "Yahoo says the app has no Fantasy Sports permission",
            "YahooAuthError": "Yahoo refused the token or the request (the token could not be refreshed, or the call failed)"}.get(kind)
    if what is None:
        what = "network error reaching Yahoo" if "requests" in type(e).__module__ else "unexpected error while reading Yahoo's answer"
    return f"{what} [{kind}{', HTTP ' + status.group(1) if status and kind.startswith('Yahoo') else ''}]"


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cfg, get, out: Path, when: str) -> bool:
    """Pull and write. True when every file was written; False when only meta.json says the pull failed."""
    try:
        files = pull(cfg, get)
    except Exception as e:  # noqa: BLE001 -- any failure is reported the same way: meta.json, no push
        dump(out / META, {"ok": False, "pulled_at_utc": when, "league": cfg.league_name, "error": describe(e),
                          "note": "The pull failed, so nothing was pushed. The other files are from the last pull that worked."})
        return False
    for name, obj in files.items():
        dump(out / name, obj)
    dump(out / META, {"ok": True, "pulled_at_utc": when, "league": cfg.league_name, "league_key": files["league.json"]["league_key"],
                      "team_key": files["roster.json"]["team_key"], "week": files["league.json"]["current_week"],
                      "counts": {"roster_players": len(files["roster.json"]["players"]),
                                 "standings_teams": len(files["standings.json"]["teams"]),
                                 "matchups": len(files["scoreboard.json"]["matchups"]),
                                 "available_players": len(files["available_players.json"]["players"]),
                                 "available_in_league": files["available_players.json"]["available_in_league"]},
                      "source": "Yahoo Fantasy Sports API, read-only"})
    return True


# ---------------------------------------------------------------- publishing

class PublishError(RuntimeError):
    pass


def _git(repo: Path, *args: str, env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=env, check=check)


def publish(repo: Path, out: Path, subdir: str, message: str, remote: str = "origin", branch: str = "main", tries: int = 3) -> str:
    """Commit this run's files as `subdir`/ on top of remote/branch and push. Returns the commit, or "" when nothing changed.

    Uses a private index, so the checkout's own index, branch and working tree are not touched, and the
    commit holds nothing but these files. Never forces: a push that loses a race is rebuilt on the new tip.
    """
    names = [n for n in (*DATA_FILES, META) if (out / n).exists()]
    if META not in names:
        raise PublishError("no meta.json to publish")
    last = ""
    for _ in range(tries):
        _git(repo, "fetch", "--quiet", remote, branch)
        base = _git(repo, "rev-parse", "FETCH_HEAD").stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
            _git(repo, "read-tree", base, env=env)
            # overwrite: only this run's files. -f because, once main holds an earlier run, each entry differs from both HEAD and the
            # file on disk, which a plain `rm --cached` refuses; with --cached nothing in the working tree is touched either way
            _git(repo, "rm", "-r", "-f", "--cached", "--quiet", "--ignore-unmatch", "--", subdir, env=env)
            for n in names:
                blob = _git(repo, "hash-object", "-w", "--no-filters", "--", str(out / n)).stdout.strip()
                _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{subdir}/{n}", env=env)
            tree = _git(repo, "write-tree", env=env).stdout.strip()
        if tree == _git(repo, "rev-parse", f"{base}^{{tree}}").stdout.strip():
            return ""
        commit = _git(repo, "commit-tree", tree, "-p", base, "-m", message).stdout.strip()
        push = _git(repo, "push", "--quiet", remote, f"{commit}:refs/heads/{branch}", check=False)
        if push.returncode == 0:
            return commit
        err = push.stderr or ""                             # read for its kind only: git can echo the remote URL here
        last = "rejected, main moved during the run" if ("rejected" in err or "fetch first" in err) else "failed"
    raise PublishError(f"push to {remote}/{branch} {last} on each of {tries} tries")


# ---------------------------------------------------------------- entry point

def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Export a Yahoo league to data/yahoo/<league>/ and, with --push, publish it to main.")
    ap.add_argument("--league", required=True)
    ap.add_argument("--creds-root", type=Path, default=ROOT, help="the folder holding .env and data/raw/yahoo/token.json")
    ap.add_argument("--out", type=Path, default=None, help="default: data/yahoo/<league>/ in this checkout")
    ap.add_argument("--push", action="store_true", help="commit the files onto origin/main and push")
    args = ap.parse_args(argv)

    from dotenv import load_dotenv

    from draftkit.config import Config
    from manager import yahoo_api

    when = now_utc()
    cfg = Config.load(ROOT / "config.yaml", league=args.league)
    subdir = f"data/yahoo/{cfg.league_name}"
    out = args.out or ROOT / subdir
    load_dotenv(args.creds_root / ".env")
    token = args.creds_root / "data" / "raw" / "yahoo" / "token.json"

    import requests

    def get(path: str) -> dict:
        return yahoo_api.get(path, token_path=token)

    get = retrying(get, (requests.ConnectionError, requests.Timeout))

    def no_creds(path: str) -> dict:                        # yahoo_api.get would answer from the synced copy: an export must not
        raise ExportError("no Yahoo credentials on this computer (client id, secret or token file missing)")

    if str(cfg.get("platform") or "").lower() != "yahoo":
        print(f"[yahoo-export] {cfg.league_name} is not a Yahoo league")
        return 2
    ok = run(cfg, get if yahoo_api.has_credentials(token) else no_creds, out, when)
    meta = json.loads((out / META).read_text(encoding="utf-8"))
    if not ok:
        print(f"[yahoo-export] {when} FAILED: {meta['error']}. Nothing pushed.")
        return 3
    print(f"[yahoo-export] {when} ok: week {meta['week']}, {meta['counts']['roster_players']} roster players, "
          f"{meta['counts']['standings_teams']} teams, {meta['counts']['matchups']} matchups, "
          f"{meta['counts']['available_players']} of {meta['counts']['available_in_league']} available players -> {out}")
    if not args.push:
        return 0
    try:
        commit = publish(ROOT, out, subdir, f"yahoo: {cfg.league_name} export {when}")
    except (PublishError, subprocess.CalledProcessError) as e:
        why = str(e) if isinstance(e, PublishError) else f"git {e.cmd[3]} failed"
        print(f"[yahoo-export] {when} pulled, NOT pushed: {why}")
        return 4
    print(f"[yahoo-export] {when} " + (f"pushed {commit[:10]} to main" if commit else "nothing changed, nothing pushed"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
