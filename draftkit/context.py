"""League context: live league state for the fantasy commands.

`build_context` reads the league, rosters, matchups and weekly projections through a source
(Sleeper here, Yahoo in manager/yahoo_context.py) and returns the one dict fantasy/ and manager/
work from. `record_actuals` and `scoreboard` keep the three-lens scoreboard (draftkit/lenses.py)
fed and printable: `python -m draftkit seasonrefresh`.

Everything degrades: missing weekly projections fall back to season/16 with a visible banner, and
any failed fetch lands in `stale` while the context is still built from last-good data.

Until 2026-11-29 this file was draftkit/briefs.py and also wrote the waiver, lineup and early-games
briefs. Those were a second path to answers `nfl fantasy lineup / waiver` give, and went with
DECISIONS #254.
"""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl

from . import seasondata, weekly
from .lenses import scoreboard_md
from .shape import shape_for
from .sleeper import SleeperClient, resolve_my_roster

POS_OK = ("QB", "RB", "WR", "TE", "K", "DEF")


def _season_cfg(cfg) -> dict:
    # "inseason" since 2026-08-29: the block's old name `season:` shadowed the
    # season-year scalar (YAML last-key-wins) and broke every int(cfg["season"]) caller
    return cfg.get("inseason", cfg.get("season", {})) or {}


# How old the Sleeper player file may be in season before it is refetched.
# It carries injury_status; the trade radar and the waiver brief both read it.
INSEASON_PLAYERS_MAX_AGE = 3 * 3600


# Sleeper's IR slot always takes these designations; Out and Doubtful join
# only when the league's reserve_allow_* flags say so.
RESERVE_BASE = ("IR", "PUP", "COV", "NA")


def reserve_statuses(settings: dict) -> tuple[str, ...]:
    """Injury statuses a player may hold in an IR slot, in Sleeper's vocabulary.

    The old rule was the two flags OR ("Out",): it left "IR" itself out, so
    a genuinely IR-designated player sitting in the IR slot was reported as
    an invalid roster ("you MUST move him off IR"). Omnibeta never showed it
    because its reserve slot was empty; Keefamania's first dry run flagged
    both of its IR stashes. A platform may hand over the list directly
    (`settings["reserve_allow"]`, which Yahoo does).
    """
    explicit = settings.get("reserve_allow")
    if explicit:
        return tuple(str(s) for s in explicit)
    allow = list(RESERVE_BASE)
    for status, flag in (("Out", "reserve_allow_out"), ("Doubtful", "reserve_allow_doubtful")):
        if settings.get(flag):
            allow.append(status)
    return tuple(allow)


class SleeperSource:
    """The league-side reads build_context needs, from Sleeper.

    THE PLATFORM SEAM. Everything else in build_context -- the player
    universe, weekly projections, schedule, byes, defense quality, the
    prorate -- is NFL-wide and platform-free; only these seven reads know
    which site hosts the league. manager/yahoo_context.YahooSource answers
    the same seven from Yahoo's API in Sleeper's shapes, so every module
    downstream (waivers, lineup, injuries, scout, trade watch) runs
    unchanged for either league.
    """
    platform = "sleeper"

    def __init__(self, cfg, client: SleeperClient | None = None):
        self.cfg = cfg
        self.client = client or SleeperClient(cfg.path("raw"))

    def league(self) -> dict:
        return self.client.league(self.cfg.league_id)

    def rosters(self) -> list[dict]:
        return self.client.league_rosters(self.cfg.league_id)

    def users(self) -> dict[str, str]:
        return {str(u["user_id"]): u.get("display_name", "?")
                for u in self.client.league_users(self.cfg.league_id)}

    def resolve_me(self, users: dict, rosters: list[dict]) -> tuple[dict, dict]:
        return resolve_my_roster(self.cfg, users, rosters, self.client)

    def injury_overlay(self) -> dict[str, str]:
        """Platform injury designations that outrank the NFL-wide feed. Sleeper
        IS the NFL-wide feed, so nothing to add."""
        return {}

    def matchups(self, week: int) -> list[dict]:
        return client_matchups(self.client, self.cfg.league_id, week)

    def transactions(self, week: int) -> list[dict]:
        return get_transactions(self.client, self.cfg.league_id, week)


