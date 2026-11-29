# Repo rules

## What the repo is for (the user's call, 2026-11-29, DECISIONS #254)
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
  one-time checks. A change is made here, reviewed, then published to the source page
  so the two stay identical. Their data and built pages are never committed: this repo
  is public and the route numbers are permitted for a private board only
  (`boards/README.md`).

## League configuration (multi-league since 2026-08-29)
- `config.yaml` holds GLOBALS only (projection knobs, engine sims, paths,
  in-season manager settings). Every league fact — league_id, draft_id,
  baselines, pool sizes, guardrails, tiers knobs, tilts, verify
  expectations — lives in `leagues/<name>.yaml`.
- League selection: `--league <name>` / `DRAFTKIT_LEAGUE` / `default_league`.
  The league file deep-merges OVER globals; a missing league file is a loud
  error, never a silent fallback.
- **Omnibeta is the example league** (drafted 2026-08-23, in season). Add a
  new league with `python -m draftkit onboard <league_id>` — baselines are
  DERIVED from the league's format, never copied between leagues.
- `python -m draftkit --league <name> verify` diffs live Sleeper facts
  against the league yaml's `expected:` block and exits nonzero on mismatch.

## Engineering
- Windows host: file I/O is always `encoding="utf-8"`; console output goes
  through the UTF-8 reconfigure in cli.main.
- Tests run with `venv/Scripts/python.exe -m pytest tests props/tests props/tests_ci -q`
  and must pass before any merge to main. Reports in `reports/` are generated
  artifacts.
- **A code review after every major piece of work, before its PR merges.**
  Run the code-review skill (high) on the branch diff, report the findings,
  fix them or say why not, and re-report their outcomes. A run of small
  follow-up PRs is reviewed together at the latest when the run ends. The
  user's standing rule (2026-09-26): it is not skipped for being a "small"
  or "chat-only" change.
