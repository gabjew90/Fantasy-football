# fantasy-football — the draft kit, the fantasy and props engines, and the chat skill

Multi-league since 2026-08-29: `config.yaml` holds globals, every league fact
lives in `leagues/<name>.yaml` (`--league <name>` / `DRAFTKIT_LEAGUE`).
Leagues on file: **Omnibeta Degens** (Sleeper, 12-team full PPR, 2 FLEX,
drafted 2026-08-23) and **Keefamania** (Yahoo, 10-team half PPR, 1 FLEX,
drafted 2026-09-05 — the procedure, now historical, is `docs/draft-day-runbook.md`). Decisions and their
evidence live in `DECISIONS.md`; this README is the map, not the record.

> **The in-season auto-manager's cron stack is retired (2026-10-08, DECISIONS
> #212).** It had no schedule since 2026-09-25 (DECISIONS #109) and
> duplicated the fantasy commands: use `nfl fantasy ...` (lineup, waiver,
> trade, scenario), through chat or `python nfl.py fantasy --help`. Props
> capture and grading (`props.yml`) still run on their schedule. `manager/`
> keeps only the Yahoo and consensus layer the fantasy commands import, and
> `python -m manager --league keefamania yahoo-sync` (`scripts/YAHOO SYNC.bat`).
>
> 5. Weekly projections auto-detect Sleeper publish state; until live they fall back to
>    season proj ÷ 16 with a visible banner. The matchup adjustment activates from
>    week 3 data (cap in config.yaml `inseason:`).

## What this repo is for (the user's call, 2026-11-29, DECISIONS #254)
- **In-season fantasy decisions for both leagues**: `nfl fantasy ...` from chat
  (`fantasy/`, the Yahoo and consensus layer in `manager/`, `core/`). On request;
  nothing for fantasy runs on a schedule.
- **Prop legs stay**: the calculator (`props/calc/`), the Sleeper line capture and
  the bet journal with its weekly grading. The next props work is logging every
  bet and the calculator's test against real lines (`props/tools/screen_order_2026.py`,
  the rerun DECISIONS #244 still owes), not new features.