def build_context(cfg, week: int | None = None, source=None, write_state: bool = True) -> dict:
    """One fetch pass; every downstream brief reads from this dict.

    `week` overrides the live NFL week. It exists so a week-dependent change
    (the rest-of-season prorate, the matchup layer) can be rendered and read
    today instead of waiting for the calendar to reach the interesting part of
    the season. Callers that pass it must be interactive: pinning the live
    manager to a stale week would be worse than the bug it is testing.

    `source` answers the league-side reads (SleeperSource by default; see the
    class for the seam). The Sleeper client is still needed for the NFL-wide
    player universe whichever platform hosts the league.
    """
    stale: list[str] = []
    source = source or SleeperSource(cfg)
    client = getattr(source, "client", None) or SleeperClient(cfg.path("raw"))
    state = seasondata.nfl_state()
    season, week_live = state["season"], state["week"]
    preseason = state["season_type"] != "regular"
    if preseason:
        week_live = 1
    week = week_live if week is None else int(week)
    if week != week_live:
        stale.append(f"week PINNED to {week} (live week is {week_live})")

    league = source.league()
    scoring = league["scoring_settings"]
    budget = int(league["settings"].get("waiver_budget", 100))
    reserve_allow = reserve_statuses(league["settings"])
    # Starting lineup shape from data. The literals this replaces were
    # Omnibeta facts, so any other league had its lineup optimised into the
    # wrong number of starters (draftkit/shape.py).
    shape, shape_warnings = shape_for(cfg, league)
    stale += shape_warnings
    rosters = source.rosters()
    users = source.users()
    # Identity is asserted, never guessed. The old rule fell back to rosters[0]
    # on a display-name miss and every module downstream then said "your
    # lineup" about a stranger's team (draftkit/sleeper.py resolve_my_roster).
    my_roster, identity = source.resolve_me(users, rosters)

    # In season the player file is the injury feed. A day-old copy is a
    # day-old injury report: on 2026-09-10 it priced A.J. Brown as healthy
    # while Sleeper had him Out. Preseason keeps the daily TTL.
    players = client.players(max_age=None if preseason else INSEASON_PLAYERS_MAX_AGE)
    injury = seasondata.injury_map(players)
    # The hosting platform's own designation decides its IR slots; where it
    # speaks it outranks the NFL-wide feed (Yahoo IR/IR-R/PUP-R on Keefamania).
    injury.update(source.injury_overlay())
    schedule = seasondata.load_schedule(cfg, int(season))
    week_byes = seasondata.byes(schedule, week)
    early = seasondata.early_games(schedule, week)

    tiers = pl.read_csv(cfg.scoped(cfg.root / "tiers.csv"), infer_schema_length=2000)
    trow = {str(r["sleeper_id"]): r for r in tiers.iter_rows(named=True)}

    weekly_proj = seasondata.weekly_projections(scoring, season, week)
    fallback = weekly_proj is None

    # defense quality (post-v2 item 2): real opponent adjustment, shrunk hard
    # early. None -> DATA MISSING banner, never a null adjustment.
    from . import defense as defense_mod
    scfg_early = _season_cfg(cfg)
    shrink_k = float(scfg_early.get("matchup_shrink_weeks", 5))
    matchup_cap = float(scfg_early.get("matchup_cap", 0.10))
    pa = defense_mod.points_allowed(int(season), scoring, through_week=max(0, week - 1))
    if pa is None:
        stale.append("defense quality (no completed weeks yet)")
    opp_of = {}
    try:
        for r in schedule.filter(pl.col("week") == week).iter_rows(named=True):
            opp_of[r["team"]] = r["opp"]
    except Exception:  # noqa: BLE001
        pass

    scfg = _season_cfg(cfg)

    # Rest-of-season values shrink with the calendar (knob inseason.ros_prorate).
    # last_week is the CHAMPIONSHIP week, not week 18: points scored after the
    # league has crowned a winner buy nothing, so a week-10 claim is priced for
    # the title run and not for the calendar year.
    playoff_start = int((league.get("settings") or {}).get("playoff_week_start", 15))
    last_week = playoff_start + _playoff_rounds(league) - 1
    prorate_ros = bool((scfg.get("ros_prorate") or {}).get("enabled", True))
    weeks_left = weekly.weeks_remaining(week, last_week)

    def base_pts(pid: str) -> float:
        if weekly_proj and pid in weekly_proj:
            return weekly_proj[pid]
        r = trow.get(pid)
        return (r["proj_pts"] or 0.0) / 16.0 if r else 0.0

    def player_row(pid: str) -> dict | None:
        p = players.get(pid)
        if not isinstance(p, dict):
            return None
        pos = {"DST": "DEF"}.get(p.get("position"), p.get("position"))
        if pos not in POS_OK:
            return None
        team = p.get("team") or (trow.get(pid) or {}).get("team")
        status = injury.get(pid, "")
        ratio = defense_mod.allowed_ratio(pa, opp_of.get(team, ""), pos, shrink_k)             if pa is not None else None
        mult = weekly.matchup_mult(ratio, week, matchup_cap, shrink_k) if ratio else 1.0
        wk = weekly.compose(base_pts(pid), mult, 0.0, status)
        if team in week_byes:
            wk = 0.0
        name = f"{p.get('first_name','')} {p.get('last_name','')}".strip() or pid
        t = trow.get(pid) or {}
        # THE FALLBACK BASE MUST BE UNADJUSTED.
        #
        # This read `wk * 16`, and `wk` already carries the matchup
        # multiplier, the injury discount and the bye zeroing. consensus.apply
        # then divides the consensus mean by that base and multiplies `weekly`
        # back by the result, so the algebra collapses to
        #     weekly = wk * (mean / (wk * 16)) = mean / 16
        # and the opponent adjustment is cancelled exactly. Off-board players
        # are the whole deep wire, so every streamer arrived matchup-blind and
        # was then ranked beside rostered players whose adjustment survived.
        season_ros = float((t.get("proj_pts") or base_pts(pid) * 16) or 0.0)
        return {"sleeper_id": pid, "name": name, "pos": pos, "team": team,
                "weekly": round(wk, 2), "status": status,
                "matchup_mult": round(mult, 3), "opp": opp_of.get(team),
                # ros is what is STILL AHEAD; ros_season is the untouched
                # season total, kept by name for the one consumer that is
                # honestly on a season scale (the FAAB value cap).
                "ros": round(weekly.ros_prorate(season_ros, week, last_week)
                             if prorate_ros else season_ros, 1),
                "ros_season": round(season_ros, 1),
                "backs_up": t.get("backs_up"), "stdev": 5.0}

    roster_players: dict[int, list[dict]] = {}
    for r in rosters:
        rows = [player_row(str(pid)) for pid in (r.get("players") or [])]
        roster_players[int(r["roster_id"])] = [x for x in rows if x]

    try:
        matchups = source.matchups(week)
    except Exception:  # noqa: BLE001
        matchups, _ = [], stale.append(f"week-{week} matchups")

    txns: list[dict] | None = None
    try:
        txns = source.transactions(week)
        # write_state=False: a read-only caller (the `nfl fantasy` commands, and
        # any chat run) must not append to the tracked transactions log
        if write_state:
            seasondata.append_transactions(cfg, txns)
    except Exception:  # noqa: BLE001
        stale.append("transactions")
    # A source's own warnings (a scoring block that disagrees with the yaml,
    # a roster name that did not resolve) ride the stale banner: they are
    # facts about the inputs the reader must see before the numbers.
    stale += list(getattr(source, "notes", []) or [])
    # WARNINGS ARE NOT NOTES. `stale` is the report's banner, which the
    # delivered text deliberately drops; a warning is a fact that can make
    # the ADVICE wrong (a roster copy old enough to be missing a move), so
    # it travels separately so a renderer can put it in the message (the
    # retired manager.phone did).
    warnings = list(getattr(source, "warnings", []) or [])

    return {
        "cfg": cfg, "scfg": scfg, "client": client, "state": state, "week": week,
        "source": source, "platform": getattr(source, "platform", "sleeper"),
        "transactions": txns, "faab": budget > 0, "data_warnings": warnings,
        "preseason": preseason, "fallback": fallback, "stale": stale,
        "league": league, "budget": budget, "reserve_allow": reserve_allow,
        "rosters": rosters, "roster_players": roster_players, "users": users,
        "my_roster": my_roster, "identity": identity, "players": players, "injury": injury,
        "last_week": last_week, "weeks_left": weeks_left, "ros_prorated": prorate_ros,
        "shape": shape, "slots": shape.slots,
        "flex_slots": shape.flex_slots, "flex": shape.flex,
        "schedule": schedule, "byes": week_byes, "early": early,
        "matchups": matchups, "player_row": player_row, "trow": trow,
    }