- **Every new script, and every script it changes or depends on, goes through
  the code-review skill before it is used** -- before any long test, backtest,
  grid or selection run reads its output, and before it ships. A hand read or
  an inline check is not a substitute. Any load-bearing script the engine or
  the chat skill relies on that has NOT been through the skill is flagged to
  the user as a risk until it has (the user's standing rule, 2026-10-06).
- **An analysis the user bets on is verified before it is delivered** (the user's rule after
  the 2026-10-08 expert review, DECISIONS #215): a props read or any written analysis built on
  engine output goes through a verification pass -- a separate agent re-derives every number
  and claim from the engine report and the official sources (arithmetic, each player's own
  rows, injuries against the official report) and lists mismatches, which are fixed before the
  user sees it. The user's approval is not the check.
- **Diagnose before solutioning**: for any bug, error or review finding, verify it, classify its
  root cause (code / process / weak rule) and group by cause before proposing fixes.
- The in-season auto-manager's cron stack is retired (2026-10-08, DECISIONS
  #212): fantasy decisions go through `fantasy/` (`nfl fantasy ...`), and
  `props.yml` is the only scheduled workflow. The draft kit's waiver, lineup and
  early-games briefs went the same way (2026-11-29, DECISIONS #254):
  `draftkit/context.py` (was `briefs.py`) keeps the league loader `fantasy/` uses.
- **The Keefamania export runs on this laptop, not in Actions** (DECISIONS #255): the Windows task
  `draftkit yahoo export` runs `scripts/YAHOO EXPORT.bat` from `Desktop\ff-yahoo-export` at 11:00 and
  13:00 UTC (7 PM and 9 PM Hong Kong) and pushes only `data/yahoo/keefamania/` to main. That folder is
  a worktree kept for the job: do not develop in it. It borrows the main checkout's venv, `.env` and
  Yahoo token. `data/yahoo/` is machine-written, like `state/`: never commit it with code.
- Draft-engine changes ship behind the validation loop in
  docs/plans/2026-08-29-draft-engine-v2-plan.md — CLV, historical sim,
  input accuracy. Props-engine changes ship through pre-registered rounds
  judged on reports/scoreboard.md (DECISIONS #188), with the four-seed rule
  (#202). Self-graded boards validate nothing.

## Architecture (consolidation since 2026-09-24)
The plan is docs/plans/2026-09-24-consolidation-plan.md. tests/test_core_guardrails.py
enforces the structural rules in CI (the fetch and scoring ratchets, registry
completeness, experiment expiry). The rest -- replace rather than add, knobs in
yaml, promotion on a measured delta -- are review rules: no test catches them,
so the PR review must.
- **One data layer.** nflverse, Sleeper, the ID map and prop lines are read
  through `core.fetch` (age-checked, recorded in a `core.manifest.Manifest`).
  Players are joined by ID through `core.ids`, never by name alone. Fantasy
  points come from `core.scoring` and the league yaml. A new module that
  fetches or scores on its own fails CI; the allowlists of old offenders may
  only shrink. `boards/` is the one stated exception (DECISIONS #256): it fetches and
  scores on its own so the same files run from its source page, and it stays a leaf,
  imported by nothing (`tests/test_boards_layout.py`).
- **Every model and projection source is registered** in `core/registry.py`
  with a status (live / provisional / shadow / deprecated) and its evidence.
  No evidence, no `live`. `provisional` says why and what would validate it.
- **Improve by replacing, not adding.** A new version of a model goes in the
  same place behind the same interface, runs in `shadow`, and is promoted only
  on a measured harness delta; the old version is deleted in the promoting PR.
  A methodology overhaul starts with a short design note naming the hypothesis
  and the metric. Knobs live in yaml, so a re-tune is a config diff plus a report.
- **No parallel engines.** One-off studies go in `experiments/` (outputs
  gitignored) and are promoted or deleted within 30 days. The folder is empty
  since 2026-11-29 (DECISIONS #254). A study that passes its date fails the
  suite, but the suite runs only on pull requests, so act on the date: seven
  studies sat expired for three weeks unseen.
- **The calculator is the primary NFL prop tool; the engine is dormant** (DECISIONS #234,
  replacing #232's recorded exception). `props/calc/`, the parlay-leg calculator
  (docs/plans/2026-10-10-parlay-leg-calculator.md), answers prop legs and Power Play
  entries in rushing yards, receptions, receiving yards and passing yards, in chat and here.
  `props/engine/` stays in the repo, unedited: it is used only when the user asks for it by
  name, or for what the calculator does not cover (anytime touchdowns, rushing + receiving
  yards, the fantasy teammate-out scenario), always labelled engine output, untested against
  real lines. It still runs on schedule (props.yml), unchanged, ONLY to write the record's
  Sleeper lines (props/record/lines); the calculator's own capture replaces that at the
  engine's retirement, not before. The calculator never imports the engine (a test enforces it).
- **One chat skill, harness only.** `nfl-research` fetches the release that
  `nfl.lock.json` names (files defined in `skill/release.py`), places the
  credentials and reads `CHAT.md`, which holds the routing and output rules.
  A change reaches chat only with a new `nfl-v*` tag and a lock bump
  (`python skill/release.py write-lock --tag nfl-vX.Y` on the branch; after
  the merge, `python skill/release.py cut-tag` on main, which tags only a
  commit that matches the lock, then push the tag). CI checks the lock
  against its tag. The user builds the .skill (`skill/build.py`) because it
  carries their credentials; Claude Code never does.

## Record integrity
- `date_checked` on an override means the FACT was verified against a dated
  source on that date. Not edited, ported, or rescaled. Rows are `candidate`
  (inert) until re-verified fresh.
- The validation harness — CLV retro, replay, three-lens scoreboard
  (`python -m draftkit seasonrefresh` prints it),
  byte-identical checks on informational modules, the DATA MISSING degrade
  pattern — is never cut for simplicity. It is the reason defects get caught
  cheaply, and twice it has been the harness itself that was wrong.
- Measure before cutting, not after deciding to cut. A predicted delta is not
  a measured one.