- **The draft kit is parked until August**, with its validation loop intact.
- **The WR + TE and backup RB boards live in `boards/`** (DECISIONS #256): `src/` is
  byte for byte the files on their published source page, `backtest/` their two
  one-time checks. Their data and built pages are never committed: this repo is public
  and the route numbers are permitted for a private board only (`boards/README.md`).

## Quickstart

```bash
pip install -r requirements.txt

python -m draftkit verify     # re-verify every league fact against the Sleeper API
python -m draftkit players    # cache the Sleeper player universe (daily TTL)
python -m draftkit market     # FantasyPros ECR + FFC ADP, matched to Sleeper IDs
python -m draftkit dataset    # nflverse 2025 data -> usage metrics (Phase 2)
python -m draftkit tiers      # projections + VORP + tiers.csv + board.md (Phase 3)
python -m draftkit board      # pretty-print the tier board in the terminal

python -m draftkit simulate --slot 6   # dry-run a full draft through the tracker
python -m draftkit track               # live tracker (Phase 4)
python -m draftkit track --draft-id <mock_draft_id> --slot 3   # vs. a Sleeper mock lobby
```

**Before draft day** (Sleeper leagues): `me.username` lives in the league's
yaml (`leagues/<name>.yaml -> me:`), not here; re-run `market` + `tiers` the
morning of the draft (pulls are cached 12–24h); a Sleeper mock lobby plus
`track --draft-id <id>` shows the tracker against a live picks feed. For the
Yahoo league the procedure is `docs/draft-day-runbook.md` (bridge server +
in-page driver; picks through Yahoo's own client action, store-verified).

## What the pipeline produces

- `tiers.csv` — player, sleeper_id, pos, proj_pts, vorp, tier, cliff_flag,
  ecr, adp, adp_delta, plus usage metrics (WOPR, TPRR/YPRR-proxy, high-value
  touches).
- `board.md` — printable tier board. ⛰ marks a **cliff**: last player before a
  drop bigger than one standard deviation of the position's VORP gaps.
- Live tracker: strikes drafted players, top-3 remaining per position,
  roster-need tracking against QB/2RB/2WR/TE/2FLEX/K/DEF/5BN, ADP-faller
  alerts (≥12 picks = one full round), and a cliff-vs-wait call computed from
  which specific rosters pick between your picks and what they still need.

## Verified league facts (2026-08-19, re-checkable via `verify`)

- Snake, 15 rounds, 60s timer, 12 teams, no third-round reversal, CPU
  autopick on timeout.
- Scoring: 1.0/rec, 0.04/pass yd, 4 pass TD, −1 INT, 0.1 rush/rec yd,
  6 rush/rec TD, −2 fumble lost. No TE premium.
- Roster: QB, 2RB, 2WR, TE, 2FLEX (RB/WR/TE), K, DEF, 5 BN.
- **Correction to the handoff doc: the league HAS 1 IR slot** (Out/Doubtful/
  Suspended/PUP eligible). A late-round stash of an injured starter is
  therefore playable — it doesn't burn a bench spot once the player is out.
- Draft order is finalized for 11/12 teams (roster 12 → slot 6 unclaimed).

## Design decisions & departures from the handoff plan

Where I deviated, and why:

1. **You don't need to upload a FantasyPros CSV to get started.**
   DynastyProcess mirrors FantasyPros redraft-PPR ECR (refreshed several times
   a week; the current pull is 4 days old) and FantasyFootballCalculator's
   public API supplies real 12-team PPR ADP from ~7k August drafts. Both are
   pulled automatically. A CSV at `data/external/fantasypros.csv` still
   overrides ECR if you want same-morning expert ranks.
2. **ID matching is map-first, fuzzy-second.** The DynastyProcess ID map links
   FantasyPros ↔ Sleeper ↔ nflverse (gsis/pfr) for ~4.7k players, so fuzzy
   name matching (Jr./III suffixes, D/ST naming) is only the fallback. Current
   unmatched count across 505 ECR rows: 2 (both irrelevant depth players).
3. **Projection = blend, with the model share configurable.** Pure
   2025-production projections can't see rookies, team changes, or injuries;
   pure market projections have no edge. The model share (alpha) is set by
   player type, not one number: 0.65 for stable veterans (12+ games, same
   team), 0.40 for new-team players and rookies, 0.55 otherwise, and WR is
   capped at 0.20 because two seasons of backtest made every step above zero
   worse there. The model half is 2025 league-scored PPG, shrunk by games
   played, adjusted by a within-position regression on WOPR + high-value
   touches, then role-gated (a depth-chart backup the market also ranks as a
   backup is scaled to his expected share of starting weeks). The market half
   is a per-position log-curve fit of projection vs. ECR. Players with no
   2025 data are 100% market-implied
   and labeled `proj_source=market_implied` in tiers.csv — treat those tiers
   as market consensus, not model insight. K/DEF are always market-implied by
   ECR rank with a deliberately flat spread (they're near-fungible; the small
   VORP keeps them out of recommendations until round 14, which is also hard-coded).
4. **TPRR/YPRR are proxy-derived and flagged.** nflverse route participation
   data ended after 2023, so routes ≈ offensive snaps × team dropback rate
   (`routes_proxy=true` in tiers.csv). If you get PFF/FantasyPoints exports,
   `data/external/overrides.csv` (sleeper_id, proj_pts) merges straight into
   the tier build.
5. **Recommendation engine has a hard roster-legality constraint.** Naive
   VORP-max never drafts a QB in a 1-QB league (bench WRs out-VORP QB12 all
   day). The tracker escalates unfilled dedicated-slot needs by round and
   switches to needs-only once remaining picks = open starter slots. The
   `simulate` command was added precisely because this class of bug only shows
   up over a full 15-round draft, not in unit tests.
6. **Replacement baselines are per league** (`leagues/<name>.yaml ->
   replacement_baselines`), derived from the league's format at onboarding
   and never copied between leagues (Omnibeta RB40/WR60/QB12/TE12;
   Keefamania settled by bake-off, DECISIONS 2026-09-01 #4).

## Strategy notes the numbers currently support

- 13 skill picks for 8 skill starters + 5 bench: startable depth > lottery
  tickets, but the IR slot (see above) makes exactly one injury stash free.
- TE and QB cliffs are steep this year: after the top-2 TEs the position falls
  off hard (tier 3 is a 40+ point drop), while QB tier 3 is deep — the model
  consistently waits on QB into rounds 7–9 and it costs almost nothing.
- The 60s clock + CPU autopick means the tracker's precomputed
  recommendations matter: everything renders instantly from tiers.csv; there
  are no network or model calls in the on-clock path.

## Testing

```bash
venv/Scripts/python.exe -m pytest tests props/tests props/tests_ci -q   # the full suite (must pass before a merge; ~4 min)
python -m draftkit simulate --slot 6   # full-draft dry run through the real tracker code
```

## Operating notes

- Sleeper leagues launch draft day with `scripts/DRAFT DAY.bat`; Yahoo leagues follow `docs/draft-day-runbook.md` (bridge server + in-page driver).
- `git config core.hooksPath .githooks` is required once per clone: the pre-commit hook is the guard that keeps `state/*.json` commits and code commits apart.
- `scripts/ADP DIFF.bat` and `scripts/YAHOO SYNC.bat` are meant for Windows scheduled tasks on the laptop, not for the repo. On 2026-11-29 the laptop had one such task registered, `draftkit yahoo sync`, and it was disabled. YAHOO SYNC keeps the committed Yahoo copy the fantasy commands read on a host without Yahoo credentials. `scripts/SEASON BRIEFS.bat` and the `python -m draftkit` brief commands (`waiverbrief`, `lineupbrief`, `earlycheck`) were deleted on 2026-11-29 (DECISIONS #254): they were a second path to what `nfl fantasy lineup / waiver` answer. `python -m draftkit seasonrefresh` stays: it records each week's points and prints the three-lens scoreboard. `scripts/VEGAS REFRESH.bat` was deleted with the cron stack (DECISIONS #212).
- `scripts/YAHOO EXPORT.bat` (Windows task `draftkit yahoo export`, registered later the same day, 11:00 and 13:00 UTC = 7 PM and 9 PM Hong Kong) runs `scripts/yahoo_export.py` from the folder kept for it, `Desktop\ff-yahoo-export`: it pulls Keefamania from the Yahoo API and pushes `data/yahoo/keefamania/` (`league.json`, `roster.json`, `matchup.json`, `standings.json`, `scoreboard.json`, `available_players.json`, `meta.json`) to main, and nothing else. The credentials stay in the main checkout's `.env` and token file. A failed pull writes `meta.json` with `ok: false` locally and pushes nothing (DECISIONS #255).

Repo layout: `nfl.py` (the one CLI chat runs: `nfl.py fantasy ...` and
`nfl.py props ...`), `CHAT.md` (the chat contract), `core/` (the one data
layer -- fetch, IDs, scoring, the model registry -- and the props question
tools), `fantasy/` (the in-season fantasy commands: player, swap, roster,
lineup, waiver, trade, scenario), `props/` (the props engine in
`props/engine/`, its historical record and the bet journal; see
`props/README.md`), `skill/` (the chat skill's release files, lock and
build), `draftkit/` (pipeline + tracker modules), `manager/` (the Yahoo
and consensus layer under `fantasy/`, state in `state/`), `scripts/` (the Yahoo
draft rig — bridge server, in-page driver, pre-rank driver — and the
validation harness: replays, backtest, gates), `experiments/` (one-off
studies, outputs gitignored, promoted or deleted within 30 days; empty since
2026-11-29, DECISIONS #254),
`leagues/*.yaml` (league facts), `config.yaml` (globals only), `tests/`,
`data/raw` (API caches, gitignored), `data/processed` (intermediates,
gitignored), `tiers*.csv` + `board*.md` (deliverables, committed),
`reports/` (generated artifacts), `docs/` (plans and runbooks;
`docs/archive/` is history), `DECISIONS.md` (the record).

## Auto-manager (retired 2026-10-08)

The in-season auto-manager's cron stack -- `weekly.yml` (planner, waiver
brief, scout, lineup backstop, healthcheck), `gate.yml` (the 15-minute check
gate) and the `python -m manager gate / cron / --module` entrypoints, with the
GitHub-Issue delivery behind them -- was retired on 2026-10-08 (DECISIONS
#212, the user's call). It had run only when dispatched by hand since
2026-09-25 (DECISIONS #109), and the fantasy commands answer the same
questions: use `nfl fantasy ...` (`lineup`, `waiver`, `trade`, `scenario`).
The last commit with the cron stack is b2341d3; git history is the undo.

What stays in `manager/` is what the fantasy commands import: the Yahoo API
client, sync and league source (`yahoo_api`, `yahoo_sync`, `yahoo_context`,
`yahoo`), the league context (`context`), the rest-of-season consensus and
FantasyPros feeds (`consensus`, `fantasypros`), the state store and the
decision ledger (`store`, `ledger`, `provenance`). The trade radar and its
pricing (`trade_radar`, `marginal`, `market`, `ecr`, `waiver_brief`, `faab`,
`usage`, `age_decay`) went with it: no trade search is needed (the user's
call); `nfl fantasy trade` scores a named trade. One entrypoint is left:

```
python -m manager --league keefamania yahoo-sync   # pull Yahoo into state/keefamania/yahoo/
```