def client_matchups(client, league_id: str, week: int) -> list[dict]:
    from .sleeper import BASE, get_json
    return get_json(f"{BASE}/league/{league_id}/matchups/{week}") or []


def get_transactions(client, league_id: str, week: int) -> list[dict]:
    from .sleeper import BASE, get_json
    return get_json(f"{BASE}/league/{league_id}/transactions/{max(1, week)}") or []


def _playoff_rounds(league: dict) -> int:
    """Bracket rounds from the playoff field, so the championship week can be
    derived rather than assumed. A 6-team field is three rounds (two byes), a
    4-team field two. Falls back to three, the Sleeper default shape."""
    n = int((league.get("settings") or {}).get("playoff_teams", 6) or 6)
    rounds = 0
    while (1 << rounds) < max(2, n):
        rounds += 1
    return max(1, rounds)


def _actual_points(cfg, users_by_roster) -> dict[str, float]:
    path = Path(cfg.path("processed")) / "season" / "actuals.jsonl"
    if not path.exists():
        return {}
    totals: dict[str, float] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        name = users_by_roster.get(int(e.get("roster_id", 0)))
        if name:
            totals[name] = totals.get(name, 0.0) + float(e.get("points", 0))
    return totals


def record_actuals(ctx) -> int:
    """Persist finalized matchup points (called on refresh after each week)."""
    if ctx["preseason"] or ctx["week"] <= 1:
        return 0
    from .sleeper import BASE, get_json
    cfg = ctx["cfg"]
    path = Path(cfg.path("processed")) / "season" / "actuals.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
                seen.add((e["week"], e["roster_id"]))
            except (ValueError, KeyError):
                continue
    added = 0
    for w in range(1, ctx["week"]):
        ms = get_json(f"{BASE}/league/{cfg.league_id}/matchups/{w}") or []
        with open(path, "a", encoding="utf-8") as f:
            for m in ms:
                key = (w, int(m["roster_id"]))
                if key not in seen and m.get("points") is not None:
                    f.write(json.dumps({"week": w, "roster_id": int(m["roster_id"]),
                                        "points": m["points"]}) + "\n")
                    added += 1
    return added


def _users_by_roster(ctx) -> dict[int, str]:
    return {int(r["roster_id"]): ctx["users"].get(str(r.get("owner_id")), "?")
            for r in ctx["rosters"]}


def scoreboard(ctx) -> str:
    """The three-lens scoreboard for this league, from the weekly points `record_actuals` saved."""
    return scoreboard_md(_actual_points(ctx["cfg"], _users_by_roster(ctx)), ctx["cfg"])
