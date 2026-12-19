# Auto-Manager build decisions

Judgment calls made during the one-pass build, per the spec's "make the call,
document it, keep going."

## Platform
- **Python 3.10, not 3.11+.** The existing repo venv is 3.10.10 and every library
  used supports it; nothing 3.11-only is needed. Rebuilding the venv mid-season
  risks the draft-era toolchain for zero functional gain. `tzdata` added for
  Windows zoneinfo.
- **Runtime is GitHub Actions (rev 2)** — the rev-1 resident scheduler
  (APScheduler + Windows launcher + systemd unit) was built and then deleted
  when the modified spec landed; workflows in `.github/workflows/` are the
  only runtime now.
- **Same repo, new `manager/` package.** The spec says single repo; draftkit
  already owns Sleeper caching, the schedule parquet, league-scored weekly
  projections with placeholder fallback, lineup math, and ROS values (tiers.csv).
  Manager reuses those as a library and owns everything decision/delivery/scheduling.

## Delivery (rev 3 — GitHub Issues, user's call, 2026-08-27)
- **Primary backend is GitHub Issues, zero secrets**: github-actions[bot]
  opens an issue per event, @mentions the owner (mentions always notify:
  email + GitHub-app push), updates are comments on the same issue. The
  user pointed at this pattern from a prior repo; it beats SMTP here — no
  app password to mint/rotate, mobile push for [ACT NOW] alerts, and the
  issue list doubles as a decision log. Trade-off: GitHub prepends
  "[repo]" to notification subjects; the instruction still fits.
- Issues stay open (auto-closing would fire a second notification per
  event). Close them from the email/app if the list bothers you.

## Delivery (rev 2 — SMTP, superseded but kept as fallback)
- **Gmail SMTP** (`smtplib` stdlib, SSL 465) with app password; multipart
  plain+HTML via a tiny markdown converter — no email library dependency.
  Threading: the stored Message-ID is sent as In-Reply-To on updates, so an
  evolving event stays one thread. Content-hash idempotency is delivery-backend
  agnostic and survived the Discord->email swap unchanged.
- Missing SMTP secrets degrade to stdout with a banner (never crash); dry-run
  prints. Briefs also land in `reports/manager/` (untracked working copies).

## Module 0
- **Slate** = a distinct kickoff datetime (PT) among games involving my rostered
  teams or my current opponent's rostered teams. Inactives = kickoff − 90 min;
  the per-slate check fires at inactives + 10 min.
- **Plan pass rule**: for each day with a relevant slate, one lineup plan pass at
  (earliest inactives that day − 60 min), floored at 4:00 AM PT. A normal Sunday
  (10:00 AM PT slate) lands exactly at the spec's ~7:30 AM PT; a 6:30 AM PT
  international kickoff pulls it to 4:00 AM PT; the Wednesday opener gets its own
  Wednesday pass. This generalizes "earlier on international weeks" to every
  schedule quirk.
- **Missing gametime** in the schedule feed defaults to 1:00 PM ET with a logged
  warning (has not occurred in the 2026 REG schedule).

## Module 1
- **FAAB budgets**: authoritative number is the roster's `waiver_budget_used`
  field; transaction-history reconstruction (summed winning waiver bids) runs as
  a cross-check and powers the per-rival spend detail. A mismatch is reported in
  the brief rather than silently resolved (field wins).
- **Carries inside the 10 / route participation / YPRR** are not in free nflverse
  weekly data. The brief uses snap %, target share, targets, carries, receiving
  yards week-over-week and prints `DATA MISSING: inside-10 carries, routes (not
  in free nflverse weekly data)` per the degrade-gracefully rule.
- **Add ranking** blends: contingency class (inherits an injured starter's role),
  Sleeper trending count (24 h), usage deltas, ROS value from tiers.csv, and my
  positional need over the next 3 bye weeks. Weights in `manager/waiver_brief.py`.

## Module 3
- **Vegas thresholds** per spec: implied team total ≥ 24 → ×1.05, < 18 → ×0.95
  (single 5% notch; anything larger would double-count what projections already
  price in). No `ODDS_API_KEY` → `DATA MISSING: Vegas lines` and no adjustment.

## Module 4
- **Weekly positional stdev assumptions** (points, full PPR): QB 7.0, RB 6.0,
  WR 6.5, TE 5.0, K 4.5, DEF 6.0. Win probability = P(margin > 0) under a normal
  with variance = sum of both lineups' player variances. These are conventional
  fantasy-variance figures, not fitted; revisit once 2026 actuals accumulate.
- Ceiling/floor mode: |projected margin| ≥ 10 flips coin-flip decisions
  (underdog → ceiling, favorite → floor); otherwise projection decides.

## Module 5
- **Veto-risk flag**: offer/ask FantasyCalc value ratio below 0.7 (either
  direction) → "may draw veto votes." Crude by design; the spec forbids building
  a valuation model.
- **Seller window**: after week 5, a team below .500 AND ≥ 2 games out of the
  6th seed.
- **Desperation event**: a rival's optimal-lineup starter freshly Out/IR where I
  roster a same-position player worth 60–140 % of the downed starter (the
  "replacement-shaped asset"), flagged 48 h urgency.
- **Playoff-schedule arbitrage** is qualitative in v1: each target lists his
  team's weeks 15–17 opponents in the rationale. A numeric strength adjustment
  needs a defense-quality model this repo doesn't have yet; faking one would be
  worse than naming the opponents.

## Scheduling (rev 2 — GitHub Actions)
- **weekly.yml carries the PT-fixed events with BOTH possible UTC crons**
  (PDT/PST); `manager cron` guards on Pacific wall-clock inside the run and
  idempotent delivery absorbs the double fire. This avoids editing workflow
  files from within Actions (which would need a PAT with workflow scope — a
  fifth secret the spec doesn't list).
- **gate.yml runs `*/15 * * * *` but the first step is a stdlib-only guard**
  against `state/gate_hours.json` (committed by the planner: every UTC
  (weekday, hour) containing a check window + slack). Off-window ticks exit
  before Python/deps install, in seconds — this is the "derive the windows
  from the committed week plan" requirement without workflow-file rewriting.
- **A check that crashes is still marked done**: `_safe()` already emailed the
  failure with the traceback, and retrying a crashing check every 15 minutes
  for 45 minutes would spam five copies. At-least-once execution applies to
  the attempt; delivery of errors is the fallback path.
- **State is JSON files, not SQLite**: readable git diffs, painless
  `git pull --rebase`, and the Actions concurrency group (`manager-state`,
  no cancel) serializes writers. The old resident scheduler
  (APScheduler/MANAGER.bat/systemd) is deleted — the spec's runtime is Actions.
- Local Python stays 3.10 (venv); workflows pin 3.11. Both are tested by the
  same suite; nothing 3.11-only is used.

## Post-v2 item 1 — rival sampling pool (2026-08-31)
**The hypothesized bug did not reproduce, and the change shipped anyway as
modeling hygiene, not as a fix. Evidence:**

The spec expected `pool_size: 80` to starve the sim's rival pool in the late
rounds and thereby inflate survival. It does not, because the slice is the
top-80 of the REMAINING players, not of the original board. Measured over a
full 10-team Keefamania draft:

    pick  undrafted  old top-80 pool  rolling window  window ADP range
    97    138        80               119             94-151
    124   111        80               98              116-184
    144   91         80               78              124-187

The pool held exactly 80 candidates at every pick; undrafted never fell
below 91. Before/after mean survival at my own picks, rounds 10-14:
0.749/0.747, 0.720/0.717, 0.744/0.743, 0.708/0.708, 0.737/0.737 — deltas of
-0.002 to 0.000, i.e. nothing. The ADP Gaussian already assigns ~zero weight
to candidates far from the current pick, so pool composition beyond that
neighbourhood was never load-bearing.

Kept the rolling window regardless because (a) it makes the pool track the
pick instead of relying on a magic constant whose meaning was ambiguous —
the spec's other stated goal, (b) it is verified harmless, and (c) it is
strictly safer for smaller boards or deeper drafts where the fixed slice
COULD bind. `pool_size` still works as the floor (`pool_min`).

## Keefamania draft prep — disagreements + no_market review (2026-08-31)
Ran the two research passes Omnibeta got and this league initially did not.

**Overrides ported by DIRECTION, not by points.** Scoping overrides per
league (correct — they are absolute points in league scoring) deleted real
research. Ported five to half-PPR by cohort ratio and kept only those whose
INTENT still holds against the new model number: Reed/Golden/Tuten (raise),
Tyson/Allgeier (fade). Dropped three: Gainwell (the half-PPR port, 122,
lands BELOW the model's own 154 — the model already credits the role, so the
override would have silently faded a player it was written to raise),
Charbonnet (availability 'out' supersedes overrides by design), Likely (port
lands on the model; no information added).

**Systematic finding — the QB/TE streamability discount is missing.** The
model_target side of the disagreements worklist is 6 QBs and 3 TEs out of 10
rows (Mahomes rank 28 vs ADP 102, Purdy 42 vs 98, Nix 46 vs 99, Goff 61 vs
114). This is not ten separate insights, it is one structural gap: VORP over
QB10/TE11 credits a starting QB with ~31 points of value while the market
correctly prices the fact that you start one and can stream the position.
research.md Q1 called for an "explicit streamability discount on QB/TE VORP"
and it is NOT implemented (deferred to the January empirical-baseline work,
v2 item 2.2). NOT fixing it before Saturday: it is a valuation change to the
draft layer, it needs the same before/after discipline as any engine change,
and the existing guardrails (QB2 not before round 10, TE cap) already stop
the board from acting on the inflated numbers. Draft-day mitigation: treat
QB/TE model_target rows as noise, not as buy signals.

## Post-v2 item 2 — defense quality (2026-08-31)
- **Metric**: fantasy points allowed per game by defense x position, scored
  with the LEAGUE'S own weights (reuses `dataset.fantasy_points_expr`), from
  nflverse weekly player stats attributed to `opponent_team`. Shrunk toward
  the league mean with weight games/(games + `inseason.matchup_shrink_weeks`)
  — the same convention `weekly.matchup_mult` already used — so week-3 data
  barely moves anything and the metric bites around week 6.
- **Degrade, never null-adjust**: `allowed_ratio` returns None when there is
  no data, the defense is unknown, the position is uncovered, or fewer than
  2 games exist; callers then print DATA MISSING and apply no multiplier.
  Verified live: with nflverse unreachable the lineup brief still renders.
- **Consumer 1, lineup brief**: `matchup_mult` was being fed a hard-coded
  1.0 — the adjustment was a stated goal with no data behind it. It now
  receives the real ratio, capped by `inseason.matchup_cap` (0.10), and the
  brief prints every adjustment >= 2% with before/after points so a flipped
  start/sit is explainable.
- **Consumer 2, trade radar**: playoff-schedule arbitrage returns a NUMBER
  (mean weeks 15-17 opponent ratio, labelled soft/neutral/tough) alongside
  the opponent names, replacing the qualitative placeholder. Per-context
  cached so a radar run computes the dataset once.

## Post-v2 item 3 — standing contingency map (2026-08-31)
- **Informational by construction.** `draftkit/fragility.py` adds three
  display columns (backs_up_pos, starter_fragility, starter_fragility_label)
  and nothing else. Verified mechanically after wiring: proj_pts, vorp, tier
  and value_rank are byte-identical to the pre-change board on BOTH leagues,
  and a unit test asserts the function never mutates a valuation column.
- **Signals used**: position base rate (RB 0.55 > TE 0.35 > WR 0.30 > QB
  0.25), current-season workload, and injury TYPE when a designation exists
  (structural +0.15, soft-tissue +0.08, unrecognised +0). Games-missed
  history is deliberately excluded (research Q6) and the module says so in
  a comment so it survives future edits.
- **Calibration bug caught in verification**: the workload term saturated at
  18 "touches per game", but `hv_touches` counts HIGH-VALUE touches for a
  SEASON (RB p99 = 42, max 50). The term contributed ~nothing and every
  incumbent scored 0.57-0.60. Threshold moved to 40 season high-value
  touches; the range is now 0.26-0.85 and discriminates (CMC's backup 0.85
  high, backup QBs 0.26 low).
- **Depth order is inferred** from within-team, within-position board value —
  no depth-chart feed exists in free data. Players with no identifiable
  incumbent get empty fields rather than a guess. Spot-checked against real
  2026 roster moves (Kamara behind Etienne in NO, Pacheco behind Gibbs in
  DET) and the inference held.
- **Surfaces**: draft board rounds 12+ only, and waiver-brief annotations
  for high/moderate fragility.

## Post-v2 item 4 — in-season age decay (2026-08-31)
- **Scope enforced**: applied where a ROS value is SHOWN or COMPARED (trade
  radar values, waiver annotations), never where one is computed. Verified
  after wiring: tiers.csv and tiers.keefamania.csv proj_pts/vorp/tier/
  value_rank are byte-identical, on both leagues.
- **Shape**: linear in years above a position threshold (RB 27, WR 30, TE 31,
  QB 33), scaled by weeks elapsed so week 1 is a no-op and the full effect
  lands at season end, hard-capped at 10% for the season. Config under
  `inseason.age_decay` with an off switch.
- **UNVALIDATED — conventional wisdom, not evidence.** Same standing as the
  Module 4 positional variance assumptions. research.md Q5 found age is
  MOSTLY PRICED IN by the market, which is precisely why this is capped at
  10%, kept out of every valuation path, and annotated "(unvalidated)"
  wherever it shows. Revisit once 2026 actuals accumulate; delete it if the
  three-lens scoreboard shows it hurting.

## 2026-09-01 — the QB5/TE8 calibration is a design regression, not a fix

The engine is meant to be league-agnostic: point it at a league, derive that
league's parameters from format. `derive_baselines()` does that —
`round(teams × starter demand)`, flex split 45/45/10 — and it is why two
leagues with different sizes and scoring run on one codebase.

Hand-fitting QB5/TE8 for Keefamania bypassed that derivation instead of
repairing it. The measured problem was real (the board reached 35 picks past
ADP on QBs, against +2 for RB and WR), and the patch does fix that league.
But a third league onboarded tomorrow inherits the same broken QB10 and the
same 35-pick reach, and nothing in the code says so.

Kept for Saturday because the draft is four days out and the fitted value is
demonstrably better than the derived one for THIS league. Recorded here as
debt, not as a solution.

The real fix is a derivation that knows streamable positions differ: starter
demand overstates scarcity for QB/TE/K/DEF because their waiver pool stays
startable in a way RB's does not. A candidate worth testing is deriving
replacement from the SHAPE of the positional projection curve — how many
players sit within some band of the positional best — which adapts to league
size and scoring without being fitted to that league's ADP. Put to experts in
docs/expert_review_prompt.md.

Until then, `leagues/keefamania.yaml` carries a hand-tuned constant and the
comment above it must keep saying so.

## 2026-09-01 — slot-conditional VORP: correct, and inert

An expert reviewer identified a real valuation error: a player who starts in
the FLEX competes with the RB/WR you would otherwise put there, not with
replacement at his own position. Measured on the Keefamania board the gap is
37.1 points for every flex-eligible player — McBride 67.1 as a TE against
30.0 in the flex, and Loveland correctly turning negative.

Implemented as a separate `vorp_flex` column (so `vorp` keeps its meaning and
the in-season manager is untouched), carried through write_tiers_csv and both
loaders, consulted by planner.slot_vorp() and the tracker's candidate sort.

**It changed nothing.** Replaying a real 10-team draft across all ten slots:
mean −0.4 lineup VORP, four slots still taking two tight ends.

The reason is structural. The engine ranks positions by urgency, which is a
DIFFERENCE — VORP(best now) − E[VORP(best next turn)] — so a constant
baseline shift cancels exactly. Subtracting 37.1 from every tight end leaves
every gap between tight ends unchanged. The slot-conditional value survives
only in a 0.001x tiebreak, worth 0.037 points of score.

So the double-TE build was never a baseline error. It is TE2 -> TE3 being a
43-point cliff, which makes the position genuinely urgent regardless of which
slot the player fills.

Kept `vorp_flex` anyway: it is correct, free, tested, and the prerequisite for
the real fix. NOT claimed as an improvement, because it measurably is not one.

The real fix is cross-positional urgency — once the TE slot is filled,
subsequent tight ends should join the flex-eligible pool for urgency purposes
rather than remaining their own position. That changes the meaning of every
positional urgency number and touches the comparison every pick flows
through, so it is offseason work, not four-days-out work. Put back to the
expert in docs/expert_followup_prompt.md.

## 2026-09-01 (2) — urgency ranges over unfilled SLOTS, not positions

Expert's answer to the inert result above: the fix is not to reprice the
player, it is to change what urgency ranges over. Position was only ever a
proxy for "market I still need to shop in". Once a dedicated slot is filled
you have left that market, and asking what waiting costs there is a question
about a purchase you are no longer going to make.

Implemented in Tracker._open_markets: one market per UNFILLED roster slot.
A position with an open dedicated slot is its own market on `vorp`; the FLEX
slot is a single market pooling RB+WR+TE priced on `vorp_flex`. Filled
positions get no row at all. When every starter slot is full we are shopping
the bench, which stays per-position on `vorp` as before.

FLEX membership is ALL flex-eligible positions, not just the ones whose
dedicated slot is closed. A market containing only tight ends would have
cancelled the baseline shift a second time, for exactly the reason the first
attempt failed.

### Two things the measurement corrected

**The harness was grading on the ruler under test.** lineup_value() sums
`vorp` for every starter INCLUDING the flex, which is the accounting error
this whole thread is about. Graded that way the change looked like a 9.1-point
regression at one slot. The headline metric is now PROJECTED POINTS of the
starting lineup, which is baseline-free: no choice of replacement level can
move it, so neither arm can grade itself. The sign flipped.

    scripts/slot_replay.py, 22 slots across two real drafts
    10-team log: mean +1.6 pts, 2 better, 0 worse, 8 tied
    12-team log: mean +4.5 pts, 4 better, 0 worse, 8 tied
    combined:    6 slots changed, ALL improvements, none worse

Small (+0.2%) but one-directional, which is what you want from a correctness
fix rather than a tuning change.

**The double-TE build was never the elite-TE-pair I reported.** Every
surviving two-TE roster takes its second tight end in R12 or R13 -- Loveland,
Kittle, Pitts as bench stashes after all nine starter slots are full. No slot,
under either arm, drafts two elite tight ends. The te2_fall guardrail already
made that nearly unreachable: it only admits a TE2 who has fallen 12+ picks
past ADP, and a player who has fallen that far has a low probability of being
taken, hence near-zero urgency. I told the expert four slots drafted two TEs;
that count was real but it was counting bench picks, and I have corrected it.

Bench tight ends are still priced on positional `vorp` (Loveland +23.8 rather
than his -13.4 in the flex). Left alone deliberately: a bench player earns his
keep when a starter is out, and then he does fill his own position's slot, so
positional VORP is the right currency for insurance.

### What the unit tests could and could not show

A synthetic elite-TE-pair fixture would not reproduce the bug, for the reason
above. The behavioural test that does fire is a filled WR slot: planner.
slot_vorp already got the two-pick LEVEL comparison right, so what the market
change actually removes is the greedy URGENCY row -- a WR-vs-WR difference
still arguing "take him now or lose 36 points" for a slot that no longer
exists. Level and timing were two separate halves of the same error, and only
one of them was fixed in the previous session.

Kept behind `engine.slot_markets` (default on) so the A/B stays runnable.

## 2026-09-01 (3) — streaming baselines: blocked on ownership, not on logic

Expert item 2: replace the format baseline with an ORDER STATISTIC over the
residual pool -- the k-th best weekly projection among players you could
actually pick up, k=2 for FAAB and k=3 for rolling waiver priority, floored at
the format baseline so the operator can only tighten VORP. Keefamania is
"Continual rolling list", so k=3.

This matters here because Keefamania's QB5/TE8 were hand-fitted by minimising
|VORP rank - ADP rank|. That is fitting the baseline to the market's opinion,
which is the thing the expert and I both flagged as the wrong way to get a
number. Deriving it from what streaming actually returned would fix that.

Built it (draftkit/baselines.py, scripts/derive_baselines.py) and it does not
work, for a reason worth writing down.

### Two input bugs found by measuring

1. **"Rostered" counted wrong.** Counting board rows with ADP inside the last
   pick put 28 quarterbacks in a 10-team 1-QB league -- 214 players carry an
   ADP of 150 or better into a draft that makes 150 picks, because ADP is a
   mean over drafts. Fixed to the top `teams x rounds` BY ADP.

2. **K and DEF are unmeasurable.** nflverse load_player_stats has no kicking
   or team-defense columns, so every kicker scored exactly 0.0 and the
   operator cheerfully "derived" a K2 baseline. They are excluded now.

### The blocker

Identifying the WAIVER POOL needs to know who was rostered. The cheap proxy --
top N at the position by points per game to date -- is not merely noisy, it is
wrong in the direction that flatters streaming. Roster-ness is sticky from
draft day, so a drafted starter having a quiet few weeks drops out of the top
N and gets scored as a free pickup. On 2025 quarterbacks it offered:

    wk5   Sam Darnold, C.J. Stroud, Bryce Young, Trevor Lawrence
    wk8   Joe Flacco, Spencer Rattler, Tua Tagovailoa, Dillon Gabriel
    wk14  Joe Burrow, Tyrod Taylor, Cam Ward, Geno Smith

and concluded that streaming returns QB3 production. The bracket over k=1..3
and two selectors was non-monotonic (k=1 worse than k=2), which is the
signature of an estimator measuring nothing.

Doing it properly needs prior-season ADP (data/raw/adp_history only goes back
to 2026-08-19) or a percent-rostered time series. Neither is on disk.

### Decision

**Baselines unchanged for Saturday.** QB5/TE8 stay. They remain ADP-fitted and
that is still a weakness, but replacing them with a number from a measurement
I have just shown to be broken would be worse, and reverting to the format
baseline (QB10/TE11) four days out would move elite QB VORP by ~14 points
against the market's revealed pricing on the strength of no new evidence.

The module ships with the ownership set as a REQUIRED argument -- it raises
OwnershipUnavailable rather than guessing -- plus held_from_ownership() ready
for a percent-rostered feed, 18 unit tests, and the contamination reproducible
via `--show-contamination`. What is missing is an input, not logic.

Offseason: pull a percent-rostered series or archive ADP each season, then run
this over several seasons rather than one.

## 2026-09-01 (4) — QB5/TE8 kept because it MEASURABLY drafts better

The previous entry kept the hand-fitted baselines on "no evidence either way",
which was a non-answer. The ownership blocker only stops the STREAMING
derivation; it does not stop asking the operational question directly.

Baselines do not change `proj_pts`. So build the board at each candidate,
draft with each against the same fixed rivals, and score the starting lineup
on projected points -- a number identical across all three boards, which none
of them can move by re-pricing anything (scripts/baseline_bakeoff.py).

    22 draft slots, two real drafts
    current  QB5/TE8     mean 1768.8
    middle   QB7/TE10    mean 1766.1     -2.7    0 better,  4 worse, 18 tied
    format   QB10/TE11   mean 1764.8     -4.0    0 better,  6 worse, 16 tied

Monotone in the same direction and never once better. Small (0.2%), but the
question was which to ship, and the answer is not ambiguous.

This does NOT vindicate the way QB5/TE8 was originally obtained -- fitting to
|VORP rank - ADP rank| is still laundering the market's opinion, and the
number could be right for the wrong reason. What it establishes is that
replacing it with the format baseline would cost real points against real
rooms, so the honest fitting critique is not a reason to change it four days
out. Deriving it properly stays an offseason item.

### Loose thread found while measuring

Every single roster in all 22 slots drafts a second quarterback. In a 10-team
1-QB league whose baseline asserts QBs are freely streamable, a rostered QB2
is close to a wasted pick, and the two claims cannot both be right. The
qb2_earliest_round=10 gate permits it and nothing pushes back. Worth testing a
hard one-QB variant.

## 2026-09-01 (5) — the hand-fitted baseline is GONE

Correcting the previous entry, which kept QB5/TE8 because it drafted better.
It did. That was the wrong question. QB5 is a per-league magic number tuned to
that league's ADP, and a new league onboarded tomorrow would never get one --
so "baselines are derived per league, never hand-tuned" was not true, and
picking the best magic number accepted the premise instead of attacking it.

### Where the constant was actually doing its work

Disabling the two-pick planner and re-running the bake-off:

    planner ON    QB5/TE8 1768.8   QB10/TE11 1764.8   spread 4.0   6/22 differ
    planner OFF   QB5/TE8 1759.7   QB10/TE11 1760.1   spread 0.4   2/22 differ

All of it lives in pair_rank. Urgency is a DIFFERENCE, so the baseline cancels
there exactly; pair_rank sums raw VORP LEVELS across positions, and levels are
only commensurable if the baseline is right.

So QB5 was never a measurement of replacement level. It was a fudge that
suppressed quarterback level so the planner would stop drafting them early --
which is why it beat the "correct" number. Right answer, wrong reason, and
unavailable to any other league.

### The fix: measure against what you actually end up with

A season-long constant has to answer "what is the alternative to a QB?" with
one number for the whole draft. The real answer moves. In round 2 with
thirteen picks left the alternative is a startable quarterback, so an early one
is worth little. The alternative to a running back in the same league is RB40,
so he is worth a lot. One number cannot say both, which is why it had to be
fitted.

Tracker._fallback_points computes, per position, the best projected player
whose ADP says he survives to my LAST starter-filling pick (my S-th remaining
pick, S = open starter slots). planner.own_value then measures a candidate as
proj_pts - fallback[pos], and the partner term is converted out of VORP through
the market's recovered replacement level so both sides speak one currency.

No league constant enters. It adapts to teams, roster size, remaining picks and
the live board by construction.

    22 slots, three baselines (QB5/TE8, QB7/TE10, QB10/TE11)
    before   spread 4.0 pts   4-6 slots differ
    after    spread 0.4 pts   0-1 slots differ

Cost: 3.1 points against the fitted baseline, +1.3 against the format one. We
gave up an advantage that only existed because of the flaw.

### Consequences

* leagues/keefamania.yaml is now a PURE format derivation -- QB10 RB24 WR24
  TE11 K10 DEF10 is exactly what onboard.derive_baselines(10, roster) returns.
  Board rebuilt.
* onboard.slot_counts did not recognise Yahoo's "W/R/T" flex slot and silently
  dropped it from demand, so every Yahoo league was getting RB20/WR20 instead
  of RB24/WR24. Unknown STARTING slots now raise instead of vanishing.
* Behind engine.adaptive_fallback (default on) so the A/B stays runnable.

Still open: the fallback uses ADP for AVAILABILITY (who survives to a pick),
which is a structural fact rather than the market's opinion of value -- the
distinction that matters. Replacing it with the survival simulation, which
already models the room, is the offseason version.

## 2026-09-01 (6) — correction-pass Phase 1, and what the cut list got wrong

An external correction pass proposed four critical fixes, a draft-day
de-pressuring phase, and a five-item cut list. Verified each claim before
acting; Phase 1 was four for four, the cut list was three for five.

### Phase 1 — all confirmed, all fixed

1. **Stale overrides.** All five rows of overrides.keefamania.csv carried
   `date_checked: 2026-08-31` while `source` said "porting 2026-08-19
   research to half-PPR". Nothing was verified on the 31st; a ratio rescale
   happened. Added a `status` column, restored the true fact date, and made
   freshness structural: only `confirmed` rows are applied, `candidate` rows
   are INERT and reported at every build. A file with no status column is
   treated as entirely candidate -- an unmarked file predates the contract, so
   nothing in it has been checked under it. Omnibeta's eight rows carry real
   dated ESPN sources matching their date_checked and are honestly `confirmed`.
2. **Fragility keywords.** STRUCTURAL contained "foot" and "knee" -- body
   parts, not injury types -- so a knee bruise scored like a torn ACL. Removed
   both, added mcl/pcl/meniscus. Unrecognised still contributes zero, so narrow
   is the safe direction.
3. **Age decay opt-in.** decay_factor defaulted `enabled` to True. An
   unvalidated adjustment that is on by default is on in leagues nobody chose
   it for. Flipped to False and disabled explicitly; OFF for both leagues until
   2026 actuals can validate it.
4. **State hygiene.** Six commits swept state/*.json into feature commits
   (3720a78, 969e059, 6415db7, 4ec05e4, 4a6dfac, 2c30c0a) -- what `git add -A`
   does silently, and I use it habitually. Added
   scripts/check_commit_hygiene.py, a .githooks/pre-commit, and a CI job,
   because the hook is opt-in per clone and cannot be the only defence.

### Standing ADP tilts: OFF for Saturday

Not because they were measured to be bad -- they cannot be measured this way.
Tilts alter proj_pts, so a replay grades a change of belief against that same
belief and each arm wins on its own ruler: judged by the untilted model,
turning them off is +1.7 points; judged by the tilted model, -33.3. (A first
run reported +49.6 for turning them off, which was pure ruler artifact.)

What the replay does establish: 0 of 22 rosters were identical with tilts on
vs off. They are a material, unvalidated intervention on every single pick.
Carrying that blind into a real draft is a risk decision, and the answer is no.
Theses kept in the research file for re-adoption behind a CLV backtest.

### Cut list — measured, 22 slots, before deciding

    item  9  delete two-pick planner        predicted <1 pt   MEASURED -6.0, 19/22 rosters change
    item 10  delete fat-tail + run escal.   predicted ?       MEASURED  0.0,  0/22 rosters change
    item 11  delete standing ADP tilts      predicted small   NOT MEASURABLE by replay (above)

* **Item 9 rejected.** Off by 6x and the wrong sign. Its premise, "greedy
  urgency replaces it", is now specifically wrong: after 2026-09-01 pair_rank
  is where cross-position comparison happens, so deleting it does not simplify
  the engine, it removes the comparison.
* **Item 10 accepted** in principle -- zero effect on any drafted roster. Still
  needs the CLV survival check first, since those terms move the displayed
  "X% chance he's still there".
* **Item 12 is factually wrong.** There is no flex-split derivation machinery
  to delete; FLEX_SPLIT is already one hardcoded dict in onboard.py and is not
  PPR-dependent.
* **Item 13 partly stale.** The streamability discount was already deleted on
  2026-09-01 by making the engine baseline-invariant.
* **Item 14** -- DECISIONS.md has zero mentions of the nightly ADP diff, which
  by the document's own test means cut. Left alone: absence from the log may
  mean unlogged rather than unused, and that is the user's call.

The document told me to record deltas "so the cut is measured, not assumed",
then pre-stated the expected deltas. Two were wrong. CLAUDE.md now carries the
rule in the stronger form: measure BEFORE cutting, and a predicted delta is
not a measured one.

## 2026-09-01 (7) — bench realities: insurance pricing, default OFF pending (c)

Zoomed out before building. The engine's one-sentence rule -- biggest
remaining value at positions still needed, measured against what is freely
available later -- was applied to starters (slot markets, adaptive fallback)
but never to the BENCH. Bench rounds priced candidates as VORP against the
starter baseline, so a backup QB measured against QB10 read +20 when the
thing he competes with is the waiver wire, where he is +4. That is the whole
QB2 mechanism; no new subsystem, just clause 5 applied to clause 4.

### The formula (draftkit/bench.py)

    value = weeks needed x weekly edge over the wire
    weeks needed = (my starters at pos, flex included) x (position absent rate + bye)
    wire         = k-th best player the market leaves undrafted (ADP beyond
                   the last pick), k from waiver format (rolling list -> 3)
    handcuff     = backup of MY starter gets the measured uplift x1.46,
                   capped at the starter's own rate

### Two corrections taken from review before it ran

* The frequency term must NOT be per-player exp_games. That column is the
  games-missed durability haircut removed 2026-08-30 (research Q6), kept as
  informational only; my first draft put it at the centre of every bench
  decision and would then have validated it with injury draws from the same
  column. Replaced with POSITION base rates, derived ex ante over six season
  pairs (scripts/derive_bench_rates.py):

      QB 2.56  RB 3.13  WR 2.69  TE 2.93   absent weeks, injury only, + 1 bye
      (three-pair run had QB highest at 3.29 -- 35-player noise; N is now
       70/142/144/71. Zero-game seasons excluded, so biased LOW.)

* (a) waiver-level pricing and (b) frequency ship as ONE change. (a) alone
  makes the QB2 WORSE: his edge over the wire is honestly +3.8/wk, larger
  than a bench RB's +2.5, so without frequency the engine would take him
  more confidently than before. Frequency is load-bearing, not a refinement.

### Handcuff share: measured, and the first measurement was wrong

Max-of-teammates in the starter's absent week read 1.28 of the STARTER's
rate -- the fill-in outscoring the man he replaced. That is picking the right
handcuff with hindsight. The ex-ante backup (best teammate in weeks the
starter PLAYED) produces 1.06 of the starter's rate in absent weeks against
0.73 standalone: uplift x1.46 over his own projection, which is the form the
formula uses. n=277 starter-absent weeks.

### A/B on the two real logs, 22 slots

    bench_insurance   lineup pts   2+QB rosters   R10+ skill picks
    off               1815.7       22/22          RB 41  WR 21  QB 22  TE 4
    on                1815.6        0/22          RB 24  WR 64

Lineup points cannot move -- the metric scores starters only -- so this is
NOT validation, it is confirmation the mechanism fires. Two things it
surfaces, deliberately left alone rather than tuned:

* The bench tilted to WR. Three WR starters (two + flex) versus two RB
  starters means a bench WR covers more absence-weeks, and that term is
  linear in starters covered. Plausible; unproven.
* QB2 went to zero everywhere. Also plausible for a 10-team 1-QB league;
  also unproven, and a 12-team league with a thinner wire should not read 0.

Both are exactly what the season-level replay (c) exists to grade: start
lineups week by week with absences drawn from the empirical position
distribution -- sharing NO input with the formula -- and compare realised
points between insurance-priced and VORP-priced benches on both leagues'
boards. Default stays OFF until that shows a win.

## 2026-09-01 (8) — season replay verdict: insurance pricing wins where the wire is thin

scripts/season_replay.py — drafts a roster both ways, then plays 17-week
seasons against it with absences drawn from the empirical positional
distributions (never the formula's means), handcuff production from the
observed share distribution, and empty slots filled by a uniform draw from
the top 2k undrafted. Common random numbers per (sim, player). A test greps
the harness for the formula's constant names so they cannot be wired back in.

    insurance-priced bench minus VORP-priced bench, pts per season
    keefamania  10-team, 1 flex, rolling list   +2.6  (se 0.5)  5 better  5 worse   600 seasons/roster
    omnibeta    12-team, 2 flex, FAAB          +33.2  (se 1.6)  9 better  3 worse   200 seasons/roster

Omnibeta is a clear win (+1.6%). Keefamania is +0.15% -- detectable, not
meaningful, and split 5/5 at the slot level with per-slot swings of 10-28
points, so the average hides two opposite effects.

### What the split is

Read the roster shapes. Every Keefamania slot that LOST moved to a 6th WR
(slots 1, 4, 6, 8, 10: RB5-6 WR5-6). Every slot that WON moved to RB depth
(2, 5, 9, 3: RB6-7). The formula's exposure term is linear in starters
covered -- three WR starters make a bench WR look 50% more valuable than a
bench RB behind two -- but it ignores depth ALREADY on the bench. A 6th WR
behind three healthy starters and two backups plays only when three WRs are
out at once, which the empirical rates make rare. The marginal bench player
at a position covers the marginal simultaneous absence, not the first.

That is a modelling error the grader found, not a parameter to tune: the
formula should price the (n+1)th backup at P(>= n+1 starters at the position
absent in the same week), derived from the same base rates. Pre-registered
expectation if built: the 6th-WR picks disappear, Keefamania's losing slots
flip or go flat, Omnibeta does not degrade (its wins came from RB depth, which
the change should leave alone). If Omnibeta degrades, the refinement is wrong.

### Decision

engine.bench_insurance stays OFF by default. The bar was a win on both
leagues; Keefamania is not one. Turning it on for Omnibeta alone on the
strength of this replay would be choosing per league on the test set, and
Omnibeta has already drafted. Revisit after the marginal-depth refinement.

Also visible in both leagues: the insurance arm leans on the wire roughly
twice as hard (Keefamania ~50 -> ~85 pts/season). That is the QB2's bye and
injury weeks moving to waivers, priced at k=3 friction in the pool but at
zero claim cost. In a rolling-list league that cost is not zero; it is the
waiver-priority reasoning the in-season brief owes (cleanup item 4).

## 2026-09-01 (9) — depth-aware insurance pricing is ON

The pre-registered prediction from entry #8, and what happened:

    prediction                              result
    6th-WR picks disappear                  yes -- no Keefamania roster carries WR5+ on the insurance arm
    Keefamania losing slots flip or flat    yes -- 5 better / 5 worse  ->  8 better / 0 worse / 2 tied
    Omnibeta does not degrade               mostly -- 9/3/0 -> 10/1/1, but the mean fell +33.2 -> +23.9

    insurance-priced bench minus VORP-priced bench, pts per season
    keefamania   +2.6 (se 0.5)  5/5/0   ->   +12.9 (se 0.4)  8/0/2    600 seasons per roster
    omnibeta    +33.2 (se 1.6)  9/3/0   ->   +23.9 (se 1.1)  10/1/1   200 seasons per roster

The Omnibeta drop is worth being honest about rather than rounding to "held".
The earlier +33 was carried by two RB9/WR2 rosters (slots 2 and 9, +76 and
+58) that the depth term reins in to RB6-7. What remains is a smaller, more
even win with fewer losers, and the insurance arm now leans LESS on the wire
in Omnibeta where before it leaned more. I read that as the refinement
removing an over-bet rather than removing signal, but the prediction as
written said "does not degrade" and the mean did.

### Decision

engine.bench_insurance defaults ON. The bar was a win on both leagues on a
grader that shares no constant with the formula, and both clear it.

### What the QB2 turned out to be

The insurance arm still drafts a second quarterback in every Keefamania
roster. The depth term ranks the FIRST QB reserve above the SECOND RB or WR
reserve -- one starter, 3.6 expected weeks, +3.8/wk over the wire beats a
second RB reserve who plays only when both RB starters sit -- and the season
replay rewards that ordering. So the original symptom was never "a backup QB
is wrong". It was "a backup QB before the first RB reserve is wrong", which
is what the pricing now says. I had been telling the user the QB2 was close
to a wasted pick; the measured answer is narrower than that.

### Stop here

This formula was revised once after seeing the grader, with the change
pre-registered and its Omnibeta half only partly confirmed. A second revision
against the same two draft logs would be fitting the test set. The next
evidence that should move it is out of sample: 2026 actuals, or the grader
run on drafts it has not seen.

Grader limits carried forward: flat proj/17 weekly scoring (no variance), no
in-season adds beyond filling an empty slot from the wire, zero claim cost in
a rolling-list league, byes and injuries drawn independently across
teammates.

## 2026-09-01 (10) — mock 11: the driver, not the engine

Ran the first live mock on the rebuilt engine and drafted four tight ends.
Not one of them was the engine's call: every time the bridge was handed a
correct state it answered sensibly, and the one place it could have said
"TE3" -- the unguardrailed depth tail -- it now cannot. The failures were all
in the page-side driver reading Yahoo's UI, and the largest was a layout
difference (expanded stats view) that made every row lookup miss and every
miss get recorded as "drafted". Seven defects, each with a fix and a test;
docs/draft-rig-mock-log.md has the table.

Two structural changes came out of it:

* The page now sends THREE views of the draft -- the Picks feed, the roster
  panel, and the header's pick number -- and the bridge reconciles them,
  because each one fails alone. Both sides also remember every pick ever
  seen (sessionStorage in the page, a per-draft union in the bridge).
* The plan's depth tail goes through _pos_allowed like every other candidate.

Standing rules added to the checklist: never reload the draft page mid-draft
(the driver loop dies, autopick arms, and re-evaluating the driver does not
stop the old loop); never trust a single UI reading -- the layout can differ
room to room.

The mock that finally had the engine right produced the worst roster of the
eleven. That is the correct order to find things in.

## 2026-09-01 (11) — layer 0 is live: Yahoo's own autopick now walks our board

Design (docs/superpowers/specs/2026-09-01-draft-rig-foolproof-design.md):
three layers, each a strict fallback for the one above, and a layer may act
only when its readings pass consistency checks. The floor is Yahoo itself.

Done tonight, on the REAL league (49649, team 3):

* The Edit Pre-Draft Ranks page has an Import dialog that takes pasted
  `rank,name,team,position` lines and REPLACES the list in one shot. Our 240
  (board order, K/DEF last, availability=out excluded) imported as 228 in
  exact order; Save persisted it; the pub-api `teams` endpoint reads
  `has_preranks: 1` for us. Three "out" players are on Do-Not-Draft.
* Not matched by Yahoo's importer: DK Metcalf and J.K. Dobbins (initials --
  neither spelling tried landed) and ten players outside Yahoo's 300-list.
  Visible via PR.unmatched(); the two that matter can be starred by hand.
  [Corrected 2026-09-02: Metcalf and Dobbins HAD landed (ranks 76 and 85).
  PR.unmatched()'s row parser read the "K" in their names as the kicker
  position. Fixed with a test; the twelve real misses are all deep bench.]
* The star-by-star path works and keeps click order but slows as the list
  grows (0.9s/click at 50, 1.5s at 100); kept for touch-ups only.
* One rival (team 9) has pre-ranks set too.

Also found: pub-api.fantasysports.yahoo.com/fantasy/v3/{draftstatus,
settings,teams}/nfl/<league> answers with session cookies from any Yahoo
page -- settings carries roster_positions, position_draft_caps, draft_time,
draft_pick_duration, waiver_rule. That is the `verify` input we were waiting
on Yahoo's API approval for.

Draft-morning runbook for layer 0 (after the board rebuild):
    open /f1/49649/3/editprerank; eval prerank.js from the bridge;
    PR.load(board); await PR.import(); await PR.dnd(); PR.save();
    await PR.unmatched()  -> star the important gaps by hand
    confirm has_preranks == "1" via the teams endpoint.

## 2026-09-01 (12) — mock 12: the engine drafted cleanly; Yahoo's idle timer took over at round 11

Design step 2 done: the live channel was investigated and something better
was found. The draft client's Redux store is reachable from the page and
holds the entire draft as data. The driver now reads state from it and
falls back to page text loudly; only the row click still touches the DOM.
Offline DOM tests (jsdom + captured fixtures) cover the readers that remain.

Mock 12 itself: fourteen of fifteen picks sane, one TE, no guardrail
violations, every pick through round 10 made live by the engine. From round
11 Yahoo had flagged us away (inactivity -- our clicks do not count) and its
autopick drafted from our queue. The floor held, which is the design working,
but live control must not be lost to an idle timer: keepAlive() now fakes
activity each cycle and disarms Autodraft when the store says we are away.

Bar for "perfect" (user, 2026-09-01): every one of our picks made by the
engine at the turn, no autopick, gates never trip, roster passes every
guardrail. Mock 12 fails only on the autopick clause. Mock 13 tests keepAlive
and the store-fed driver together.

## 2026-09-02 (13) — mock 13: keepAlive held for eight rounds; the endgame found three more

Namesakes: the bridge keyed players on first-initial + surname, which is how
Yahoo renders a row but not an identity ("A. Brown" is two starting WRs;
"B. Robinson" two Falcons backs). A.J. Brown, gone at pick 17, led the
engine's plan for thirty picks. yahoo_bridge.PlayerIndex resolves full names
first and, for abbreviated text, picks the namesake not already accounted
for. The roster panel is attributed by player id the same way.

The driver's guardrail is now structural only. Its "no VORP ≤ 0 pick once we
hold a stash" rule refused every candidate at pick 86 — bench-insurance rows
the engine prices above zero — and the clock ran out. Whether a bench pick
is worth taking is bench.py's decision; the driver keeps the roster legal
(positions, K/DEF reservation, TE2 rule) and nothing else.

State comes from the store, never from a banner. Yahoo's "put into autopick
mode" notice outlives the disarm, and treating it as state made the driver
toggle Autodraft on and off every two seconds and stand itself down at each
turn. autopickArmed(), keepAlive() and the pick verification all read the
store first; page text is the fallback when there is no store.

Verified means verified: a pick is ours when the store records THIS player
at OUR pick number, not when the roster count grew.

Bar for "perfect" (user, 2026-09-01) — mock 13 fails on three clauses
(missed pick, autopick fired, live control lost from round 9). Two of the
three engine-side deliveries (namesakes, structural-only guardrail) are the
kind of defect that would have cost real picks on Saturday. Mock 14 runs the
fixed driver end to end; the open question is whether the store's away flag
can diverge from the server's autopick state without the toggle storm.

## 2026-09-02 (14) — mock 14: perfect on the stated bar

Fifteen of fifteen picks made by the engine at the turn, store-verified, no
autopick, no gate trip, legal roster. The three fixes from mock 13 (namesake
resolver, structural-only guardrail, store-first autopick state) were all
exercised live and held. The rig is not fragile in the way mocks 11-13
were; what remains to grade is the engine's picks, which is the CLV retro's
job once closing ADP exists.

Layer 0 on the real league is now complete: the twelve names Yahoo's importer
skipped were added by hand through the page's surname search (all deep
bench, appended in board order), and DK Metcalf -- who had been appended to
the bottom by a hand-star on 2026-09-01 -- was moved to his board position
(72) with the page's Select -> "Move after..." flow. 240 of 240, saved,
has_preranks confirmed. Both flows are ported into scripts/prerank_driver.js
(PR.addMissing, PR.moveAfter) for the draft-morning rebuild.

## 2026-09-02 (15) — mock 15: clean again, at human pace

Second consecutive perfect mock on the stated bar (15/15 live, store-
verified, no autopick, no gate trip, legal roster), this time in a room with
nine humans and a 30-second clock. The rig's failure modes from mocks 11–13
have not recurred across two full drafts. Stopping the mock series here: a
further run tells us nothing new about the rig, and the engine's choices are
graded by the CLV retro against closing ADP, not by more mocks.

Draft morning (2026-09-05): docs/draft-day-runbook.md, unchanged in shape —
rebuild board, layer 0 via PR.import/dnd/save + PR.addMissing/moveAfter
touch-ups, then the room with the driver injected from the bridge.

## 2026-09-02 (16) — projection overhaul, Step 0: the comparison reproduced, and it disagrees with the brief

scripts/sheet_compare.py reads the FantasyPros sheet's position tabs (AVG /
high / low stat lines), scores them in each league's own settings, scales
17-game lines to the board's 16-game basis, joins on the DynastyProcess
name normalisation, and reports rank correlation, bias, largest
disagreements and deep-rank bands per position. It is the acceptance test
for item 1. Reports: reports/sheet_compare.{keefamania,omnibeta}.md.

Judgment calls:
* One workbook, not two. The two attachments are byte-identical (same md5),
  both configured for Keefamania. The stat lines are format-free, so the
  Omnibeta comparison rescored the same lines in Omnibeta's scoring; only
  the sheet's Aggregate/FLEX/RISK tabs are league-configured and those are
  not used by the comparison.
* Raw AVG lines, not the Aggregate tab. The Aggregate AVG already carries the
  sheet's missed-games adjustment (about 12–15% at the top), which is a
  different convention from the board's flat 16/17. Comparing against it
  flips the sign of the top-36 bias; my first quick look (chat, earlier
  today) did exactly that and reported the board as fat everywhere. It is
  not.
* Games convention: sheet lines x 16/17. Stated in the report header.

What the numbers say (both leagues agree):
* QB rank correlation is 0.81–0.85 over the sheet's top 36, not 0.70. The
  disagreement is concentrated: Daniels 3->15, Lamar 2->11, Dart 7->16,
  Burrow 6->13 down; Stafford 15->4, Mahomes 11->5, Lawrence 8->3 up.
* The board is BELOW the sheet across the top 36 at every position (bias
  -9 to -22), and below it at RB 37–48 (-16/-20). The "RB 37 and beyond 30
  to 120 above" claim holds only from RB 49 (+17/+22) and RB 61–80
  (+64/+71). The same floor appears at TE 37+ (+42/+52) and, most extremely,
  at QB backups (Winston/Rattler/Mills: sheet ~10, board ~200). WR shows no
  tail floor at all (61–80: +0/+1).
* So the tail defect is real but starts one band deeper than the brief
  says, is absent at WR as the brief says, and its worst case is QB backups
  the sheet projects as non-starters.

Per the brief: numbers differ materially, so stop and report before item 1.

## 2026-09-02 (17) — projection overhaul, item 1: stat lines as a parallel market source

draftkit/consensus.py fetches Sleeper's season stat-line projections per
position, scores them with the league yaml's scoring key-for-key, scales the
17-game lines onto the board's expected_games basis, and joins by Sleeper id
(exact; no name matching). default_projection carries the result as
`proj_consensus_pts` and, only when `projections.market_source: stat_lines`,
substitutes it for the log-rank curve where it exists (the curve stays the
fallback for players Rotowire does not project). Default is still
`ecr_curve`: proj_pts is byte-identical to before on both boards (0 of 243 /
298 rows moved); 203 of 243 Keefamania players and the equivalent in Omnibeta
carry the column. The tiers csv now also writes proj_model_pts and
proj_market_pts so the blend can be graded part by part.

Corrections to the brief, before anyone reads the numbers:
* This is Rotowire, not consensus. Sleeper serves one shop's lines. It is
  strictly more informative than a rank curve, and it is one opinion where
  ECR was many. The FantasyPros sheet is the consensus and is a one-time
  join. Named accordingly in the code (comments) even though the column is
  called proj_consensus_pts for continuity with the brief.
* The endpoint is new to the repo. The existing client hits the WEEKLY
  projections path for the in-season manager; season totals are a different
  URL, cached under data/raw with a 12 h TTL.
* `gp` = 18 in these rows is a week count, recorded for audit, never used to
  scale. line_games = 17 is the convention; config projections.consensus.

Acceptance (scripts/sheet_compare.py --column proj_consensus_pts, both
leagues agree; Keefamania shown, Spearman over the sheet's top 36 / deep
band bias board-minus-sheet):

    pos   blend today   stat lines alone     tail (blend -> lines)
    QB    0.81          0.97                 backups +217 -> +1
    RB    0.93          0.98                 61-80: +71 -> +14
    WR    0.93          0.88                 none either way
    TE    0.88          0.88                 61-80: +67 -> +25

So the stat lines fix exactly the two things Step 0 isolated -- the QB
ordering and the deep floor at QB/RB/TE -- and are slightly WORSE than the
blend at WR (Rotowire and FantasyPros disagree at WR more than our board
does). The lines also sit 15-25 points below the sheet at RB1-36: Rotowire
is the conservative shop. None of this flips the default: per the brief the
backtest (item 2) decides which market term is default and at what weight.

## 2026-09-02 (18) — projection overhaul, usage-side fix 1: role gating

The usage half projected 2025 per-game rates forward regardless of 2026
role: Jameis Winston (two 2025 starts, 22 PPG) was ~227 on the board,
Rattler ~205, Mills ~193, against ~10-30 from every projector, because a
PPG number cannot say "he will not start". draftkit/role.py scales the
MODEL term by a depth-chart backup's expected share of starting weeks --
P(at least his depth beyond the starters are out in a week) at the
position's ex-ante absence rate (bench.ABSENT_WEEKS), no bye term -- so
QB2 0.15, RB3 0.33, RB4 0.03, TE2 0.17, QB3/TE3 0.

Judgment calls:
* Two sources must agree. The gate fires only when the market rank within
  position is also past teams x starters, OR there is no ECR/ADP at all.
  The second clause was added after the first build missed Rattler and
  Mills: they reached the board through the no-market floor, and "no rank"
  had been read as unknown when it is the market's strongest "backup".
* WR is not gated. Sleeper's receiver chart is three sub-charts (LWR/RWR/
  SWR) with their own orders plus unslotted receivers numbered 6-11; the
  order is not an overall depth (Davante Adams reads RWR 2, Travis Hunter
  SWR 4). The first build zeroed Pearsall and Calvin Austin on that. QB/RB/
  TE charts are single ordered lists; the chart position must also match
  the fantasy position (an H-back filed under RB is left alone).
* Model term only, applied after the market curve is fitted, so the curve
  is still fitted on ungated veteran points. Market-implied players (no
  2025 stats) are untouched -- that is the market half's business (item 1).
* Applied to everyone with one rule; the config carries the starters map
  (QB 1, RB 2, WR 3, TE 1) under projections.role_gate.

Effect (Keefamania / Omnibeta): 14 / 22 players gated, none of them a
starter by either source; Winston, Vidal, Knight, Theo Johnson and Tonges
fall off the Keefamania board entirely; no ungated row moved. Against the
sheet the QB 49-60 band goes +189 -> +20 and RB 61-80 +71 -> +50; what
remains in those bands is market-implied rows the gate cannot reach.
Zero-share players (QB3s) project 0 from the model term; the market curve
still gives them ~200 where it has a rank for them, which is item 1's
case in one line.

## 2026-09-02 (19) — projection overhaul, usage-side fix 2: QB rushing in the usage model

The usage regression (ppg ~ WOPR + high-value touches) is receiving- and
goal-line-centric, so QBs skipped it and a QB's model term was his shrunk
2025 PPG alone. The shrink pulls every high scorer toward the positional
mean and nothing gave credit back for the volume that made the points, so
rushing QBs with short or down 2025 seasons (Daniels 7 games, Lamar 13)
sat under pocket veterans with 17 (Stafford, Prescott). QBs now get their
own regression: ppg ~ 1 + carries per game + offense snap share, fitted on
QBs with 6+ games (41 rows), blended 0.65 shrunk / 0.35 usage like every
other position. Carries per game rather than rush yards: the two are
collinear and carries is the designed-volume signal.

Effect on the Keefamania QB order (rank before -> after): Hurts 6->3,
Lamar 11->9, Daniels 15->11, Murray 22->17, Nix 12->10 up; Stafford 4->8,
Prescott 8->13 down. Only QB rows moved. Against the sheet, QB Spearman
0.81 -> 0.86 (top 36), 0.85 -> 0.89 (all); Omnibeta 0.85 -> 0.88.

What it does not fix, on purpose: Burrow (sheet 4th, board 14th) is a
pocket passer with 8 games at 17.4 PPG in 2025; his case is the market's
expectation of a bounce-back, which is the market half's job and is what
the stat-line source carries (item 1: Burrow 6th on that column). The
blend weight between the two halves is item 2's decision.

## 2026-09-02 (20) — projection overhaul, item 2: the backtest, and what it decided

scripts/projection_backtest.py rebuilds each arm as the pipeline would have
before the target draft and scores it against that season's actuals in
league scoring, 17-game basis, over the T-preseason draftable pool (every
player FantasyFootballCalculator had an ADP for; 0 actual for anyone who
never played). Two pairs, 2023->2024 and 2024->2025, both leagues. Arms:
usage (build_usage at stats_season S, incl. the QB regression), curve (the
log-rank market term on the T-preseason ADP -- ECR history is not
archived), blend (default_projection, configured alphas), lines (Sleeper
week-1 stat lines x 17). Role gate off (no historical depth chart); no
overrides or availability sweep. Reports: reports/projection_backtest.
{keefamania,omnibeta}.md/.json/.rows.csv.

Harness judgment calls:
* Week-1 rows updated after the week-1 Wednesday noon UTC are dropped as
  in-season revisions -- unless (nearly) every row shares one later stamp,
  which is a bulk touch: Sleeper re-stamped all 835 of its 2025 week-1 rows
  on 2025-10-06 while the lines stayed fractional projections (Allen 232.8
  pass yd, 1.63 TD; not his 394-yard game). A midnight-Tuesday cutoff had
  dropped every 2024 row too (stamps run to Tue 03:45 UTC).
* Arms are also compared on the rows ALL four projected (rookies have no
  usage arm; unlined players no lines arm) -- the apples-to-apples column.

What the numbers say (both leagues, both pairs unless noted):
* No arm dominates, and QB 2025 separates nothing (every arm's rank
  correlation is about zero: Daniels 7 games, Burrow 8, Murray 5, Lamar 13).
  Consensus did not "win outright", so the usage model stays.
* The market curve is at least as good as the usage model at RB and WR,
  and usage-only is the worst WR arm in all four league-pairs.
* Rotowire's lines beat every arm on RB MAE in all four league-pairs, and
  lose at QB and TE in both pairs. Not enough to make them the default
  market term; enough to keep the parallel column.
* The alpha grid has ONE stable reading: at WR, every step of usage weight
  above 0 is worse on MAE and on rank correlation, in all four league-pairs
  (Keefamania 2024: 49.6/0.50 at 0 vs 57.3/0.38 at 1; 2025: 61.3/0.56 vs
  63.5/0.47; Omnibeta the same shape). RB flips (2024 wants 0.4-0.6, 2025
  wants 0-0.2), TE flips (0 then 1), QB is flat. Tuning those from two
  seasons would be fitting noise.

Decided:
* projections.alpha_cap_by_position: WR 0.20 -- a cap under the player-
  type alpha, never above it. 0.2 rather than the grid's 0 is the hedge
  against two seasons of evidence. Effect: only WR rows move (65 on the
  Keefamania board; Chase 231 -> 258, Adams 182 -> 155); WR rank
  correlation with the FantasyPros sheet 0.93 -> 0.96/0.97 in both leagues;
  the WR blend arm re-scored in the backtest sits within a point of the
  curve in every pair (in-sample for this choice; recorded as such).
* market_source stays ecr_curve; alphas for RB/QB/TE unchanged; the usage
  model is not reduced to a residual.

What the backtest cannot see, on the record: its population is the
drafted pool, so the deep-tail floor (QB backups, RB 49+, TE 37+) that
Step 0 found and item 1's lines fix is outside its view. The role gate now
handles the model side of that; the market side (a log-rank curve that
never decays) is still open and is the natural follow-up -- curve inside
the ADP pool, lines beyond it -- to be graded the same way once a
population that includes the tail exists (the season replay grader, not
this MAE table).

## 2026-09-02 (21) — projections become an input; the flip waits on the replay gate

The engine's edge is roster-aware timing, not projection modeling.
Projections are now an external input; the modeling code is retired pending
a backtest it has never had. (This supersedes the "projection overhaul";
items 3-5 of that brief are dropped, item 1's Sleeper adapter and the depth
chart rule are folded in.)

Built (draftkit/external.py, projections.source):
* One schema for two sources -- sleeper_id · name · pos · team · pts17 ·
  source · as_of · line. pts17 is the stat line scored in the league's own
  settings as a 17-game total; the engine's `projections.games` (16) is
  applied ONCE, at the end, for every source. Sleeper's gp=18 is ignored.
* Sources in config order, first wins per player: the FantasyPros sheet
  (data/external, read-only, as of 2026-09-01; 476 players matched to
  Sleeper ids by the market table's own matcher, 15 unmatched -- fullbacks,
  Bam Knight, two spacer rows) then Sleeper/Rotowire (555 players) for the
  gaps. K/DEF keep the synthetic ECR-linear projection (no lines exist).
* Non-starters project 0: depth-chart order past the position's starters
  AND a market rank past teams x starters (or no rank at all). WR excluded
  because Sleeper's receiver chart is per slot (LWR/RWR/SWR), not a depth;
  a TE filed under the RB chart is left alone. `contingent_of` names the
  starter ahead. 188 players zeroed in the pool, 9-13 of them on a board.
* The usage model + log(ECR) blend is `projections.source: model`, kept for
  the backtest and for the day it earns its way back. Overrides (confirmed
  only) and the availability sweep apply on both paths.

Verified (reports/input_replay.{keefamania.1396184666897145856,
omnibeta.1395566812157984768}.md; 344 tests; simulate both leagues;
manager --dry-run --module all; consumers of proj_pts read the new csv --
the only header change is three added columns):
* Board vs board rank correlation (proj_pts): QB 0.85 / 0.87, RB 0.93 /
  0.95, WR 0.97 / 0.97, TE 0.89 / 0.93 (Keefamania / Omnibeta).
* The non-starter inflation is gone (Rattler, Mills, Winston, QB3s: 0).
* Replay, our picks by the engine at every slot against the archived
  rivals: Keefamania lineup points +24 on the new ruler (9 slots of 10
  better), -25 on the old ruler; Omnibeta -1 on the new ruler (6/6), -50 on
  the old. Each board wins on its own ruler; the Omnibeta wash on the new
  ruler says the new input does not obviously draft better even by its own
  lights there.
* THE GATE TRIPPED: 63% (Keefamania) and 54% (Omnibeta) of round 1-6 picks
  change. The changes are the QB timing (Allen R3, Daniels R6 in; Maye R5
  and Kittle R6 out) and RB/WR tier order (Henry and Gibbs over Chase Brown
  and McCaffrey; Olave/JSN/Nabers/Wilson swaps). The brief says starters
  moving materially in rounds 1-6 is a stop-and-report, so the default
  stays `model` and the flip is a human call.

Line counts: projections.py 432 -> 559 (the external path and the shared
finish step were added; the model path was not deleted, per the brief),
market.py 256 -> 256, external.py 232 new. The simplification is in the
active path -- external mode is ~120 lines and no fitting -- not yet in the
file, because the retired model still lives there behind the flag.

To flip: projections.source: external, rebuild both boards, re-run
scripts/input_replay.py and read the round 1-6 list again.

## 2026-09-02 (22) — the pick is no longer a click

The Draft button dispatches Yahoo's own Redux thunk `makePick(playerId)`,
which sends `0|league|manager|pickNo|playerId` on the client's socket; the
Autodraft toggle is `setAwayStatus(bool)` (`5`/`6`). Both are reachable as
bound dispatchers on the top-level connected component's props, found by
the same React-tree walk that finds the store. The driver now picks through
`makePick`, verifies against the store that OUR pick number holds that
player, and keeps the DOM click strictly as the fallback. keepAlive clears
`away` through `setAwayStatus(false)`.

Found and fixed on the way (mock 20): the action path generates no user
activity, so Yahoo's ~15-minute idle timer flagged us away and autopicked
before the clear could run. keepAlive now heartbeats `setAwayStatus(false)`
every 240 s and runs before every on-clock attempt. Three consecutive clean
mocks followed (45/45 via the action, eleven heartbeats, no away flag).

Also on the record now: every pick carries the engine's reason, the
best-available-by-projection alternative and the candidates passed on; a
full per-manager trail per mock (scripts/mock_trail.py, reports/mocks/);
and the replay-gate redefinition (accuracy + outcome, churn by tier as a
diagnostic) recorded for the projection-source decision.

## 2026-09-02 (23) — the projection-source gate, pre-registered before it runs

DECISIONS #21 left `projections.source` on `model` because 63% / 54% of
round 1-6 picks changed under the external input. The reviewer's objection
stands: pick churn measures difference, not quality, and keeping the source
with no evidence because the one with some evidence changes picks is
backwards. The gate is redefined here BEFORE the numbers are produced, so
the result cannot move the thresholds.

Arms. `model` = the retired usage + log-rank blend (the `blend` arm of the
backtest). `external` = stat lines from outside; in history the only lines
we have are Sleeper's week-1 lines (the backtest's `lines` arm), so they
stand in for the 2026 sheet + Sleeper combination. The 2026 FantasyPros
sheet itself cannot be judged until 2026 is played; this is stated in the
report, not buried.

Test 1, accuracy (scripts/projection_backtest.py rows, both leagues, pairs
2023->2024 and 2024->2025, rows every arm projected): pooled MAE over all
four positions and both pairs, and the n-weighted mean of the per-position
Spearman. external FAILS if its pooled MAE is more than 2% above the
model's, or its weighted Spearman more than 0.02 below, in either league.
Otherwise it passes (ties pass: "not worse").

Test 2, outcome (scripts/source_gate.py): for each league and history
year, both arms are built into boards through the production code
(add_vorp, build_tiers, handcuff and upside flags) and replayed through the
SAME engine at every draft slot against rivals who draft in that year's
FantasyFootballCalculator ADP order (Omnibeta is a first-year league; no
archived 2024/2025 drafts exist, and ADP is the average of real drafts).
K/DEF are absent from the history pools and are removed from the slots for
both arms alike. Each drafted roster is graded on the ACTUAL season points
of its best legal lineup -- a ruler neither board wrote. external FAILS if
its mean lineup points over all slots, pairs and leagues are more than 1%
below the model's. Slot wins/losses and per-pair means are reported.

Diagnostic, not a gate: picks that change on the 2026 archived drafts
(scripts/input_replay.py), now also by TIER of the player the old board
took, and the ten largest.

Decision rule: both pass -> `projections.source: external`, boards rebuilt.
Either fails -> stays `model`, numbers recorded. One passes, one fails ->
reported to the human with both numbers; no flip without the call.

Not part of this gate: the Yahoo mock-room projections as a third source
(a live room is needed to read them; recorded separately when captured).

### Result (same day): STAY on `model`. Both tests failed, cleanly.

reports/source_gate.md (+ .json), scripts/source_gate.py, tests/test_source_gate.py.

* Accuracy: pooled MAE 57.8 -> 60.8 in Keefamania (+5.3%), 63.0 -> 66.0 in
  Omnibeta (+4.7%); weighted Spearman -0.011 / -0.003. Threshold was 2% /
  0.02. The cells agree with the earlier backtest: the lines win at RB in
  every cell and lose at QB, WR and (mostly) TE.
* Outcome: 44 slot-drafts, actual-points lineups. model 1563, external 1539
  (-1.55%; threshold 1%); external better in 19, worse in 25. Split by
  league: external AHEAD in both Keefamania years (+23, +83) and BEHIND in
  both Omnibeta years (-127, -51). Consistent with the accuracy cells --
  the 12-team, two-flex league leans hardest on WR depth, where the lines
  are weakest. Zero engine errors; board sizes within 10% between arms.
* Churn (diagnostic only, 2026 archived drafts, model vs external boards
  built side by side today): Keefamania 99/150 picks change, Omnibeta
  117/180. By tier of the old pick: T1 44% / 54%, and 73-93% from T3 down.
  So the churn is not confined to the bench -- but churn decided nothing
  here; the two quality tests did, and they went the same way.

What this does and does not say. It says Sleeper's week-1 lines, as a
season projection, are not better than the blend on two seasons of
evidence, and drafting from them did not produce better rosters on
average. It does NOT grade the FantasyPros sheet; that waits for 2026.
The external path stays built and selectable; the sheet and lines remain
parallel columns on the board (proj_consensus_pts) for the human eye.

Threshold honesty: had the outcome threshold been 2% the outcome half
would have passed and the decision would have been "split" -- the
accuracy half fails either way, so no threshold in the neighbourhood
flips the result.

### Correction (same day, from the code review): the rivals were not identical

The review found that Test 2's rivals drafted from each ARM'S OWN board, and
the external board lacks every player Sleeper never lined (McCaffrey and
Higgins in 2024; Rice, Godwin, Judkins in 2025 -- 7/8/10/18 per pair), so
the two arms faced different rivals and the model engine could draft
players the external arm could not. The round count was also set by the
smaller board. Both fixed: one shared rival list per year (the pool in ADP
order, taken whether or not a player is on our arm's board), depth from the
shared pool (13 rounds in all four pairs). Re-run:

* Accuracy: unchanged (it never depended on the replay).
* Outcome: model 1558, external 1540 (-1.20%, threshold 1%); external
  better in 20 of 44, worse in 24. Keefamania +13 / +98, Omnibeta -118 /
  -43. Verdict unchanged: STAY on `model`. The correction moved the number
  toward external by a third of a point per cent and did not cross the bar.

Also stated in the report now: the history rows carry no team or route
data, so the handcuff and RB-receiving upside flags are inert on the gate's
boards for both arms (only the rookie path is live).

## 2026-09-02 (24) — review of the day's code, and a prune

Review (8 finder angles, 1-vote verification, 10 findings, all confirmed)
of the mock-trail, heartbeat and gate commits. Fixed, with tests where the
defect was testable:
* the gate's rival-pool and round-count flaws above;
* heartbeat: a throwing setAwayStatus retried every ~1 s cycle and its note
  would evict the whole log; the timestamp is now stamped before the call;
* keepAlive walked the React tree every cycle when no action registry
  exists (click-path rooms); the walk now runs only when a beat is due, and
  a miss is remembered for 10 s;
* pickRecord re-ranked the post-pick state for `passed_on`; it now takes
  the decision-time list from draftTop;
* the trail producer lived in a console snippet: `DK.trail()` now composes
  the dump from the store and the retained records and POSTs it;
* scripts printed non-ASCII (Δ) and crashed when piped on Windows;
* league shape (teams, rounds, starter slots) is read from the league
  yaml's `expected:` block by one helper (engine_parity.league_shape;
  omnibeta.yaml gained its `roster:`), replacing three hand-typed tables;
* one board pipeline (draftkit.tiers.finish_board) for cmd_tiers, the
  baseline bake-off and the gate -- the gate's copy had skipped the
  contingency map;
* one lineup grader (slot_replay.lineup_points with slots/key) instead of
  three; one spearman import instead of four copies;
* input_replay counted tiers by re-running the whole replay; now one pass;
* ranks broke ties by row order, so identical rebuilds differed by a few
  tied rows; VORP and value ranks now tie-break on sleeper_id, and two
  consecutive rebuilds of the Keefamania board are byte-identical;
* runbook, protocol doc, draft-day .bat, README and package.json no longer
  describe the churn gate as pending, the poller as live, or the repo as
  single-league.

Pruned (zero readers, superseded, or one-off): the CDP poller and its .bat,
mock_cycle.py, the pre-bridge scratch boards and plan.json under
data/draftrig, the haircut board diff. .gitignore now covers the rig's and
harness's scratch. Held on purpose: vona_replay.py and its validation
report (the only controlled VONA evidence), baseline_bakeoff.py (decided a
shipped value), the availability/override research notes (provenance for
live data files).

## 2026-09-02 (25) — B1: the survival calibration record, and a defect in the old one

Plan: docs/plans/2026-09-02-final-form-and-survival-sim-plan.md (approved
today). Step B1 is the enabling layer for the refit; nothing flips.

The defect. draftlog logged `my_next_pick = next_pick_for_slot(cp)`, which
is cp ITSELF when I am on the clock, while the sim's window at that moment
runs to my FOLLOWING turn (tracker.urgency_report). clv_retro then scored
`survived = picked_at >= my_next_pick`, so every on-clock prediction graded
as survived. The n=67 behind `survival_shrink: 0.55` was scored that way.
Rescored against the real horizon (reports/survival_calibration.md), the
human room's three legacy buckets read:

| bucket | old n / observed | corrected n / observed |
|---|---|---|
| 50-69% | 9 / 44% | 5 / 0% |
| 70-89% | 19 / 68% | 10 / 30% |
| 90-100% | 28 / 75% | 40 / 82% |

Pooled over every room (n=147: one human Sleeper room, three Sleeper bot
mocks, four Yahoo autopick mocks read from the trails' prose), predicted
70-89% observed 42%, predicted 90-100% observed 86%. The sim is more
overconfident in the middle and LESS overconfident at the top than the
0.55 map assumed. The shrink is retained provisionally until step B7's
refit; B2 does not wire the decision path to it before then.

Built:
* urgency report carries `survival_raw` (Monte Carlo frequency) beside
  `survival` (calibrated, displayed); calibrate(p, 1.0) returns p exactly.
* recs events: `window_start` and `my_next_pick` from the sim's window;
  per recommendation `sleeper_id, adp, market, survival (raw),
  survival_shown, best_now, e_best_next, urgency`; per event the knob set,
  the rivals' needs and the away slots. The reconstructed (bot-burst) event
  captures the report while rewound. `DraftLog.snapshot()` is the bridge's
  per-state hook.
* the bridge: one `plan_rows` for the CLI and the server (rows carry
  s/sr/e/b), `log_plan` -> data/logs/yahoo_<room>.jsonl; the driver passes
  s/sr/e through rankFromPlan and keeps them on pick records and passed_on.
* scripts/fit_survival.py: the row builder (horizon always recomputed;
  structured field first, then shown field, then either prose phrasing
  un-shrunk by the logged shrink; trails un-shrunk by 0.55 -- an
  assumption stated in the report), `--report-only`. clv_retro delegates to
  it.
Tests: 8 new (urgency, draftlog x4, bridge x2, driver) + tests/test_fit_survival.py (5).

### B3 (same day): knobs hoisted, one read site, nothing moved

`need_damp`, `qb_filled_damp`, `qb_damp_until_round`, `kdef_early_damp`,
`kdef_typical_round` are parameters of simulate_survival (defaults = the
old constants), Tracker class attributes, and `engine:` keys at today's
values; `run_ratio`, `autopick_sigma_scale`, `rival_needs_update`,
`away_slots` are declared now and take effect in B4/B5/B6. One knob list
(`Tracker.ENGINE_KNOBS`) read by `Tracker.apply_engine_cfg`, which the
Sleeper constructor, the Yahoo bridge and `engine_parity.make_tracker(cfg=,
overrides=)` all call -- the bridge's hand copy is gone. A same-seed test
pins that the explicit defaults reproduce the implicit call exactly.

## 2026-09-02 (26) — B7: the survival refit, pre-registered before it runs

What is fitted. sigma_early, sigma_late, reach_prob, need_damp, by
coordinate search on a coarse grid: sigma (4,6,8,10) x (15,21,27,35) at
reach 0.15, then reach_prob (0, .10, .15, .25, .35), then need_damp (.15,
.30, .50). autopick_sigma_scale is fitted only once step B5 exists (it has
no effect before). Stated plainly: this yields THE BEST POINT ON THE GRID,
not identified parameters, on one human room plus bot and autopick mocks;
no value is reported finer than its grid step.

How. scripts/fit_survival.py --fit re-runs the simulation on every archived
state (every second pick, the room's real seat) with the production board
for that league, draft-day ADP from the FFC snapshot preceding the draft
(Yahoo rooms keep the board's Yahoo rank), survival_shrink 1.0, sims 200
for the search and 1000 for the confirmation; scores the RAW survival
vector of every pooled player against the room's actual picks. Objective:
mean over room types of the per-type log loss (equal weight per type, so
four autopick rooms cannot outvote the one human room). Three calibration
views are always reported: pooled, human room, autopick rooms.

Acceptance, fixed now:
* Calibration: raw predicted vs observed within 8 points in every bucket
  with n >= 15, on the pooled real-seat rows AND on the human room alone. A
  pass carried by bot/autopick rooms while a human bucket with n >= 15
  fails is SPLIT: recorded, no flip without the human's call.
* Outcome: scripts/slot_replay.py, fitted knobs vs current, identical
  harness knobs otherwise, both leagues, every slot: mean projected lineup
  points not worse (ties pass); per-slot wins/losses reported.
  keefamania: slot_replay.py --league keefamania --draft-id 1396184666897145856 --teams 10 --board tiers.keefamania.csv --set ...
  omnibeta:   slot_replay.py --league omnibeta  --draft-id 1395566812157984768 --teams 12 --board tiers.csv --set ...
* On pass: survival_shrink 1.0 and the fitted knobs into config.yaml,
  Tracker class defaults, engine_parity (shrink only), draft_driver.js
  SURVIVAL_SHRINK; then B2 wires the decision path to the calibrated vector.
* On fail: the SIGMA-ONLY refit (sigma fitted, everything else at today's
  values, shrink 1.0) becomes the default -- never 0.55, which #25 showed
  was fitted to mis-scored data. If even sigma-only fails the bar, the
  shrink is refit on the rescored rows as a stopgap and this entry says so.
Also reported, not a gate: the empirical need damp implied by rivals'
closed-slot picks against the ADP mass, by room type, next to the 0.15 in
use.

### B2 measurement (same day): joint vs carry expected-best

scripts/ebest_parity.py, 40 random mid-draft states per league, sims 1000,
production knobs. Urgency from the Monte Carlo JOINT expectation vs the
carry (independence) formula over the calibrated survival vector
(reports/ebest_parity.md):

| league | top-1 unchanged | mean abs delta urgency | max abs delta |
|---|---|---|---|
| keefamania | 39/40 | 1.2 pts | 6.8 pts |
| omnibeta | 39/40 | 1.2 pts | 8.2 pts |

The pre-registered bar was top-1 unchanged on >= 38/40 AND max delta < 2
points. The second half fails, on tight-end markets above all (a thin
market where one survivor dominates, so independence overstates the
expected best by 6-8 points). Decision, as pre-registered: the joint
expectation stays Python's definition of e_best_next; the carry formula is
the JS mirror's client-side approximation, documented with this tolerance
(mean 1.2, max 8.2 points; 1 top-1 flip in 40 per league), and the report
carries both numbers (`e_best_next_joint`, `e_best_next_carry`) so the gap
stays measurable. The decision path is wired to the calibrated vector after
B7 (below).

### B7 result (same day): the raw simulation is calibrated where the shrink said it was not; the low end splits

reports/survival_fit.md (+ .json), reports/survival_fit_point.*.json,
reports/ebest_parity.md. 8 rooms, 40,414 prediction rows per knob set at
the confirmation (sims 1000, every second state, real seats). Wall time
726 s for the search.

The first finding is about the shrink itself. With NO shrink, the raw
simulation at today's knobs is calibrated from 50% up in every view:
pooled predicted 61 / 82 / 97 vs observed 65 / 84 / 98; the human room
61 / 81 / 97 vs 68 / 84 / 97. The live 0.55 map would display that 97% as
76% against an observed 98%. #25 found the n=67 behind the shrink was
mis-scored; this confirms the direction of the error: the sim was not
overconfident at the top. Where it is off is the LOW end in the human
room: players the sim gives 20-50% survive more often than that.

Three knob sets, shrink 1.0 throughout:

| knob set | objective | human loss | calibration bar | outcome vs today (by-slot lineup pts) |
|---|---|---|---|---|
| current (6/27, reach .15, need .15) | 0.2114 | 0.2345 | human PASS (max miss 7); pooled FAIL one bucket by 1 pt (30-49: pred 41 obs 32) | identical by construction |
| sigma-only (4/27, reach .15, need .15) | 0.2097 | 0.2359 | pooled PASS; human FAIL 0-29 (22 vs 36), 30-49 (41 vs 50) | Keefamania tied 10/10; Omnibeta +9.0/slot, 3 better 0 worse 9 tied |
| fitted (4/27, reach .10, need .30) | 0.2060 | 0.2336 | pooled PASS; human FAIL 0-29 (21 vs 34), 30-49 (40 vs 52) | Keefamania -0.7/slot (0 better 1 worse 9 tied); Omnibeta +9.0/slot (3/0/9) |

Empirical need damp (closed-slot take rate against the ADP mass): human
0.44, Sleeper bots 0.31, Yahoo autopick 0.49 -- all well above the 0.15
in use; the grid's best was 0.30 (its top value was 0.50 and lost).

Applying the pre-registered rule: the fitted point is a SPLIT (pooled
passes, human buckets with n 122 and 218 fail) and also fails the outcome
half on Keefamania by 0.7 points per slot. The declared fallback, the
sigma-only refit, passes the outcome half in both leagues but shows the
same human-room split. No candidate passes both halves outright, so
nothing flips on the fitter's authority; the choice is recorded here for
the human's call:

  (A) today's knobs, shrink 1.0 -- the human room passes every bucket,
      no pick changes, the shrink is retired;
  (B) sigma-only, shrink 1.0 -- better objective and +9/slot in the
      Omnibeta replay, at the cost of the human low end;
  (C) fitted -- best objective, fails the Keefamania outcome bar.

Recommendation on the record: (A). The real rooms that matter are human
(Omnibeta) or unknown (Keefamania on Saturday; the mocks were 80-90%
autopick, the league will not be); the human-room calibration is the one
to protect, and (A) is the only set that holds it in every bucket. Either
way the 0.55 shrink is retired -- every candidate says so. B2 follows the
call: with shrink 1.0 the calibrated vector IS the raw vector and the
decision path is consistent by construction; the carry formula stays the
JS approximation (measured: mean 1.2, max 8.2 points).

### Decided (same day, the human's call): (A) -- shrink retired, knobs unchanged

`survival_shrink: 1.0` in config.yaml, the Tracker class default, the
replay harness and the in-page driver's constant. No pick changes (the
decision path never read the shrink); the displayed chances now equal what
the simulation says, which the re-scored data supports from 50% up. The
human low end (sigma / noise shape, not a shrink) stays on the list with
the need-damp evidence (empirical 0.31-0.49 vs 0.15 in use) for a later
fit on more human rooms. Any non-1.0 shrink set in future prints a
one-line warning: display and decision would disagree again.

B2 closed with it: the decision is the joint expectation over the
simulated draw; with the shrink at 1.0 the displayed vector is that draw;
`e_best_next_carry` stays in the report as the JS mirror's approximation
with its measured tolerance.

### Addendum (same day): five Yahoo results emails as rooms; the early mock log is unverified

Gmail holds five "Your Mock Draft Results" emails, all from 2026-08-31
15:45-18:56 PT (seats 3 partial, 1, 2, 4, 5). scripts/yahoo_mock_email.py
turns each into the trail shape (data/logs/mocks/mock_email<id>.json,
picks with team ids, managers, our seat, no pick records); the fit reads
them as room type `yahoo_email`. Their picks match none of the narrative
log's mocks by seat or roster (best overlap 6 of 15 names), and the first
is Yahoo's Instant Mock against bots, which the rig never used. Either
they were drafted by hand that afternoon or the log's mocks 1-9 rosters
record what the driver believed rather than what Yahoo did -- until mock
13 "verified" meant only that the roster grew. Provenance is left open in
the log; the rooms enter the fit through their RIVALS' picks only, which
are real either way.

With the five rooms added (n 65,758 rows at sims 1000): current knobs
objective 0.2022 (yahoo_email loss 0.1745), sigma-only 0.1996 (0.1692).
The email rooms behave like the autopick rooms: at the low end the sim
OVER-predicts survival for them (0-29%: predicted 25%, observed 13%),
the opposite of the human room (predicted 25%, observed 30%). So the two
room kinds pull the low end in opposite directions and no single sigma
fits both; the human view is the one the decision protects, and (A)
stands. The open item is a per-room-kind noise model (B5 gives Yahoo
autopick seats their own sigma scale; that is where this belongs).

## 2026-09-02 (27) — B5: autopick rivals are modelled as what they are

Yahoo's 'away' managers are drafted by Yahoo's autopick, which walks its
default rank and fills every starter slot before any bench slot. Before
this they were simulated as noisy humans with weak need weighting -- and
in the Yahoo mock rooms 8-9 of 10 seats were away. Now: the driver sends
each drafted pick's team id and the current away team ids; the bridge
maps team ids to draft slots through the picks (DOM path: no ids, no
mapping, every rival human -- DATA MISSING, never team id = slot);
`Tracker.away_slots` marks them and `_rival_states` flags each rival
`autopick`. In the sim an autopick rival gets sigma x autopick_sigma_scale
(0.5, a prior until fitted on the Yahoo rooms), NEVER reaches, and while
any starter slot is open a non-filling position is weighted
autopick_need_damp (0.02) -- MORE need-constrained than a human, not less.
K/DEF still wait for their rounds. On Keefamania the board's adp already
IS Yahoo's rank (the league-scoped yahoo_adp override), so the likelihood
centres on the list autopick walks. The reach draw is now consumed at
every reach_prob, so reach A/Bs and autopick on/off share one random
stream. Sleeper path: no signal, nothing flagged. Gate: tests (three sim
behaviours, the id->slot mapping and its degrade) now; one live mock to
see non-empty away_slots in the bridge log is still owed, and the
autopick stage of the refit runs after it.

## 2026-09-02 (28) — B6: a rival who picks twice in my window consumes his needs

At a snake turn every team between me and the wall picks twice inside my
window, and the sim handed each of them the same needs for both picks, so
it could give one rival two quarterbacks. Now each rival carries a
per-position multiplier VECTOR; slots that appear more than once keep a
per-sim needs copy, `snake.consume` (moved from planner, re-exported)
shrinks it by what the sim just handed them, and only that rival's LATER
picks are re-weighted. Autopick rivals are updated too -- starters-first is
a needs rule, so it matters more for them, not less. Slots that pick once
keep the precomputed vector: numerics identical to before (tested, same
seed). `rival_needs_update: false` restores the old behaviour.

Test: same slot twice with QB the only open slot -> the second QB survives
+30 points more often than against two different QB-needy rivals; with the
flag off the two cases agree within 0.1.

Perf (sims 1000, pool 100, FLEX market): before this plan 0.39 s at 9
rivals / 0.94 s at 22; after B4's relative run detector 0.55 / 1.59; after
B6, with the detector rewritten as running counts (one boolean mask per
pick instead of a Python window scan), 0.56 / 1.58 -- inside the
pre-registered <= 2x budget (0.80 / 1.88). sims stays 1000.

## 2026-09-02 (29) — B4: the run detector measured relative to expectation; the old rule keeps the default

The old detector fired on an absolute count -- two of a position in five
picks -- which in an RB/WR-heavy draft is the normal state, so the 1.5
boost was a near-constant multiplier on the two most common positions.
Built: a run is now count >= run_min AND count > run_ratio x the model's
own expected count for that position over the window (its share of the
pick mass at each pick, history picks scored on the plain ADP likelihood);
run_ratio = 0 reproduces the absolute rule exactly. Also fixed: on the
Yahoo path and in every replay the picks carry no metadata, so the
detector read "" for every real pick and never fired on history; the
position now comes from the board (Tracker._pick_pos).

Gate, pre-registered (slot_replay, both leagues, every slot, production
reach, relative vs absolute): Omnibeta identical on 12 of 12 slots;
Keefamania identical on 9 of 10 and one slot 1 point lower (mean
-0.1/slot). "Not worse on both leagues, ties pass" is not met, by a hair,
so `run_ratio` ships at 0 -- the absolute rule -- and the relative rule
stays selectable for a re-test once more rooms exist. Tests pin both
behaviours (expected-share positions never trigger at 1.5; a relative
surplus does; 0 restores the old firing).

## 2026-09-02 (30) — A1: sources averaged per stat, dispersion columns, ESPN — pre-registered, ships OFF

Built. draftkit/espn.py (public kona_player_info endpoint with the
X-Fantasy-Filter header, cache-first, stale-on-failure, a thin payload =
"filter ignored" = unavailable), external.from_espn (espn_id through the id
map first, the market's name matcher second, unmatched RETURNED),
external.combine(mode='first'|'mean'): 'mean' is the equal-weight per-stat
mean of every source carrying the player, scored ONCE (a stat one source
omits counts as 0 for it); because scoring is linear that equals the mean
of the per-source scores, so n_sources / pts17_sd / hi / lo are the spread
of those scores. Carried as n_sources / proj_sd / proj_hi / proj_lo on the
board (both paths; null for overrides and zeroed players), through the
parity loader, the bridge loader and the browser export. Config:
projections.external.combine: first (the 2026 default), sources
[sheet, sleeper]; espn is a selectable third source.

Frozen today: reports/forward_2026.<league>.rows.csv -- the 2026 arms
sleeper / espn / mean / sheet / model on the 17-game basis, one row per
board player, EACH with its own source date (sleeper_as_of, espn_as_of,
sheet_as_of, model_built). scripts/forward_snapshot.py --score (January)
joins 2026 actuals and REFUSES any row whose latest source date is after
kickoff 2026-09-10.

Gate (judged when 2026 is played; nothing flips before). Candidate `mean`
vs rivals sleeper, espn, sheet, model. Population: board players with a
2026 ADP inside the draft, rows every arm projected. Test 1: pooled MAE and
n-weighted Spearman on 2026 actuals, both leagues; Test 2: scripts/
source_gate.py --rows <forward csvs> --candidate mean --rivals
sleeper,espn,sheet,model on the archived 2026 drafts with one shared rival
list, lineups graded on 2026 actual points. Rule: mean not worse than EVERY
rival (MAE <= 1.02x, Spearman >= -0.02, outcome >= 0.99x) in both leagues.
Pass -> combine: mean and sources [sleeper, espn] (and #23's source
question reopens with these numbers). Stated plainly: ESPN has no
2023-2025 history in this repo, so the mean arm cannot be scored on the
backtest pairs; the Sleeper-only history verdict (#23) stands until then.
Mechanical pre-ship check recorded below: ESPN coverage of Sleeper-lined
players with ADP <= 180, and unmatched names.

Identity: with combine: first the four reference boards (model/external x
Keefamania/Omnibeta) must come back IDENTICAL on every existing column;
the four new columns are the only additions.

### A1 result (same day): built, frozen, identical with the flag off

* ESPN fetched live through the filter header: 193 of the 199 Sleeper-lined
  Keefamania board players (97%) and 224 of 237 on Omnibeta (95%) -- above
  the 90% pre-ship bar. Unmatched names are in the build report.
* Forward snapshots frozen: reports/forward_2026.keefamania.rows.csv (238
  rows) and .omnibeta (294), arms sleeper / espn / mean / sheet / model with
  per-source dates; the January scorer refuses any row dated after
  2026-09-10.
* Identity with combine: first, all four reference boards IDENTICAL on
  every pre-existing column; the only additions are n_sources / proj_sd /
  proj_hi / proj_lo.
* scripts/source_gate.py generalised to --candidate / --rivals / --rows
  (pass = not worse than EVERY rival); the defaults reproduce the #23 run
  (population = rows every backtest arm present projected, plus the arms
  under test).
Nothing flips: combine stays first, sources stay [sheet, sleeper], the
gate is judged on 2026 actuals.

### Reproduction check of the generalised gate (same day)

scripts/source_gate.py with its defaults against reports/source_gate.md:
Test 1 (accuracy) reproduces the #23 tables line for line. Test 2 does
not, and should not: the replay runs the CURRENT engine, which now carries
B4/B5/B6 (the relative-detector plumbing, autopick flags -- none in a
Sleeper replay -- and the within-window needs update), so the outcome
numbers move: model 1561.7, external 1536.6 (-1.61%; was -1.20%),
external better in 20 of 44, worse in 24 (unchanged). Verdict unchanged:
STAY. The generalisation's own arithmetic is pinned by tests
(tests/test_source_gate.py), not by this diff.

## 2026-09-02 (31) — A2: the positional missed-games table, pre-registered

Pre-check, measured before the table touched anything: each source's season
line over 17 x Sleeper's week-1 line for five healthy starters (Gibbs,
Allen, Nacua, Bowers, B. Robinson): FantasyPros sheet 0.98, ESPN 0.98,
Sleeper/Rotowire 0.92. The sheet and ESPN are full-season totals; Sleeper's
season line already embeds about one missed game. Recorded as
external.SOURCE_GAMES_CONVENTION; a Sleeper-sourced row keeps the uniform
scale so it is never discounted twice. Five players is thin and is said so.

The table (scripts/derive_absence_bands.py -> data/processed/
absence_bands.json, tracked): mean missed games by position x ex-ante
rank band, starters by the prior season's total, 2019-2025 pairs, zero-game
seasons excluded (biased LOW). Pooled mean 3.15 (n 839). QB 2.49 / 2.63 /
4.30; RB 2.81 / 3.46 / 3.44 / 4.39; WR 2.76 / 2.46 / 2.60 / 3.44; TE 2.78 /
3.09 / 2.79. The last band is the reliably worse one at QB, RB and WR; TE
is flat. Leak-free tables per backtest pair (through 2023: pooled 3.30;
through 2024: 3.22) for the gate.

Applied (draftkit/games_table.py, projections.games_table.enabled, OFF)
as games - (missed[pos, band] - pooled_mean): only cross-cell differences
move the board; the band comes from the provisional market rank computed
before scaling, never from the projection; off-table ranks and K/DEF keep
the uniform games; per-player durability stays forbidden. One helper feeds
all three scale sites (external, model, the consensus column at its join).

Gate, fixed before the numbers: scripts/games_table_gate.py applies the
leak-free per-pair table to the #23 rows as `blend_gt` / `lines_gt`
(non-null exactly where the base arm is); then source_gate.py --candidate
blend_gt --rivals blend (and the lines twin). Test 1: pooled MAE ratio
<= 0.99 in BOTH leagues (an improvement claim must improve) and weighted
Spearman >= -0.02. Test 2: actual-points outcome >= 0.99x over the 44
slot-drafts. Pass -> enabled: true, boards rebuilt, churn by tier recorded
as a diagnostic. Any fail -> stays off, numbers recorded. Identity with the
table off: the four reference boards must come back IDENTICAL.

### A2 result (same day): the table makes both arms LESS accurate; stays off

reports/games_table_gate.md (blend_gt vs blend), reports/
games_table_gate_lines.md (lines_gt vs lines); rows in reports/
projection_backtest.<league>.gt.rows.csv.

Test 1, pooled MAE ratio candidate / base (required <= 0.99 in both):
blend_gt 1.023 Keefamania (59.1 vs 57.8, n 254), 1.020 Omnibeta (64.3 vs
63.0, n 301); lines_gt 1.038 Keefamania (63.1 vs 60.8), 1.031 Omnibeta
(68.1 vs 66.0). Weighted Spearman within +-0.004 everywhere. FAIL, all
four cells, in the wrong direction: scaling a projection by the band's
historical absence rate adds error rather than removing it. Per cell the
table helps RB (MAE down 1-3 points in every RB cell) and hurts QB, WR and
TE, which is the pattern of a signal that is real for one position and
noise dressed as signal for the others.

Test 2, actual-points outcome over the 44 slot-drafts: blend_gt 1544.1 vs
blend 1561.7 (-1.13%, better 13 / worse 27 / tied 4) FAIL; lines_gt 1551.4
vs lines 1536.6 (+0.96%, 23 / 17 / 4) pass. The pre-registration required
BOTH tests; the accuracy half fails outright. Decision: games_table.enabled
stays false; boards untouched; identity IDENTICAL x4 with the table off.

Defect found while reading the first result, fixed before this was
recorded: source_gate.py still wrote #23-style alias keys (`blend`,
`lines`) beside the arm-named keys. For the lines_gt-vs-lines run the
alias `lines` overwrote the rival's own grade with the candidate's, so the
first outcome summary compared lines_gt with itself (44 ties, "+0.0%").
The per-slot tables were right, which is how it was caught. Aliases are
gone; every value is keyed by its arm name and render() reads the names;
regression test added; the #23 default run reproduces the committed
accuracy tables byte for byte, and its outcome half matches the
reproduction check recorded under #30 (-1.61%, stay).

## 2026-09-02 (32) — A3: dispersion in the late-round objective only, pre-registered, OFF

From upside_from_round the engine ranked a market's candidates on VORP x
1.15 for role-quality "upside" players. Built: with `late_round_dispersion`
on, a candidate whose projection carries a spread across >= 2 sources
(proj_sd, plan A1) ranks on VORP + dispersion_lambda x spread instead; the
boolean multiplier remains the rule for everyone without such a spread, so
the flag is inert by construction while combine: first (every spread is 0).
Nothing enters VORP, tiers, the planner or the fallback points. The
rationale says "sources disagree by +-N pts (k sources, lo-hi)". Mirrored
in the in-page driver's local fallback. Naming stays neutral: the word
upside describes the existing role-quality gate, not this.

Gate, fixed now: dispersion_lambda = 0.5, chosen in advance, no grid on the
outcome. scripts/dispersion_replay.py: both archived 2026 drafts, every
slot, flag off vs on on the production board, graded on 2026 ACTUAL
lineup points (the forward snapshot scored in January); projected points
and churn by pick are printed now as diagnostics. Rule: on must be
>= +0.5% mean over the 22 slots AND not worse in either league.
Prerequisite: combine: mean on the board (A1's gate); until then the
replay exits with "no dispersion on this board". Judged January 2027; off
for the 2026 drafts. Identity: flag off, four boards IDENTICAL.

### A3 result (same day): built, inert, identical

Flag off: the four reference boards IDENTICAL. dispersion_replay.py on both
leagues exits with "no dispersion on this board (0 players with a spread
from >= 2 sources)", as the entry predicted under combine: first. Tests:
off keeps the multiplier ordering; on prefers the wider spread at equal
value from round 8 only; degrades to the multiplier when sd is missing or
comes from one source. Nothing to judge until A1's mean-combine is on.

Driver parity (engine_parity.py, 40 states, seed 7, Keefamania board):
17/40 identical top pick, 20/40 same position, 24/40 in the engine's
top 5 -- and exactly the same three numbers with the driver as it was
before A3 and before B5. So this step changed nothing on the in-page
path, and 17/40 is the STANDING gap between the in-page fallback
(`rank().source == "local"`, a compact board with no markets) and the
engine the bridge serves. It is a labelled fallback, not the live path;
the gap is recorded here so nobody reads it as a regression later.

## 2026-09-02 (33) — A4: the flex split derived per league; a bench allowance; pre-registered

onboard.derive_baselines spread every flex slot RB 45 / WR 45 / TE 10, a
heuristic. Built: scripts/derive_flex_split.py walks the league's own board
(remove teams x dedicated starters per position by projected points, fill
teams x FLEX greedily; the mix of those flex starters is the split) and
`--write` persists it as `flex_split:` in the league yaml. It is a league
fact -- it depends on league size, lineup and the board -- so it is stored
per league and re-derived, never copied. Resolution in derive_baselines:
the yaml block, else FLEX_SPLIT_BY_FORMAT[format_key(scoring)] (frozen
today from the two derivations, for a league straight after onboard), else
the legacy 45/45/10 for callers that pass neither (byte-identical). `verify`
reads only `expected:`, so it ignores the block.

Derived today (model boards; the external boards as a sensitivity read):
Keefamania 10 x 1 W/R/T -> RB 0.80 / WR 0.20 / TE 0 (external 0.60 / 0.40);
Omnibeta 12 x 2 FLEX -> RB 0.333 / WR 0.667 / TE 0 (external 0.25 / 0.75).
TE never reaches a flex slot on any of the four boards. The 0.2 swing
between boards is the honest precision of the number.

Bench allowance (`bench_allowance=True`): RB/WR demand x (1 + (absent weeks
+ bye) / 17) from draftkit.bench's position base rates -- the starters a
roster expects to have out in a given week, which it insures from the
bench. QB/TE/K/DEF untouched.

Gate, fixed before the numbers: scripts/baseline_bakeoff.py per league on
its own archived 2026 draft, every slot, the league's own starter shape
(the old script graded Omnibeta on the Keefamania shape; fixed), candidates
`yaml` / `flex` / `flex+bench`, scored on projected points of the starting
lineup (baseline-free; no arm can grade itself). Rule: a candidate replaces
`replacement_baselines` in a league only if its mean >= the yaml's AND it
wins at least as many slots as it loses; ties keep the yaml. Expected small
(the planner measures against what you would end up with, so the baseline
stopped steering the draft: 0.4 pts across three candidates on 2026-09-01);
"no change" is a valid recorded result. The split is stored regardless of
the outcome; only the baselines wait on the gate, and they change per
league by re-deriving.

### A4 result (same day): Keefamania no change; Omnibeta passes by a hair and the archive rule holds

reports/baseline_bakeoff.{keefamania,omnibeta}.md.

Keefamania (10 slots): yaml QB10/RB24/WR24/TE11 mean 1831.3; flex
QB10/RB28/WR22/TE10 mean 1831.3, 0 better / 0 worse / 10 tied -- the
derived split drafts the identical ten rosters; flex+bench
QB10/RB35/WR27/TE10 mean 1829.0, 0 / 1 / 9. Keeps the yaml.

Omnibeta (12 slots): yaml QB12/RB40/WR60/TE12 mean 2172.4; flex
QB12/RB32/WR40/TE12 mean 2172.8 (+0.4), 2 better / 2 worse / 8 tied;
flex+bench QB12/RB40/WR49/TE12 mean 2167.3 (-5.1), 1 / 3 / 8. By the rule
as written, `flex` passes for Omnibeta (mean >= yaml, wins = losses).

Applied: nothing moves in either yaml. The pre-registration above missed a
standing constraint the Omnibeta yaml has carried since the draft: its
baselines "stay as drafted for the season's archive", because the in-season
manager's valuations must stay comparable to the draft-day board. Two
protocols conflict; the older, explicit one wins, and re-pricing a league
that is mid-season on a +0.4-point, 2-2-8 result is the riskier move. The
pass is recorded here and the derived block (`flex_split:` in the yaml)
stays; `flex` becomes Omnibeta's baseline at its 2027 re-onboard, which
re-derives from that season's board anyway. The bench allowance loses in
both leagues and stays off.

What the result says about the model: as predicted, the baseline stopped
steering the draft once the planner measured against what you end up with
(Tracker._fallback_points); across 22 slots and six candidates the spread
is 0.4 points. The split itself is still worth storing -- it is what
`onboard` hands a new league instead of 45/45/10 -- but it is not a lever.

## 2026-09-02 (34) — End-to-end review before the stress mocks: live-path defects fixed, stale context shed

Trigger: I forgot, mid-session, how a mock room is joined (the settled
method: `window.name = 'fandraft'` in the lobby tab, then `.click()` on the
row's Join anchor; a click from an unnamed tab opens a popup outside the
controlled tab group). The user's call: review end to end and shed stale
context so that class of mistake stops recurring. Six review angles ran in
parallel (stale prose, driver pick path, bridge-to-engine trace, dead code,
engine logic on the live path, logging); 80-odd findings; the ones below
are fixed, with a test each where a test could hold it.

Driver (scripts/draft_driver.js), the ones that lose picks:
- TE2 rule read `S.ctx`, set only by the local fallback ranker, so on the
  engine path every engine-recommended second TE was refused. Now
  `top6TeFell()` computes Python's rule from the board and the current pick.
- round / picksLeft / counts came from the roster-panel regex (cannot parse
  "A. St. Brown", IR-R tags), which drives K/DEF timing and must-fill.
  `rosterView()` prefers the store's roster and the header count.
- A store that cannot identify our team sent an empty roster (mock 11's
  failure reopened): the roster now falls back to the panel, the state is
  logged, and the gate refuses to click when neither source can say.
- Try budget: the action attempt was un-counted, so a timing-out makePick
  with no search box walked all 25 plan rows at 3 s each.
- Bridge down / plan stuck at the turn: three plan-only gate failures hand
  the turn to the labelled local ranker instead of the clock; the plan fetch
  has an 8-s abort; every failed refresh is logged.
- `run()` had a 3600-s default that expired mid-draft when injected early;
  now no deadline. The trail POST is automatic at draft end. Preflight
  reports the pick path (action vs click) and whether our team is known.
- Scrutiny: full ISO timestamps, plan call number, ranker source, plan age,
  skipped candidates and dropped plan rows on every pick record; the action
  log rides in the trail; the log ring holds 5000 lines; reset keeps it.

Bridge (scripts/yahoo_bridge.py, bridge_server.py):
- Pads only UP: a spurious entry left current_pick one ahead of the header
  for the rest of a room and the gate refused every click. Entries numbered
  at or past the header pick are dropped (ours never), over-count is a
  named warning.
- merge_feed was first-view-wins; the store's entry (carries team_id) now
  corrects a panel misread, mine flags survive.
- The URL seat is cross-checked against our own flagged picks; one
  consistent disagreeing snake slot wins (the reshuffle case).
- depth_tail ran only the position caps; now the full guardrail (must-fill,
  stash), so 2 picks left with K/DEF open offers K/DEF only.
- Unresolved drafted names and "past my first turn with no roster" are
  named warnings, returned to the page (logged as BRIDGE WARNING), printed
  with a timestamp and the call number, and written to the plans sidecar.
- log_plan's dedupe key was a tautology; it now names the state.

Engine (draftkit/tracker.py, urgency.py, draftlog.py):
- The rolling pool had a LOWER bound (cur - 20): a faller 20+ picks past
  ADP -- the bargain the engine exists for -- was outside the simulation,
  so his market's numbers ignored him and his survival clause vanished.
  No lower bound now; pool_lookback stays in the knob list, unused.
- upside_mult on a negative market value pushed the flagged player DOWN;
  now additive in |value|.
- `adp_delta or -999` read 0.0 as missing in the near-tie.
- intervening_slots() was empty exactly when I was on the clock.
- slot_markets=False now really is per-position urgency (the off arm used
  to build the FLEX row anyway). Bench rows are deduped after the merge.
- Autopick rivals: BN rode in needs so "starters full" never triggered;
  sigma floor against a zero scale; run-history seeded one pick late on the
  clock; simulate_survival's own run_ratio default matches the shipped 0.
- Yahoo pick rows in the room log now carry the name; fillers are skipped.

Shed: exportState and the poller-era set_picks, variance_pick, trend_adj +
two config keys, the disagreements worklist csv, stale runbook steps (run
budget, trail, preflight fields, away-clear, net_tap), the protocol doc's
checklist moved into the runbook, superseded banners on six historical
docs and the architecture report, the join method written into the
runbook and the rig memory.

Not changed, recorded: _fallback_points' S-th-pick deadline (heuristic,
pinned by test), the FLEX-market label on plan rows when an RB wins the
FLEX row, the laptop scheduled tasks (SEASON BRIEFS duplicates the Actions
manager; retirement owed to the user), the JS/Python guardrail asymmetry
(the driver's K/DEF reservation has no Python twin).

### Stress mocks 24 and 25 (same night): six injected faults, five defects found, all fixed

docs/draft-rig-mock-log.md carries the two entries; reports/mocks/
scrutiny_<room>.md (scripts/mock_scrutiny.py, new) joins the trail, the
plans sidecar, the room log and the bridge log per pick. Both rooms
finished 15 of 15 legal on the reviewed code. Latency via makePick:
median ~450 ms to store confirmation across 25 action picks.

Faults and what they proved: makePick no-op -> click fallback landed the
same candidate; forced away -> cleared in 2 s; bridge killed across a turn
(twice) -> refreshes logged, gate fell back to the local ranker after
three cycles as built; page reload mid-draft -> full state reconstruction
from the store and the bridge's memory, preflight clean; store identity
masked -> roster from the panel, plan kept coming, pick landed.

Defects the faults exposed (fixed the same hour, each with a test):
1. The local ranker never excluded store-drafted players (tried players
   drafted at picks 2 and 4). Now it does.
2. The reviewed depth_tail applied Python's one-stash rule and came back
   EMPTY late; the page's own gone set then filtered a two-row plan to
   nothing. Tail = position caps + must-fill; a store-backed plan row is
   "gone" only if the store says drafted.
3. The board exporter fused hyphenated surnames ("j smithnjigba") while
   the driver spaced them ("j njigba"): hyphenated players never matched
   between board and store. Normalisers made identical; parity test over
   eleven awkward names; board re-exported.
4. With the team id unknown the store could not verify a pick, the click
   path took a roster-count increase as proof and RECORDED THE WRONG
   PLAYER (Sutton for Tracy at 118) -- mock 13's error class on the one
   path that could not use the store. Verification now reads the store
   entry at OUR pick number, team id or not.
5. Auto-trail fired at our roster full (147 of 150 picks) and under the
   wrong file name; local-ranker records lacked a pick number and a
   reason. All filled.

Calibration, both rooms (scorecard in each scrutiny report): shown
survival 30-50% observed 0% (n 22) / 57% (n 7); 50-70% observed 32% (n 28)
and 32% (n 34); 70-90% 77% / 73%; 90-100% 93% / 94%. The low end is
overconfident in rooms with autopick seats (5 and 7 of 10 away at the
end). That is the input the autopick refit stage (#26, owed) was waiting
for; nothing is changed on that evidence tonight.

B5 gate closed: away_slots non-empty and moving through the whole room in
the live bridge log, both rooms.

Operational: the join is `window.name = 'fandraft'` then `.click()` on the
row's Join anchor; never reload the waiting room before the bell (ec=5
drops the seat); a devtools eval dies at 45 s. In the rig memory and the
runbook.

### Mock 26 (same night): the clean confirmation room

Room 10534350, seat 6, no faults: 15 of 15 via makePick, engine ranker on
every pick, zero gate / fallback / warning events, four heartbeats. The
mock-24 failure point (pick 126, empty tail) now shows a 25-row plan.
Count toward the three-clean-rooms rule: ONE. Mocks 24 and 25 do not count
(faults were injected). Two more clean rooms owed before the code is
called settled for 2026-09-05; if time runs out, Saturday runs on one
clean confirmation plus two fault-tested rooms, and the record says so.
Calibration in this room (three-plus autopick seats): 30-50% shown 46 /
observed 0 (n 11); 50-70% 63 / 22 (n 37); 70-90% 81 / 40 (n 43); 90-100%
96 / 81 (n 96). The overconfidence now reaches the top bucket. Three rooms
agree; the autopick refit stage moves to first in line after 2026-09-05.

## 2026-09-03 (35) — Autopick-seat refit as a measured study: pre-registration

Plan: docs/plans/2026-09-03-autopick-refit-plan.md (approved 2026-09-03).
Written BEFORE any fit runs. Evidence that prompted it: three sidecar
rooms (10531886, 10532940, 10534350) show survival overconfident with
autopick seats (30-50% shown -> 0-57% observed; 50-70% -> 22-32%; 70-90%
-> 40-77%; 90-100% -> 81-94%); away-at-pick seats take the top player by
board ADP only 5% of the time (median rank 9, n 108) against humans' 13%
(median 6, n 269); by Yahoo's own default rank (`o_rank`, read from the
draft-room store) away picks are top-1 32% -- a third walk Yahoo's list,
the rest look human. The `away` flag flickers (connection status), so it
is an impure label; Yahoo's pick records carry no auto flag.

Labels (fixed now): `instant` = first seen with clock_left >= 27 of 30 AND
poll gap <= 2000 ms (new rooms only); `human` = clock_left <= 20; `away` =
the seat's team id was in away_teams at the nearest preceding plan call
(built from team ids, never from the slot map, which is empty for a seat
until it has picked); `bot` = Sleeper mocks; `human` = the Omnibeta real
draft; `end_away` / `unknown` = the four older trails and the five email
rooms; `ours` = our own seat, excluded from every fit.

Forms compared per seat class, likelihood = multinomial over the pool
available at each pick: (i) Gaussian in ADP with sigma(round) as today;
(ii) Gaussian in o_rank; (iii) label-conditional mixture, P(list | label)
= pi_label, list component = one-hot on the lowest-o_rank alive player
that fits an open starter slot, human component = today's Gaussian with
today's need multipliers. Pre-declared branch: if the top-1-by-o_rank
share of instant/away picks does NOT rise under the starters-first
filter, the list being walked is not o_rank and the list component becomes
a tight Gaussian in o_rank (sigma 1-2) instead of a one-hot.

Grid (values reported at grid precision only): pi in 0.1 steps;
sigma_early {4,6,8,10}; sigma_late {15,21,27,35}; autopick_sigma_scale
{0.75,1.0,1.5,2.0}; autopick_need_damp {0.02,0.15,0.30}; need_damp
{.15,.30,.45}. 1-D Wilks 90% profiles for every pi and sigma. Selection by
leave-one-room-out pick-level log-likelihood per pick, not AIC.

Gates:
- G1 (primary): LORO pick-level log-lik per pick for the away/instant
  class improves over form (i) at today's knobs; the 90% CI of pi_away
  excludes 0.
- G2 (deployment): survival Bernoulli log-loss at the fitted point <=
  current, LORO, pooled AND autopick views; calibration: no bucket with
  effective n >= 30 whose cluster-bootstrap (room, window) 90% CI of
  (observed - predicted) excludes 0, pooled or autopick view. Human view
  reported; human knobs flip ONLY if the human view's log-loss improves
  and its buckets pass.
- G3 (no regression): slot_replay both Sleeper leagues, fitted vs current,
  mean lineup points not worse (autopick knobs inert there); the new
  yahoo_trail_replay on the sidecar rooms, all 10 slots, not worse.
- G4 (forward): after the freeze, TWO new mock rooms drafted live with the
  fitted knobs, fresh Yahoo ADP and o_rank captured that day; offline both
  knob sets scored on those rooms: fitted pooled survival log-loss lower,
  the 30-70% bucket miss smaller pooled, no single room worse by > 0.01.
- Decision: G1 and G2 and G3 and G4 -> autopick_list_prob,
  autopick_sigma_scale, autopick_need_damp flip in config.yaml and the
  Tracker defaults; the yahoo_rank board column ships. Any fail -> knobs
  stay; the study is recorded; yahoo_rank still ships (data, not a
  decision). If pi_away's CI from three rooms spans more than +-0.15, the
  user is asked whether to run two more fit rooms first; the mock count
  is never widened silently.

Honesty clauses: three rooms establish the SIGN of the miss, not its size;
a bucket of n 15 cannot fail an 8-point bar (binomial SE 7.7 at p 0.9),
hence the CI bar and effective n; survival rows are clustered by (room,
window) and are the deployment check, not the fitting objective; fit and
forward rooms share the board but not the ADP date -- drift measured per
room, players moving > 10 ADP picks between scrapes are unscoreable, not
misses; nothing is identified beyond its profile CI. Engine change ships
with autopick_list_prob = 0 (byte-identical) until the decision.

### #35 G1 result (2026-09-03, before any survival replay ran)

Dataset: scripts/pick_dataset.py -> 938 rival picks over 7 Yahoo rooms
(reports/rival_picks.md). Need-rule check: among away-labelled picks whose
taken player fits an open starter slot, 80% are EXACTLY the lowest Yahoo
rank that fits (vs 8% by board ADP); the pre-declared one-hot list
component stands. Only ~47% of away picks fit an open starter at all --
the other half behave like humans (the away flag is impure, as expected),
so over ALL away picks the exact-hit share is 38%.

Fit: scripts/rival_fit.py (reports/rival_fit.md), multinomial over the
pool at each pick, coarse grid, LORO by room.
- away (n 102, 3 rooms): mixture pi 0.3 [90% 0.3-0.4], sigma_early 4
  [4-6], sigma_late 27 [21-27], need_damp 0.45 [0.45], scale 0.75
  [0.75-1.0]. LORO log-lik per pick: mixture -3.005, gauss_adp -3.908,
  gauss_yrank -4.172, CURRENT -4.865. G1 PASS (better held-out, pi CI
  excludes 0).
- human (present-at-pick, n 300): mixture pi 0.2, need_damp 0.45, sigma 4
  -> 27; LORO -3.404 vs current -3.940. Humans also lean on Yahoo's
  default-sorted list. Recorded for the human sub-gate; no human knob
  moves on this alone.
- unknown (4 older trails, n 536): mixture pi 0.3; LORO -3.348 vs -4.024.

Deviation from the pre-registration, stated: the fit used ONE need_damp
grid {.15,.30,.45} for every class, so the away class's 0.45 lies outside
the pre-registered autopick_need_damp grid {0.02,0.15,0.30}. The survival
stage (G2) will evaluate autopick_need_damp over {0.15,0.30,0.45} and this
note is the record of the change. autopick_sigma_scale 0.75 is on the
pre-registered grid; autopick_list_prob 0.3 is on the pi grid.

What pi_away means: the deployable list-walk probability GIVEN the live
signal is Yahoo's away flag (impure). The timing label (new rooms) should
separate true autopicks (pi_instant expected >= 0.8) from flagged humans;
until it exists, 0.3 is the honest value for the flag we have.

### Draft-day data-shape risk (2026-09-03, user's question)

The league room has never been observed by the driver; every mock ran in
the mock client. Mitigation recorded in docs/draft-day-runbook.md: a store
structure fingerprint at preflight compared against the mock rooms'
(`data/draftrig/store_fingerprint.json`, to be captured from mock 27's
room), entry the minute the league room opens with a full idle preflight,
the four independent layers restated, keepers flagged as untested, and a
code freeze from Friday evening. The fingerprint code is a small addition
to preflight and ships with the trail panel.

### Queued (2026-09-03, user's call): multi-source board tried in mock rooms, exploratory

After the trail panel, the fingerprint check, the board rebuild and the
refit's forward rooms: build the multi-source board (projections.external
combine: mean, sources sleeper + espn, late_round_dispersion on) side by
side with the shipped board, publish the diff (movers by more than a
round; replay churn by tier on the archived drafts), then draft one or two
mock rooms on it with the same narration. Stated limits, so nobody reads
the result as evidence: a mock grades a board by its own projections and
its rivals score no real points, so these rooms can show pipeline
soundness, churn and eye-test sanity, never accuracy. The default stays on
#23's verdict; the January scoring of the frozen forward snapshot (#30)
decides 2027. Saturday drafts on the validated board regardless.

### #35 G2 result (2026-09-03 01:40 PT): log-loss half PASS, calibration half FAIL as written

scripts/fit_survival.py --fit --stage autopick --loro --sims 200 --every 2
(reports/survival_loro.md). Four sidecar rooms (24-27), leave-one-out,
coordinate fit from CURRENT on the other three.
- Every fold lands on the same point: autopick_list_prob 0.3 (one fold
  0.4), autopick_need_damp 0.45, autopick_sigma_scale 0.5 (the stage kept
  the current scale; the pick-level fit preferred 0.75 -- within its CI).
- Held-out Bernoulli log-loss, fitted vs current: 0.1520/0.1632,
  0.1688/0.1889, 0.1481/0.1585, 0.1641/0.1797; pooled 0.1582 vs 0.1726.
  Better in all four folds. The log-loss half of G2 PASSES.
- Calibration at the fitted point (cluster-bootstrap 90% CI of obs-pred,
  >= 30 clusters): 30-49% -8 [-14,-1], 50-69% -5 [-8,-2], 70-89% +2
  [0,+4] -- three buckets exclude 0. At CURRENT in the same harness the
  same buckets read 0 [-9,+9], +3 [-3,+8], +2 [0,+4]. The calibration half
  FAILS as pre-registered.
- Caveat that must ride with the result: this harness scores states
  rebuilt with the league config but 200 sims and the harness pool, and in
  it CURRENT looks calibrated -- while the four LIVE rooms (production
  knobs, 1000 sims) scored CURRENT at 90-100% shown -> 79-94% observed and
  70-90% -> 37-77%. The harness and the live scorecards disagree about the
  current model, so the harness is not a clean judge of either point. The
  live scorecards of the forward rooms (G4) are the production measurement.

Call, by the rule as written: G2 fails -> the default does NOT move on
this evidence. The forward rooms still run at the fitted point, as
pre-registered, and their live calibration (both knob sets scored offline
on the same realised states) is recorded for the decision after
2026-09-05. If the user wants the rule amended (calibration judged on the
live forward rooms rather than the harness), that is an explicit
amendment recorded here, not a reinterpretation.

### #35 G3 result (2026-09-03 01:47 PT, replays finished during mock 28)

Logs: data/processed/backtest/g3_slot_{keefamania,omnibeta}.log,
g3_trail_{10531886,10532940,10534350,10584427}.log.

- Sleeper slot_replay at the fitted point: keefamania by-slot vs by-position
  mean -1.3 (0 better / 1 worse / 9 tied), omnibeta mean -1.9 (3/4/5) --
  identical to the current-knob runs, as pre-registered: no away seats, the
  autopick branch is inert. No regression, trivially.
- Yahoo trail replay, all 10 slots, fitted minus current, mean lineup
  projected points: room 10531886 -7.4 (0 better / 2 worse / 8 tied, worst
  -45.1); 10532940 -1.9 (1/2/7, worst -31.6, best +25.2); 10534350 -1.6
  (0/1/9); 10584427 -0.5 (0/2/8). Every room slightly worse; 34 of 40 slots
  tied.
- G3 as written ("not worse"): FAIL, by 0.03% to 0.40% of lineup points.
  Reading: the fitted seat is more urgent (lower survival on list-walk
  targets), so it takes a few players a turn earlier than it needed to when
  the historical room did not actually take them; the replay holds rival
  picks fixed, so it can only ever charge urgency, never credit it. Six
  slots moved; the size is within one bench player's projection. Recorded
  as a fail; the rule is the rule.

Gate tally before G4: G1 PASS, G2 log-loss PASS / calibration FAIL, G3
FAIL. The default cannot move on this study. G4 (two forward rooms at the
fitted point, scored offline at both knob sets) still runs, because it is
the only out-of-sample live evidence and it decides whether a second study
is worth the user's mock time.

### #35 G4 interim, forward room 1 of 5 (mock 28, room 10586715, drafted at the fitted point)

Scored offline with `fit_survival.py --confirm-point ... --rooms 10586715
--confirm-sims 400 --every 1` at both knob sets (logs
data/processed/backtest/g4_10586715_{fitted,current}.log; JSON under
reports/g4/). Whole-pool survival vectors at every state, 15 windows.
- log-loss: fitted 0.1452, current 0.1601 -> fitted better by 0.015.
- 30-70% buckets (observed - predicted): fitted 30-49 -5 (n154), 50-69 -6
  (n421); current 30-49 +4 (n167), 50-69 +1 (n470). The fitted point
  over-promises survival in the middle buckets on this room; current is
  nearer zero. CI bar: both PASS (under 30 clusters, so the bar cannot flag).
- G4 per-room reading: log-loss criterion met, 30-70 miss criterion NOT met.
Extension (user, 02:15 PT): four more rooms, live knob set alternating
(room 2 = current), each scored at both points; the G4 verdict is taken on
all five together, criteria unchanged.

### #35 G4 interim, forward room 2 of 5 (mock 29, room 10588125, drafted at CURRENT)

Scored offline at both points (logs data/processed/backtest/g4_10588125_*.log),
7 windows (seat 1's pairs), whole-pool vectors.
- log-loss: fitted 0.2213, current 0.2366 -> fitted better by 0.015 (same
  size as room 1).
- 30-70% buckets (observed - predicted): fitted 30-49 -5 (n476), 50-69 -1
  (n546); current 30-49 +8 (n504), 50-69 -1 (n766). Fitted's middle-bucket
  miss is the smaller one on this room (6 vs 9 points summed).
- G4 per-room reading: both criteria met for fitted. Tally after two rooms:
  log-loss 2/2 fitted; 30-70 miss 1/2. Caveat: this room's driver lost two
  turns to a background-tab stall (Yahoo autopicked 80-81), which changes
  our roster history but not the survival rows, which are scored on rival
  behaviour between our turns.

### #35 G4 interim, forward room 3 of 5 (mock 30, room 10589182, drafted at the fitted point)

Logs data/processed/backtest/g4_10589182_*.log, 7 windows.
- log-loss: fitted 0.1973, current 0.2130 -> fitted better by 0.016.
- 30-70% buckets (observed - predicted): fitted 30-49 -1 (n392), 50-69 +1
  (n544); current 30-49 0 (n399), 50-69 +1 (n739). Tied within a point;
  current nominally smaller (1 vs 2 summed).
- Tally after three rooms: log-loss 3/3 fitted, by 0.015-0.016 each time;
  30-70 miss fitted 1, current 2 (one of them a one-point tie).
Room 4 (10590238) runs at CURRENT with the throttle-proof driver.

### #35 G4 interim, forward room 4 of 5 (mock 31, room 10590238, drafted at CURRENT; clean room)

Logs data/processed/backtest/g4_10590238_*.log, 15 windows (seat 7).
- log-loss: fitted 0.1311, current 0.1554 -> fitted better by 0.024, the
  largest margin of the four.
- 30-70% buckets (observed - predicted): fitted 30-49 -24 (n218, CI
  [-31,-15], 15 clusters), 50-69 -7 (n344); current 30-49 -4 (n262), 50-69
  +9 (n489). Fitted's middle miss is the larger (31 vs 13 summed) and its
  30-49 CI excludes zero, though under the 30-cluster bar.
- Tally after four rooms: log-loss 4/4 fitted (0.015, 0.015, 0.016,
  0.024); 30-70 miss fitted 1, current 3. The pattern from G2 holds out of
  sample: the fitted point is better at the overall score and over-promises
  survival in the 30-50 range. Room 5 (10590944, fitted) closes the set.

### #35 G4 result and the decision (2026-09-03 04:10 PT, five forward rooms)

Rooms 10586715 (fitted live), 10588125 (current), 10589182 (fitted),
10590238 (current), 10590944 (fitted); every room scored offline at BOTH
points, whole-pool survival vectors, 400 sims, every state
(data/processed/backtest/g4_<room>_{fitted,current}.log).

| room | fitted LL | current LL | delta | fitted 30-49 / 50-69 | current 30-49 / 50-69 |
|---|---|---|---|---|---|
| 10586715 | 0.1452 | 0.1601 | -0.0149 | -5 / -6 | +4 / +1 |
| 10588125 | 0.2213 | 0.2366 | -0.0153 | -5 / -1 | +8 / -1 |
| 10589182 | 0.1973 | 0.2130 | -0.0157 | -1 / +1 | +0 / +1 |
| 10590238 | 0.1311 | 0.1554 | -0.0243 | -24 / -7 | -4 / +9 |
| 10590944 | 0.1809 | 0.1977 | -0.0168 | -7 / -3 | +5 / +6 |

Pooled, n-weighted (observed - predicted): fitted 30-49 -7.1, 50-69 -2.7
(abs sum 9.8); current 30-49 +3.3, 50-69 +2.8 (abs sum 6.1).

Against the pre-registered G4 criteria:
- fitted pooled log-loss lower: PASS, and in every single room, by 0.015
  to 0.024. This is out-of-sample and unambiguous: the fitted rival model
  predicts what these rooms do better than the current one.
- 30-70% bucket miss smaller pooled: FAIL. Fitted over-promises survival
  in the 30-50 range by 7 points pooled (five of five rooms negative);
  current under-promises by 3.
- no single room worse by > 0.01: PASS (none worse at all).

G4: FAIL as written (two of three). Gate tally: G1 PASS, G2 log-loss PASS
/ calibration FAIL, G3 FAIL (small), G4 log-loss PASS / calibration FAIL.

DECISION: the default does NOT move. config.yaml and the Tracker keep
autopick_list_prob 0.0, autopick_need_damp 0.02, autopick_sigma_scale
0.5 for the 2026-09-05 draft. The yahoo_rank column stays on the board
(data). The engine change stays in the code behind its knob.

What the study established, for the record and for January: the
list-walk mixture is the better description of autopick seats (G1, G2,
G4 all say so on log-loss, in and out of sample), AND at the fitted point
it is over-confident in exactly the 30-50% range where the engine's
"wait or take" decisions live, while the current model is slightly
under-confident there. The two knob sets bracket the truth. A middle point
(autopick_list_prob 0.2, or the fitted point with a survival shrink on the
30-70 band) is the obvious next candidate, and it is a NEW pre-registered
study, not a tweak before Saturday. Reading of G3's small regression in
that light: a model that is over-confident about losing players takes
them a turn early; the fix belongs in calibration, not in abandoning the
list-walk.

Rig outcome of the same night: the last two rooms (mocks 31 and 32) were
clean, 15/15 engine picks each, on the final driver (worker sleep,
60 s heartbeat, fingerprint fix). The clean-room rule for Saturday is met.

## 2026-09-03 (36) — bench-insurance wire measured a ghost; minimal fix, measured

User question during mock review ("isn't Josh Jacobs injured?") exposed it:
waiver_ppw's fallback took the WORST REMAINING player as the wire floor
when no undrafted-by-ADP player existed at the position. On this board
that was always a player availability-zeroed to 0.0 points (Jacobs,
Commissioner Exempt; Charbonnet likewise flagged), so every RB insurance
edge in mocks 28-34 was measured against a ghost: Tracy's "+10.9/wk over
the wire" was his raw output, ~105 pts instead of an honest ~79.

Fix (draftkit/bench.py): the wire can never be a player who projects 0 or
is availability-'out'. Free list and fallback both filter to viable
players; nothing else changes. A replacement-level floor was considered
and REJECTED: measured on the night's 194 recorded bench decisions it
flipped 77 (replacement is a starter baseline, not a wire), while the
minimal fix flips 20 of 223 — all late coin-flips (RB depth vs a WR worth
±2 pts of insurance). The RB wire moves 0.0 -> 2.7/wk (Ollie Gordon II)
across all seven rooms; big calls unchanged. Test:
test_wire_never_names_a_zeroed_or_out_player. Full suite 478 green.

Also shipped, display-only: the pair stage records its arithmetic per
candidate (own-now, expected partner, pair total, pick_cost = best pair
minus this pair) through plan rows to the panel and reports, so "why not
the higher waiting-cost player" is answerable from the record (user
request after mock 32 pick 22). Panel plan lines are now one candidate
per line with BOTH costs: wait (position decay) and pick (pair regret).

## 2026-09-03 (37) — the bridge "restarts" silently failed; true arm history of the forward rooms

Mock 35's whys still named Josh Jacobs as the wire after #36 shipped,
which exposed an operations defect: the restart command filtered
Get-Process on .CommandLine, a property PowerShell 5.1 does not populate,
so the kill matched nothing; and the bridge's allow_reuse_address lets a
second Windows process bind 8443 without an error, so each new bridge
started, logged its banner, and served NOTHING (its .log shows zero plan
calls). Six zombie bridges were found and killed at 15:40 UTC.

True serving history (from plan-call counts per process log and the call
counter continuity in the room sidecars):
- forward1, FITTED knobs, pre-#36 code: served mocks 28, 29, 30, 31, 32.
- forward6, CURRENT knobs, pre-#36 code: served mocks 33, 34, 35.
All intermediate "restarts" (forward2-5, 7, 8) never served a request.

What this breaks and does not break:
- The #35 G4 verdict STANDS: its criteria are scored OFFLINE at both knob
  sets on each room's realised states, independent of the serving arm;
  and the original pre-registration wanted the forward rooms drafted live
  at the fitted point, which rooms 28-32 all were.
- Mock-log live-arm labels for 29, 31 (said current, were fitted) and 34
  (said fitted, was current) are corrected in this commit.
- Mocks 33 and 35 both ran CURRENT: the "pair" is not a model comparison
  but a same-seat same-model reproducibility check, and a strong one:
  13 of 15 picks identical across different rooms (the two differences
  were availability, RJ Harvey and Jakobi Meyers taken earlier in room
  35). Pair B (seat 5, fitted, clean) is still owed: mock 36.
- #36's wire fix and the pair-math plan fields were NOT live in any room
  yet; mock 36 is their first live room.

Restart procedure from now on (runbook + rig memory updated): kill via
CIM Win32_Process CommandLine match, confirm "listeners: 0", start with
-PassThru, and confirm the port's OwningProcess is a CHILD of the new
PID before trusting the room to it; the driver preflight call# must be
small and fresh.

## 2026-09-03 (38) — the wire is who goes undrafted, not the board's ADP tail (user find #2)

The #36 fix stopped ghosts from being the wire floor but kept the
selection: players with ADP beyond pick 150. On this board that set is
essentially empty at RB (the projected tail carries ADPs inside 150), so
the fallback landed on the worst healthy projection, Ollie Gordon II at
45 pts (2.7/wk), and every RB insurance edge from round 5 on was inflated
by ~4/wk. The user caught it from the mock reports ("Ollie Gordon at 2.8
a week is not the RB waiver wire in a 10-team league").

Fix (bench.predicted_undrafted + waiver_ppw wire_names): the market
spends its remaining (150 - current_pick) picks in ADP order on the
remaining players it ranks highest; everyone left after that IS the wire;
the baseline is the k-th best projection inside that set per position.
Test: test_wire_is_kth_best_projection_among_predicted_undrafted.

Measured re-read of mocks 37 and 38 (exact per-state wire): honest RB
wire ~118-123 pts (~7/wk), WR ~114, QB 248 (Brissett). Insurance values
compress hard (Tracy 80 -> 36; Metcalf 18 -> 7; round 11+ becomes 0-1 pt
coin flips, the true depth of a 10-team wire). Composition: Tracy still
wins his slot in both rooms; ONE real flip per room, pick 98, where
honest wires put Mahomes-as-QB2 (8) over RJ Harvey (6) — an order swap
with pick 103. Live from mock 39's bench rounds (bridge forward12,
verified port owner, restarted mid-room during round 3).

## 2026-09-03 (39) — two planner corrections from the user's read of the pair reports

1. NEAR-TIE RULE (planner.pair_rank, NEAR_TIE = 1.0). When two candidates'
   pair values are within a point, the pair is worth the same either way
   but only completes if the second player is there next turn, so the one
   LESS likely to survive goes first. Measured on the 163 recorded
   starter-phase plans of rooms 37-39: 7 flip their top pick (4%), among
   them the user's example verbatim (room 38 pick 38: Garrett Wilson 85% ->
   Cam Skattebo 75%, pairs 64.3 vs 63.5). The why gains "near tie (x pts):
   scarcer player first"; a runner-up's pick_cost is clamped at 0.
   Test: test_near_tie_goes_to_the_scarcer_player.

2. FALLBACK PRICED AT MIN(BLEND, MARKET) (tracker._fallback_points). The
   fallback ("the player you would end up with") was the MAX of our blend
   projection over the ADP survivors, which selects the model's largest tail
   over-projections by construction (winner's curse): RJ Harvey blend 155,
   market 136, consensus 118; Gainwell 154/135/121; Tracy 127/109/95. Across
   all ADP-90-150 RBs the model actually sits 18 pts UNDER the market on
   average, so this is selection, not a uniform floor bias. An inflated RB
   fallback shrank every RB candidate's own value and tilted the pair coin
   flips toward WR. The fallback now prices each survivor at the lower of
   blend and market-implied projection (proj_market_pts, newly carried into
   the engine pool by yahoo_bridge.load_players and engine_parity.load_board;
   it was never in the pool before). Test:
   test_fallback_is_floored_by_the_market_projection. Effect on recorded
   rooms not re-measured state-by-state (the fallback is not in the sidecar);
   the first live room will show it in the pair math.

Both ship with the driver update of the same commit: rival pick lines
carry the manager's name, the panel rests the client on the Board tab
between actions, and the panel is translucent with tagged, coloured lines.

## 2026-09-04 (40) — the market curve that never decayed: measured, and it does NOT ship

Pre-registered before the numbers existed; thresholds below were fixed in
advance and none moved after they were seen.

**The defect.** Pooled over both leagues and both backtest pairs, banded by
within-position ADP rank, the market term loses 60 points across RB ranks 1-13
and 7 points across ranks 37-60, while the actuals in those bands fall 118 -> 88
and are still falling. Two mechanisms compound: ln() flattens, and a
per-position curve fitted on OVERALL market rank inherits the published ADP
feed's own tail compression (RB ranks 49-72 all sit between overall ADP 148 and
174, so twelve players cost 0.12 in ln(adp) against 1.51 at the top). Third, the
fitted dependent variable is itself floored: usage at the RB tail is 127.6 and
pos_mean x 16 is 128. This was left open at #20: "a log-rank curve that never
decays is still the natural follow-up."

**Corrections recorded because they were tested and rejected before building.**
(1) Restricting the prediction to the fitted rank band moves 7 of 684 backtest
rows: the FFC feed stops near overall ADP 180 and `games >= 8` veterans reach the
end of the pool. It is kept as a production clause and labelled ungradeable here
rather than allowed to look like a pass. (2) Shrinking toward a replacement-level
anchor moves the tail UP: the mean over `games >= 4` spans 57-176 players
including every scrub and already sits below replacement level in all sixteen
cells (RB 7.20 vs 11.14 at rank 24). The anchor was left alone.

**Arms, separated on the user's instruction so a verdict names its cause.** In
`_market_curve` only, behind `projections.market_curve_tail.mode`, default off:
`blend_rank` = within-position ordinal rank as the regressor; `blend_rank_lin` =
+ `y ~ a + b*ln(r) + c*r` fitted by the same OLS on the same `games >= 8`
population; `blend_tail` = + tangent continuation past the fit, clamped at zero.
The linear term applies to RB and WR ONLY, fixed in advance on the evidence that
fitted c is stable and negative there in all four league-pairs and swings sign at
QB and TE. Choosing the list up front avoids selecting the shape on the same data
that grades the arm.

**Results.**

Deep bands (RB rank 37+, WR rank 49+), reports/tail_curve_bands.md:

| arm | keefamania deep ratio | omnibeta deep ratio | head MAE ratio | max top-12 move | deep rows moved |
|---|---|---|---|---|---|
| blend_rank | 1.017 | 0.997 | 0.998 / 0.997 | 10.8 / 15.5 | 64% / 72% |
| blend_rank_lin | 0.934 | 0.942 | 1.012 / 1.011 | 26.9 / 31.4 | 98% / 87% |
| blend_tail | 0.933 | 0.942 | 1.011 / 1.010 | 26.9 / 31.4 | 98% / 87% |

All four (league, pair) cells improve for blend_rank_lin: 0.944, 0.924, 0.954,
0.933.

Pooled accuracy, reports/tail_curve_gate.md: keefamania MAE ratio 0.996 with
Spearman -0.002, omnibeta 0.998 with +0.003. Both inside the #23 tolerances.

Outcome, the same 44 slot-drafts graded on actual lineup points: blend 1554.5,
blend_rank_lin 1530.8, delta -23.7 or **-1.53%**. Better in 25 slots, worse in
18, tied 1.

**Verdict against the pre-registered bars.**
- deep-band MAE at most 0.97 in both leagues: PASS (0.934, 0.942)
- deep-band at most 1.00 in 3 of 4 cells: PASS (4 of 4)
- anti-inertness, at least 25% of deep rows moving more than 1 pt: PASS
- head unchanged, MAE ratio at most 1.01 and no top-12 projection moving more
  than 2.0 points: **FAIL** (1.012 / 1.011, and moves of 26.9 / 31.4)
- outcome, mean lineup points at least 0.99x blend: **FAIL** (-1.53%)

**DECISION: the knob stays `mode: "off"`. Nothing ships.** config.yaml and the
Tracker are unchanged; both reference boards come back IDENTICAL under
`board_identity.py --check`.

**What was learned, which is the point of running it.**

1. The correction works on the band it targets and still drafts worse. Deep-band
   accuracy improved 6-7% and the drafted teams lost 1.53% of actual points. The
   arm wins more slots than it loses (25 to 18) and loses bigger, so it is a
   higher-variance board, not a better one.
2. This is the SECOND attempt to fix the tail by moving the projection level, and
   both failed the same half by a similar margin: the external source at -1.20%
   (#23) and this at -1.53%. Two independent routes to "lower the tail" both cost
   actual points. That is now a pattern and the next attempt should explain it
   before spending on a third.
3. The regressor swap alone is worthless: 1.017 and 0.997 deep, no material
   improvement. Had the three edits been graded as one unit, a pass would have
   been credited to it. Splitting them was the user's call and it is the only
   reason this is known.
4. **The head criterion was mis-specified and that is my error, not the arm's.**
   Any change to the regressor refits the whole curve, so "no top-12 projection
   moves more than 2.0 points" was unreachable by construction for every arm
   here, including the one that does nothing useful. It should have been stated
   as a bound on the head's ACCURACY (which passed at 1.012 against a 1.01 bar,
   a near miss) and not on projection movement. The bar is not moved
   retroactively; the outcome half fails independently and decides on its own.

**Still open, unchanged by this.** The usage-side floor (`pos_mean x 16`) is
untouched and remains the deeper cause. Any future attempt is a new
pre-registration and must first answer point 2: why lowering the tail keeps
costing lineup points even when it improves tail accuracy.


---

## #41 â€” 2026-09-03 â€” The outcome half cannot resolve the threshold it judges

**Answering point 2 of #40, and it is not the answer that was expected.**

#40 asked why two independent routes to a lower tail both lost the outcome half
by a similar margin (external source -1.20%, tail arm -1.53%) and said the next
attempt must explain it before spending on a third. The explanation is that
neither number was ever a measurement.

**What was wrong with the harness.** Rivals were pinned to exact consensus ADP,
so every replay of a pair made identical rival picks. The 44 slot-drafts behind
a verdict were therefore TWO draft universes sampled at 22 seats each, and
neighbouring seats see nearly the same board. Only our own seat varied. Reported
as "44 slot-drafts", a 1% delta claimed far more evidence than it had. Found in
a review of the harness, not of a result.

**The measurement.** `scripts/source_gate.py --seeds 5` redraws the rival room
with Gaussian ADP noise of 6 picks, the same draw handed to every arm so a
per-slot delta stays paired. The tail arm (`blend_rank_lin` vs `blend`), same
rows CSVs as #40, both leagues, both pairs:

| seed | Î” lineup points | Î” % |
|---|---|---|
| exact ADP (the #40 run) | -23.7 | **-1.53%** |
| 1 | -35.2 | -2.14% |
| 2 | -72.2 | -4.43% |
| 3 | +16.1 | **+1.09%** |
| 4 | +26.2 | **+1.69%** |

Pooled over 220 slot-drafts: blend 1572.0, blend_rank_lin 1554.2, Î” -1.13%.
Errors 0/0. Picks changed 1317 of 2860, so the arm is not inert. Better in 121
seats, worse in 94: it wins MORE often and loses bigger, consistent with #40's
higher-variance reading.

**Spread across seeds: 6.12 percentage points, against a 1% threshold.** Two of
five seeds say the tail arm is better. The per-seed standard deviation is 2.50
points of percentage, so the standard error of the mean at five seeds is 1.12% â€”
larger than the effect being judged.

**What this does and does not change.**

- It does NOT flip #40 or #23. Both applied their pre-registered rule correctly
  to the number in front of them, and the rule is not rewritten after the fact.
  Nothing ships on this entry. `market_curve_tail.mode` stays `off` and
  `projections.source` stays `model`.
- It DOES retire the "two independent routes both cost points, that is a
  pattern" reading in #40 point 2. There is no pattern. There are two draws from
  a distribution whose spread is six times the threshold, and both happened to
  land on the same side of zero. Chance does that about a quarter of the time.
- Any future entry citing the outcome half at the 1-2% scale is citing noise
  unless it reports a seed spread.

**What the outcome half is actually good for.** With five seeds it resolves
effects above roughly 3%. Below that it is a screen for gross regressions, not
an instrument. Getting the standard error to 0.25%, which would make a 1% effect
a four-sigma result, needs about 100 seeds â€” roughly eight hours at the current
cost. That is affordable overnight and is the price of any future 1% claim; it
is not worth paying for a screening run.

**Harness changes shipped with this entry** (commit `c3ce493`), each of which
would have caught something:

1. `--seeds N` and the per-seed spread table, with the report stating outright
   when the observed delta is inside the spread. It never moves the threshold.
2. Engine exceptions and an inert candidate now set `decision = invalid` and
   exit nonzero. An exception falls back to the best available player, a
   different and dumber drafting policy, so an arm that throws more often than
   another was not graded on the same engine. All four recorded runs were in
   fact 0/0 â€” luck, not a guarantee.
3. `slot_replay.py` no longer installs the league shape by mutating
   `engine_bakeoff.SLOTS` for every importer in the process.
4. `LINE_GAMES` is imported from `projection_backtest.SEASON_GAMES` instead of
   retyped, so the two cannot drift and rescale one arm against another.
5. Pool-capped replay depth is named in the report, and the limitations section
   states that `ecr` is null on the history boards, so an arm differing only
   through ECR would surface as inert rather than as a pass.


## 2026-09-04 (42) — six defects around "the alternative"; five ship as no-ops, one is deliberately unshipped

A user-supplied critique named three flaws in how the engine prices the
alternative to taking a player now. All three point at real areas. All three
get the mechanism wrong, and underneath two of them sit worse defects than the
ones alleged. Six items in total, every one behind a knob whose default is
today's behaviour, verified byte-identical on both league boards.

### The critique, corrected

**1. "The shared deadline undervalues taking a RB now." The direction is
backwards.** `fallback[pos]` enters `own_value` with a MINUS sign
(`planner.py:79`, `proj_pts - fallback[pos]`), so a LOWER fallback makes a
position look MORE valuable, not less. A later shared deadline leaves a scarce
position FEWER survivors, `max()` over that small bad set is LOW, and RB-now is
therefore PROMOTED. The code history agrees: the `min(blend, market)` floor was
added on 2026-09-03 precisely because the RB fallback ran too HIGH and tilted
pair coin-flips to WR.

Anyone reasoning about this function must carry the sign. It is the single
easiest thing to get backwards here, and getting it backwards inverts the
recommendation.

**2. "`vorp_flex` goes stale." True, and nearly harmless — but the cancellation
is MARKET-LOCAL, not global.** `flex_repl` is one constant applied to every
member of a market whose membership is exactly the flex-eligible set, so it
cancels in shortlist ordering, in the 2-point near-tie window, in urgency, and
in the `_replacement_points` round-trip (identity by construction — a "fresher"
value would BREAK the conversion at `planner.py:135`).

It does NOT cancel in two places, and both are fixed below: the `abs()` upside
boost (E) and the market/bench seam (B). **Do not cite "it cancels" as a general
property.** It cancels within one market's ordering and nowhere else.

**3. "The market -> bench handoff is where the QB2 bug lived." That case works.**
QB filled, FLEX filled, K/DEF open, round 11: `_open_markets` emits no QB row,
`_bench_candidates` fires, the backup QB is priced against the wire. Correct.
The structural instinct was right and the real seam is next door — when K and
DEF are ALSO filled, which is when `_open_markets` revives all six positional
markets while bench mode is running.

### What ships

| | defect | knob | default |
|---|---|---|---|
| A | max/min cliff in `_fallback_points` | `fallback_floor` | `board_min` |
| B | market/bench currency mixing | `bench_row_wins_dedupe` | `false` |
| C | `own_value` reverts to `slot_vorp` on an empty pool | (with A) | — |
| D | one deadline shared across positions | `per_position_deadline` | `false`, **stays off** |
| E | `abs()` upside boost is not baseline-invariant | `upside_boost_relative` | `false` |
| F | `k` keyed on waiver format at draft time | `draft_k` | `3` |

All five knobs live in `config.yaml`'s `engine:` block, not in a league file.
None of them is a fact about a league; they are engine behaviour, and the repo
rule puts behaviour in globals. A league can still override any of them through
the normal deep-merge.

**A — the cliff.** While ADP survivors exist the fallback steps DOWN as the
deadline passes each one. The instant the last survivor is crossed the operator
flips from `max` to `min` over the whole pool, ADP-None players included. ADP
order and projection order differ, so the pool minimum sits far below the last
survivor, and with the minus sign that is an instant board-wide UPWARD spike in
apparent value — firing at the scarce position, sized by whichever junk player
happens to be lowest-projected.

`replacement` treats streaming as a FLOOR UNDER EVERY ANSWER, not as the answer
when the position empties. **The first cut substituted it only in the empty
case, and the property test caught an 80-point step** — that variant merely
moved the cliff. The floor is also the truer statement: you can always stream,
so what you end up with is never worse than replacement whether or not a
draftable survivor exists.

Rejected: `bench.waiver_ppw`, which is the same idea but speaks per-week over
`FANTASY_WEEKS = 17` while `projections.games` is 16. A units assertion and a
test now pin both branches of `_fallback_points` to the season-total
convention, because that seam would otherwise break silently.

**C.** An empty pool used to `continue`, dropping the position from the dict;
`planner.own_value` then returned `slot_vorp` — a VORP LEVEL sorted against
points-above-fallback numbers in the same list. In `replacement` mode the key
always exists, so the currency cannot switch mid-sort.

**B — the seam.** Prefer the bench row, EXCEPT for an upgrade whose own
projection beats the starter he would displace: insurance prices a man who plays
only when someone is out, and pricing a genuine upgrade that way would trade an
incommensurable-currency bug for a systematic undervaluation of late upgrades.

**The preference has to be symmetric, and the first cut was not.** It blocked
market -> bench for an upgrade but never swapped an upgrade's bench row back to
his market row, so an upgrade whose bench row happened to sort first kept it.
That is the same coin flip with an exception bolted on. The regression test
that catches it exists because the first fixture did not: the seam needs K and
DEF filled too, and a collision needs one player to be both his market's best by
VORP and his position's best by insurance. In the original board the only such
player is the upgrade, so the knob changed nothing and the tests passed
vacuously.

**E.** `boost = (upside_mult - 1) * abs(mv(q))`. The `abs()` fixed a real sign
bug (a multiplier on a negative market value pushed the flagged player DOWN) but
it is non-linear, so a baseline shift reorders the shortlist — and `vorp` and
`vorp_flex` differ by a constant 30.3 points here. Measuring the span from the
market floor makes the boost a DIFFERENCE, which cancels the baseline the same
way urgency already does. Ordered first, before A, so the first board rebuild
did not run through the reordering hazard E removes.

**F — the k split, a true no-op.** `waiver_k` returned 2 for FAAB and 3 for
rolling, justified as "streaming friction as an order statistic". Both
production consumers were DRAFT-TIME. Two different quantities were sharing one
function because they share an operator:

| | what k hedges | justified by | waiver-typed? |
|---|---|---|---|
| draft-time | which undrafted player is really best | prediction error | **no** |
| in-season | someone else may win the claim | claim friction | **yes** |

`draft_k` ships at **3, today's value**. An earlier draft of this plan set 2 and
recorded in the same paragraph that it contradicted its own justification.
Shipping a number the plan argues is backwards is worse than shipping the status
quo. Deep-band MAE is 65-70 points (#40); at that error the best undrafted RB is
a coin flip among several, which argues for hedging HARDER than 3, not softer.
A derivation from that error is the thing that should move this number.
`waiver_k` keeps the format table and stays on the in-season path, where
`scripts/derive_baselines.py` replays weekly claims and claim friction is
exactly what it models. A grep test now fails if the draft path reaches
`waiver_k` again — a value test would not have, because both answered 3.

### D is implemented, measured, and deliberately NOT shipped

One deadline is summed over every open starter slot including FLEX, so a
held-open flex pushes the horizon later for QB too. With A fixed this is no
longer a correctness issue; it is a modelling disagreement, and the code comment
says so instead of picking a winner:

- **Shared is right if picks are a shared budget.** Spending one on a flex
  really does push the quarterback later, whether or not a quarterback could
  have filled that slot.
- **Per-position is right if each position has its own queue.** Positions empty
  at very different rates, and "who survives to my pick 90" is a fair question
  for TE and a meaningless one for RB.

**Nothing available can settle it.** Churn is not a verdict ("gates measure
quality, not churn"). Lineup points cannot resolve below ~3% (#41: 6.12pp
between-room spread against a 1% threshold, and with only 2 seasons x 2 leagues
more seeds do not shrink it). So this is not a knob awaiting a coin flip; it is
a documented, measured, unshipped option.

**What would unblock it:** more season pairs in the backtest (2022->2023,
2021->2022), which is its own piece of work.

### Churn, reported as a diagnostic and nothing more

`scripts/knob_churn.py`, 10-seat and 12-seat offline replays, rivals held fixed.

| arm | keefamania | omnibeta |
|---|---|---|
| A+B+E on (the shipped set, D off) | 50 / 150 (33.3%) | 20 / 180 (11.1%) |
| D alone | 49 / 150 (32.7%) | **107 / 180 (59.4%)** |

The shipped set reorders within positions rather than changing roster shape:
keefamania's churn is concentrated in rounds 2-7 and the last two rounds, and
the position mix barely moves (RB 14 out and 14 in, K and DEF 6 and 6).
Omnibeta is a third of that.

**D is a different animal, and this is the strongest argument for leaving it
off.** On omnibeta it changes 59.4% of picks and it moves ROSTER SHAPE, not just
ordering: 39 RB picks leave and 29 arrive, while 22 WR picks leave and 32
arrive — a net ten-pick swing from running back to receiver, spread across every
round. A change that large in the direction the whole engine exists to get right
is exactly the change you must not ship on a scoreboard that cannot resolve it.

**None of this is evidence either way.** It is here so a later reviewer can tell
"inert" from "reaches the early rounds" and "reorders" from "restructures the
roster" without re-deriving any of it.

### Verification

- 663 tests pass.
- `scripts/board_identity.py` IDENTICAL on both leagues with every knob at its
  default, F included.
- The A continuity property test sweeps the whole deadline range against the
  real decision function and asserts the curve never rises and never steps
  further than the gap between two adjacent players. Today's `board_min` fails
  it, which is the point: without that first test the second proves nothing.
- The stale `data/draftrig/ref_model.*.csv` references were re-cut. They
  predated the sheet-source rebuild and the `proj_band` column, so the
  documented check had been reporting drift that no uncommitted change caused.

## 2026-09-04 (43) — RB-only games table: accuracy passes, outcome unresolvable, NOT shipped

**Pre-registered before running.** DECISIONS #31 failed the games-table gate
pooled across positions, while its own per-cell table showed RB MAE improving
in all four (league, pair) cells and QB/WR/TE mostly worsening. The obvious
sub-experiment: apply the absence table to running backs alone and leave every
other position on the base arm. Arm `blend_gt_rb`, written by
`scripts/games_table_gate.py` as a sibling of `blend_gt`, judged by
`scripts/source_gate.py` unchanged with `--candidate blend_gt_rb --rivals blend`.
Same two halves, same thresholds, no gate code touched.

**Accuracy half: PASS in both leagues.** Keefamania MAE 57.8 → 57.1
(ratio 0.988), Spearman 0.476 → 0.481. Omnibeta 63.0 → 62.5 (0.992),
0.467 → 0.465. Every non-RB cell is byte-identical by construction, so the
entire pooled gain is the four RB cells: 56.0 → 54.7, 68.2 → 65.2,
59.3 → 57.8, 70.6 → 68.7.

**Outcome half: unresolvable, exactly as #41 predicts.** One seed said
+0.44% (24 better, 20 worse). Five seeds said **−0.48%**, 99 better, 110
worse, 11 tied, with a **spread across seeds of 6.87 points of percentage**.
The sign flipped between one seed and five. `resolvable: False`. The
mechanical decision string reads "flip" because both halves pass their
pre-registered thresholds; the outcome pass is a pass of a test that cannot
see a half-percent effect, and this entry does not cite it as evidence.

**What the evidence supports.** The accuracy half alone: the games table
improves RB projections and does nothing to any other position. That is a
clean, isolated, out-of-sample result on two season pairs and two leagues.

**Not shipped, and why.** The same day this ran, the user moved Keefamania to
the FantasyPros sheet alone (#44). The games table applies on the external
path too (`external_projection` scales by `games_table.games_expr`), so
turning it on for RB would rescale the sheet's running-back lines by the
absence bands. That is a defensible projection improvement and it is not
"solely the sheet". The decision belongs to the user, with this entry as the
evidence. Config knob unchanged: `projections.games_table.enabled: false`.

Artifacts: `reports/games_table_gate_rb.md` and `.json` (five-seed run),
`reports/projection_backtest.*.gt.rows.csv` with the `blend_gt_rb` column.

## 2026-09-04 (44) — Keefamania drafts on the FantasyPros sheet alone; Yahoo ADP refreshed; what the replays can and cannot say

**Decision (user).** For the real draft, Keefamania's projections come solely
from the FantasyPros consensus sheet (as of 2026-09-01). `projections.source:
external`, `sources: [sheet]`, `combine: first`, set in
`leagues/keefamania.yaml` and deliberately NOT in `config.yaml`: config is
global and Omnibeta is mid-season on the model path, so a global switch would
have silently re-priced the in-season manager. Omnibeta's board is
byte-identical to its reference after the change.

**This is a philosophy decision, recorded as one.** The external path is
built and verified end to end (2026-09-02). It has not been gated on history:
the sheet has none in the repo, and the only outside source that does
(Sleeper week-1 lines) lost to the model by 5% MAE and 1.2% lineup points
(#23). That stand-in is weak evidence about an expert panel and was never
claimed to be strong. The basis is the repo's own stated position: projections
are an input, the edge is roster-aware timing. Judged when 2026 is played.
The first follow-up is to find FantasyPros preseason projection history for
2023 and 2024, which would turn this into a measurement.

**`non_starters_zero` is off for this league.** On the first sheet build the
rule erased seven real sheet lines on drafted players and set them to zero
(Mendoza 191.6, Pacheco 103.6, Ferguson 103.0, Kamara 101.1, Sadiq 100.5,
Coleman 98.4, Njoku 86.4), declaring the panel wrong by 100% on a depth-chart
order. It was a crutch for a per-game usage rate that cannot say "he will not
start"; a consensus sheet already prices role. The separate availability rule
still zeroes `out` players (Jacobs, Charbonnet).

**The board.** 227 players against the model's 238 (191 sheet, 36 K/DEF
synthetic). The sheet omits Tyreek Hill (ADP 129), the one drafted player now
invisible to the engine; Jaydon Blue, Chubb and Pearsall are omitted but sit
outside the draft. Hollywood Brown fails the Sleeper name match and was absent
from the model board too. Shared skill players re-price at a median 1.07x
(WR 1.11x, RB 1.07x, QB 1.02x, TE 1.02x). McCaffrey #1 → #3, Allen #18 → #12,
Henry #17 → #9, Love and Jeanty enter the top 20; 108 of 224 shared players
move ten or more value ranks.

**Yahoo ADP refreshed from today's room snapshot.** The live file was the
08-31 hand scrape. Promoted the 12:07 room snapshot (players_10705481.json):
208 shared players, median move 0.3 picks, top 30 unchanged, Lloyd 120.8 →
96.9 and Jacobs 37.2 → 49.5 the only moves of ten or more, plus 19 K/DEF rows
the old file lacked. Of 221 players on both the pre- and post-refresh sheet
boards, proj_pts changed for 8, all K/DEF (their synthetic line keys on
market rank), and for zero skill positions.

**What the replays say, and what they cannot.** All three 2026-09-04 mock
rooms replayed on both boards, each roster then graded on BOTH sets of
projections:

| room | sheet-drafted minus model-drafted, on the MODEL ruler | on the SHEET ruler |
|---|---|---|
| 10703362 | −49.0 | +10.4 |
| 10704422 | −36.7 | +32.1 |
| 10705481 | −34.5 | +25.3 |

Each arm wins on its own projections and loses on the other's. This is the
"grading a change of belief against that same belief" trap already recorded
for tilts, and it means these replays are a behavioural smoke test, not
evidence for or against the switch. Only actual points can adjudicate it.

What the replays DO establish: the engine drafts a coherent roster on the
sheet board, and the shape changes. Sheet board, 30 of 30 seats across three
rooms: `QB2 RB6 WR4 TE1 K1 DEF1`. The model drafted a second TE in 10 of 30.
QB2 is 30 of 30 on both, so the source does not touch that pattern.

**First live picks on the sheet board** (room 10712781, seat 9, driver
injected with the room already at pick 9): pick 9 Derrick Henry, four seconds
after the driver started, RANKED ON 181.2 = 93.2 + 88.0; pick 12 Josh Allen,
whom the model board had passed for four rounds in room 10703362.

Commits: 9be946d (switch), afeb60d (page board), 2a2eb53 (ADP refresh).

## 2026-09-04 (45) — "the sheet" means the DraftSheet headline, not the position tab

User, reviewing room 10714820 pick 49 (Davante Adams): the page shows Adams
at 140, the board said 176.7. The board was reproducing the position tab's
AVG cell (x 16/17), which #44 recorded as "the sheet". The sheet carries
three numbers per player, from its own formulas:

* position tab AVG: the stat line scored in the Scoring tab plus the rookie
  bump, a 17-game total (Adams 187.8);
* Aggregate AVG = tab AVG / 17 x (16 - Missed Games), Missed Games from the
  RISK tab keyed by the player's ECR rank slot (QB1 2.12, WR23 3.16), a
  durability curve by rank and not player knowledge (Adams 141.9);
* DraftSheet PTS = AVERAGE(Aggregate LOW, AVG, HIGH, ECR!Pts), the sheet's
  "Zscore Projection" and the number the reader sees (Adams 140.3). ECR!Pts
  is a second line; for Allen and JSN it equals the Aggregate AVG, for Adams,
  Rice and Love it is lower.

Measured (scratch, 190 board players): headline / tab-basis median 0.82,
range 0.68-1.23; rank correlation within position 0.994 QB, 0.996 RB, 0.995
WR, 0.975 TE; five players move 5+ places. The order is the same. The gaps
are not, and the engine runs on gaps.

DECISION (user: "b"): `projections.external.sheet_line: headline` in
leagues/keefamania.yaml. Under "solely the sheet", the number the user
checks the engine against is the page's number, and matching it removes a
permanent source of confusion at no cost in order. It is NOT a measurement
of the rank-based durability haircut the headline carries: the games-table
analogue was a wash at QB/WR/TE and an improvement at RB (#31), and the
ECR!Pts term is ungated. Recorded as a definition of the input, not a
projection claim.

Implementation. `external.from_sheet(line=...)`: `tab` (unchanged default)
or `headline`, which reads `parse_draftsheet` (NAME/PTS blocks) and emits
source `fantasypros_sheet_headline`. `SOURCE_GAMES_CONVENTION` gains
`basis_games: 16.0` for it, `already_discounted: True`, and
`external_projection` divides by `source_basis_expr()` per row instead of
the 17 constant, so proj_pts equals the page and no games scale touches it
twice. A tab player the DraftSheet does not list (it VLOOKUPs the ECR tab)
is brought onto the basis at his position's median headline/tab ratio: left
on the 17-game tab line, Ja'Kobi Lane rose 64 value ranks on the first
rebuild for no reason but the basis. The band is carried at the same
relative spread. Tests: loader fixture with a DraftSheet tab, the basis
expression, and a parity test that every page player's proj_pts equals the
DraftSheet PTS on the real workbook (188 of 188; the two "misses" are
Jacobs and Charbonnet, zeroed by the `out` rule as intended). Omnibeta
byte-identical (board_identity). Suite 711 passed.

Board consequences: 225 players (189 headline incl. Lane estimated, 36 K/DEF
synthetic). Value-rank movers 10+: 34 of 225. QB compresses (Herbert up 13,
Jones down 41, Darnold down 21), TE up (Kraft, Okonkwo, Johnson), McCaffrey
falls behind Nacua/JSN/Brown at picks 3-7. The K/DEF synthetic lines
(150/135, 1.5/2.0 per rank) did NOT shrink, so K and DEF climb the value
ranks (Folk 129 -> 118); their DRAFT timing did not move (below).

Churn, tab board vs headline board, same engine, ten seats of the Omnibeta
log (scratch board_churn.py): 66 of 150 picks (44%), R1:4 R3:7 R4:7 R5:6
R6:8 R7:4 R8:7 R9:3 R10:5 R11:4 R12:6 R13:5; positions left QB10 RB33 TE3
WR20, taken QB10 RB30 TE5 WR21. K taken round 14.2 on both, DEF 14.8 on both.
Shapes: QB2 RB6 WR4 TE1 in 9 of 10 seats before, 7 of 10 after (two TE2
rosters appear). Churn is a diagnostic (gates measure quality, not churn);
the replays cannot adjudicate a projection source (#44), so no outcome
claim is made.

Point-denominated thresholds left as they were and noted: planner NEAR_TIE
1.0, the 2.0-point near-tie window and the "waiting costs" 1.0 floor in
tracker, bench insurance edges. On a scale 18% smaller they bind slightly
more often. Not retuned.

Same session, same league file: `engine.late_round_dispersion: true`
(league-scoped; Omnibeta stays false). Offline churn 0 of 150 picks vs off,
and room 10714820 (seat 9, dispersion on) showed no visible effect: the knob
picks the representative inside a market from round 8, and by then the open
markets are K and DEF. The bench path never reads the band. Recorded so
nobody credits or blames it for a pick.

Also this session (reports/survival_shown_diagnostic.md, commit 31994c7):
on the players the engine actually shows, survival is over-promised in
every bucket (81% shown / 49% survived, n=1474), and the split is distance
past ADP, not the Yahoo ranking source. Players still ahead of their ADP
are calibrated (98/97); players 5+ picks past it survive 41-46% against
93-96% shown; windows of 5+ rivals 75/22. Mechanism: the per-rival draw is a
Gaussian lottery in (pick - ADP) over the whole pool, so a faller loses
weight as he falls and every player is diluted by pool size. A `rival_draw`
study (Gaussian lottery | floored | noisy order), fitted through
survival_refit leave-one-room-out, is the next pre-registration; a display
calibration map would not reach the decision (e_best_next is the raw
simulation's joint expectation). Not run yet.

## 2026-09-04 (46) — survival: the rival draw form, pre-registered before the fit runs

Finding (reports/survival_shown_diagnostic.md, #45 tail): on the rows the
engine SHOWS, survival is over-promised in every bucket, and the split is
distance past ADP (players still ahead of their ADP calibrated 98/97;
players 5+ picks past it 93-96 shown, 41-46 survived). The whole-pool
vector #35 scored is mostly deep players who trivially survive, which is
why #35 read the current model as slightly under-confident: two
populations, and the decision rides on the shown one.

Mechanism (draftkit/urgency.py): the per-rival draw is a lottery over the
whole pool with weight = Gaussian in (pick - ADP). A faller LOSES weight
as he falls; every player is diluted by pool size.

Built, all behind `engine.rival_draw` (default `lottery` = today, byte for
byte): `floored` (distance floored at zero for players past ADP) and
`order` (lowest ADP + N(0, sigma) wins, multipliers as additive pick
penalties -sigma ln m). Harness: survival_refit gains a `shown` flag on
every row (the engine's top-8 recommendations at the state), a `--objective
shown|pool` switch, and a `rival_study` stage.

Pilot, four recent rooms, 200 sims, every third state (scratch
arm_tables.py, 449 shown rows): lottery shown log loss 0.696, floored
0.635, order 0.778; pool 0.180 / 0.175 / 0.242. Floored repairs the middle
(shown 60 -> survived 53 against 41) and leaves the top bucket where it
was (97 -> 82 under all three arms); order at sigma 6 overshoots (shown 9
-> survived 26). Read: the draw form and the noise must be fitted
JOINTLY, and the top-bucket miss is not a draw-form miss (list-walk
autopick seats, kickers especially).

PRE-REGISTRATION (before the run):

* Grid: rival_x_sigma = {lottery, floored, order} x sigma_early {6, 10,
  15, 20} (sigma_late scaled 27/6), then autopick_list_prob {0, 0.2, 0.4}
  on sidecar rooms. Coordinate search, best point on the grid.
* Objective: SHOWN log loss, mean over room types (equal weight; the one
  human room cannot be outvoted). Pool log loss reported alongside as a
  guard: a winner whose pool log loss is worse than current by more than
  0.010 does not ship.
* Confirmation at higher sims on current vs fitted, three views, shown
  and pool tables, cluster-bootstrap CI bars on the shown rows.
* Human room (sleeper_human, n small) reported separately; a point that
  wins pooled and is worse on the human room's shown log loss does not
  flip the live knob. Keefamania is a human league.
* Ship rule: LORO on the fitted point vs current, shown log loss, must win
  in a majority of held-out rooms and pooled. Then the knob moves in
  config.yaml (global: the rival model is not league-specific).
* Stated in advance: a corrected model will say "take him now" far more
  often on fallen players. That is what the record says it should do; the
  human split decides whether it holds outside autopick rooms.
* What the study cannot do: a display calibration map. e_best_next is the
  raw simulation's joint expectation; only a rival-model change reaches
  the decision.

Command: venv\Scripts\python.exe scripts\fit_survival.py --fit --stage
rival_study --objective shown --sims 100 --every 4 --confirm-sims 400
--workers 6 --fit-out reports/survival_fit_rival.md

## 2026-09-04 (47) — bench set (survival drop-off, contingency, band tiebreak): built, measured, NOT shipped

User-approved design (three items from the bench critique): rank bench
rows on cost of waiting (insurance now minus expected_best over the
position's candidates and their simulated survivals), add a contingency
term for a backup whose starter is on another roster (absence table x
uplift over my weakest starter, never stacked on my own handcuff), and
break bench near-ties (2.0 pts) on the published band from the upside
round. Knobs: engine.bench_survival_discount, engine.bench_contingency;
the tiebreak rides late_round_dispersion. Ten tests. Defaults off.

Measured on the season replay (the one grader that sees the bench:
empirical absences, wire streaming; scripts/season_replay.py --set, A arm
= insurance as shipped). reports/season_bench_knobs.md.

| arm | keefamania (10 seats) | omnibeta (12 seats) |
|---|---|---|
| all three | -17.9/season, se 1.0, 1 better 8 worse | -24.4, se 1.2, 2 better 10 worse |
| survival drop-off alone | -1.7, se 0.4, 4 better 2 worse | not run |
| contingency alone | -4.4, se 0.6, 1 better 5 worse | not run |
| band tiebreak alone | 0.0, ten identical rosters | not run |

Mechanism of the bundle's loss, visible in the roster shapes: seats end
QB1 RB7 (keefamania 8 and 9: -87 and -47; omnibeta 1, 2, 3, 11). The
contingency term inflates rival-backup RBs, the drop-off ranks them as
urgent because they do not survive, and the QB2, who always survives,
costs nothing to wait on at every turn and is never taken. Pure cost of
waiting has no notion that picks run out; the market path has the
must-fill window for that, the bench has no slot obligation. The season
grader, which streams a wire QB through the QB1's bye and absences,
punishes the missing QB2 hard, and in doing so says the round-10 QB2
the insurance formula produces is right.

DECISION: none of the three ships. All default off. What would change
it: a two-pick form for the bench (value now plus the expected best still
available at the OTHER positions next turn, so a safe large item is taken
as soon as nothing scarcer is worth more, and at the last bench pick
value is all that counts), measured the same way. Not built: the user
approved the drop-off form, and the measurement, not a redesign on the
spot, is what should reopen it. The band tiebreak is a true null here and
stays available for a board where bench near-ties are common.

Resolution note: the season replay resolves 0.4-1.2 points a season; a
-1.7 is small but real, not noise.

## 2026-09-04 (48) — availability re-verified against dated sources; Keefamania projection overrides retired; two-way players indexed

Availability (data/external/availability.csv), 33 rows re-verified today
by web search against dated reports (ESPN, NFL.com, CBS, NBC, team sites,
beat writers), notes rewritten with the source and date; the four
Sleeper-Q "flag only" rows from 8/31 with no news (Dicker, Metcalf, Evans,
Flowers) keep their date. Changes:

* to `out` (zeroed): Christian Kirk (IR, calf, 4+ games), James Conner
  (IR, foot, 4+ games), Tank Dell (must miss 4, "nowhere near ready"),
  Jordyn Tyson (IR, hamstring, 4+ games), Isiah Pacheco (IR, back, return
  "the hope"). Same rule as Charbonnet: a season-opening IR/PUP stint is a
  fact, and the `out` status has no partial-season form. Jacobs (exempt
  list, season opens on it), Charbonnet (reserve/PUP), Aiyuk
  (reserve/left squad), Higgins (IR, season) re-confirmed.
* rows removed: McCaffrey (healthy, full practice), Pittman (minor
  hamstring, no concern; a Steeler now).
* everyone else stays `compromised` with today's fact: Kamara (likely
  misses Week 1), Kittle (real chance at Week 1), Love (50-50), Egbuka and
  McMillan (not locks), Nabers (not committing), Monangai (week-to-week),
  Ty Johnson (up in the air), the rest trending to play.

Keefamania projection overrides (overrides.keefamania.csv): the five
Aug-19 candidate rows (Reed, Golden, Tuten, Tyson, Allgeier) are RETIRED,
the file is a header. Under #45 the projection is the DraftSheet headline
dated 2026-09-01, which post-dates every fact those rows carried; a
projection override against the sheet would contradict "solely the
sheet". Availability is the channel that remains. tests/test_overrides
updated to assert the retirement.

Two-way players: Sleeper's refreshed universe lists Travis Hunter as
position DB with fantasy_positions [DB, WR]; SleeperIndex bucketed by
`position` only, so the sheet's WR line for him did not match and the
board reported him UNPROJECTED at ADP 125. SleeperIndex now indexes every
fantasy position, primary holder winning a name collision. Hunter lands at
63.4 (headline basis, estimated: he is off the DraftSheet page). Sheet
names unmatched fell from 10 to 4 (three fullbacks, Hollywood Brown).

Also measured: the RB-only games table against the external proxy arm
(`lines_gt_rb` vs `lines`, reports/games_table_gate_lines_rb.md) passes
both halves (RB MAE 66.5 -> 64.1 on 2024->2025 keefamania, outcome +0.35%,
one seed). Moot on the headline basis: the sheet already carries a
rank-based durability haircut and `external_projection` excludes
discounted sources from the table. Nothing to ship; recorded so nobody
re-runs it.

Board after this: 226 players, 190 headline, 36 K/DEF synthetic, 5 zeroed
on the board (Jacobs, Tyson, Pacheco, Conner, Charbonnet; Kirk, Dell,
Aiyuk, Higgins are outside the pool). Suite 729 passed.

## 2026-09-04 (49) — the sheet's source has history after all: FantasyPros preseason consensus from the Wayback Machine gates as a flip

#44 and #45 recorded the sheet switch as a philosophy decision because the
repo held no history for it. FantasyPros' draft projections pages
(nfl/projections/<pos>.php?week=draft) are archived, and the draft page is
STATIC once the season starts: the November 2024 RB capture still shows
McCaffrey at 280.6, the December 2024 WR capture Nacua at 94.7 catches and
1,299 yards (he missed six games that year), Kelce within 3 points of his
May line. So a post-kickoff capture of the draft page is the preseason
table.

scripts/fantasypros_history.py: CDX lookup per position and season,
preference to captures in [Aug 1, kickoff], else the earliest after; the
wrapped capture parsed (Wayback rewrites URLs, never table text; the raw
id_ route sometimes returns gzip bytes); stat columns in the sheet's own
tab layout (external.SHEET_COLS), scored in league scoring so the page's
FPTS column and its scoring never enter. Captures used: 2024 QB Sep 5
(preseason), RB Nov 7, WR Dec 16, TE Dec 3 (static); 2025 QB Sep 2, RB Aug
26, WR Aug 20, TE Aug 22 (all preseason). data/external/fantasypros_history/
(8 files, 1,224 players). `--attach <league>` adds an `fpros` column to the
backtest rows (season T of each pair).

Gate (scripts/source_gate.py, candidate fpros, rivals blend and lines,
reports/fpros_gate.md): DECISION flip.
* accuracy: keefamania MAE 57.6 vs 57.8 (ratio 0.997), rho equal; omnibeta
  61.8 vs 63.0 (0.981), rho +0.021. By cell: RB on 2024->2025 is the big
  one (57.4 vs 68.2 keefamania, 58.8 vs 70.6 omnibeta), QB is worse in
  three of four cells (the model's QB regression is the better QB arm), WR
  and TE a wash.
* outcome: 44 slot-drafts, blend 1554.5 -> fpros 1700.5, +146.0 (+9.4%),
  better in 34, worse in 10; by pair +140.9, +228.8, +19.2, +208.0. The
  candidate changes 505 of 572 of our picks. One seed, rivals pinned to
  ADP, so the slot-drafts of a pair are one universe sampled at each seat.
  Prior source gates moved lineup points by about 1%; this is nine.

Reading. The gain is where the model's known weakness sat: #23 found the
board fat from RB 49 on, and the outcome half is exactly the draft that
punishes fat deep RB numbers. The consensus is not much more accurate on
MAE; it is much less wrong at the tail the engine drafts from. What the
history validates is the consensus LINE (the sheet's position tabs). The
headline transform (#45: rank-based durability haircut plus the ECR-tab
line, averaged) is not what was archived, so it stays a definition. And
the QB cells say the model's QB arm is better than the consensus; a
combine that keeps the model at QB is a candidate for 2027, not for this
draft.

Follow-up worth doing when time allows: 2023 captures exist for all four
positions (Sep 6, 2023); adding the 2022->2023 pair to the backtest would
give the gate a third season.

## 2026-09-04 (50) — housekeeping: wire floor, turn look-through, bridge double response, planner note

* `fallback_floor: wire` (new mode). #42's `replacement` floor churned 28%
  of picks on the headline board with the currency mismatch gone (the
  board carries no proj_market_pts, so _fb is the blend everywhere): the
  season baselines are drafted players by round 5, so as a floor they
  overstated what is freely available and bound in rounds 5-7 where
  nothing was empty. The wire (bench.waiver_ppw, draft_k-th
  predicted-undrafted player, x17) sits below every survivor while
  survivors exist and is the honest answer when a position is picked
  clean. Churn 8 of 150 picks, all K/DEF order in rounds 14-15. ON for
  Keefamania.
* `turn_look_through` (new knob). At the turn the survival window had zero
  rivals, every survival read 1.0 and both picks ranked on value alone.
  Now an empty window looks through to the following turn (opening after
  my consecutive pick) and pair_rank prices the partner at best_now
  (`partner_certain`). Churn 5 of 150, seats 1 and 10 only, rounds 4-6.
  ON for Keefamania. Harness note: draftlog.sim_window does not mirror the
  look-through, so the calibration record grades a turn-seat prediction
  against the short window; fix when the knob's picks are studied.
* bridge_server /plan: once the plan is on the wire, a failure in the
  post-response logging (or a client that hung up mid-write, the SSL
  EOF/BAD_LENGTH tracebacks of the day) is logged and never answered a
  second time.
* the two-pick planner's fallback note (`_planner_note`) now reaches the
  page in the plan's warnings; it used to stop on the tracker.
* not done, still open: survival_shrink rip-out, the JS local ranker, the
  two-pick bench form (#47's follow-up), merge_feed empty names,
  _pos_allowed must-fill, roster parser second copy.

Tests: tests/test_turn_and_wire.py (6). Suite 736 passed.

## 2026-09-04 (51) — the page no longer ranks; survival_shrink removed; the two-pick bench form measured and not shipped

The JS local ranker is gone (scripts/draft_driver.js, 165 lines). rank()
is now: the engine plan; else the last plan the gate dropped this turn,
kept as `stalePlan` and ranked minus everyone drafted since (source
`stale-plan`, the why prefixed "STALE PLAN (engine plan from pick N, M s
old; bridge unreachable)"); else nothing, labelled `none`, so draftTop
declines and the queue and Yahoo's list take the pick. The queue planner
still applies guardrailOk to the engine's rows, which is where the
guardrail coverage now lives in the driver tests (a stale plan listing a
QB2 before the gate or a K with ten picks left never reaches the queue).
Twelve tests that exercised the deleted ranker are gone, four are added.
Found on the way: the store-drafted check keyed on idKey folded Bijan and
Brian Robinson onto one key, so Bijan going at pick 2 marked Brian drafted
for the rest of the room; rows whose key collides on the board now match
on the whole name. The runbook and the scrutiny report know the label.

survival_shrink is removed outright: the knob, urgency.calibrate(), the
one-time warning, the logged field, the config block, the harness
override and the tests around them. `survival` and `survival_raw` remain
two keys over one vector (the page reads one, the calibration harness the
other). DECISIONS #26 retired it; nothing had read a value other than 1.0
since.

bench_two_pick (the follow-up #47 named): a bench position scores as its
insurance now plus the expected best insurance still gettable at the
OTHER bench positions next turn, value alone at the last bench pick.
Built behind a knob and measured on the season replay against insurance
as shipped:

| league | two-pick vs insurance | seats better / worse / tied |
|---|---|---|
| keefamania (10) | -0.0 / season, se 0.3 | 4 / 2 / 4 |
| omnibeta (12) | -8.2 / season, se 0.8 | 2 / 5 / 5 |

It fixes the QB2 starvation the drop-off caused (every roster keeps its
QB2) and buys nothing for it. DECISION: does not ship; default off. The
bench pricing as shipped stands, and with it the round-10 QB2 the user
asked about: the season grader has now said three times that it is the
right pick.

Bench work for a future season, if any: the bench formula's inputs are
position base rates and a wire; the only bench change the grader has
liked was the wire correction (#36). The next candidate is the grader
itself (two seasons of actuals, not a simulated season).

### #46 result (2026-09-04 21:50 PT): fit and leave-one-room-out both pass; the knob moves

Fit (scripts/fit_survival.py --fit --stage rival_study --objective shown,
41 rooms, sims 100, every 4th state, confirmation at 400;
reports/survival_fit_rival.md). Grid winner: rival_draw `order`,
sigma_early 10 / sigma_late 45, autopick_list_prob 0.2. Shown-row log
loss 0.596 against today's 0.742; pool 0.192 against 0.209 (guard
passes). Shown calibration, pooled, fitted vs current: 81% shown survives
70% (was 58%), 60% survives 45% (was 34%), 40% survives 31% (was 20%), the
top bucket 97% survives 90% (was 89%). Cost: the whole pool's bottom
bucket over-corrects (13% shown, 34% survive) and the human room's pool
under-promises its low and middle buckets by 13 to 15 points; on that
room's shown rows it is a wash at n=117.

Leave-one-room-out (--loro --stage rival_loro, a genuine refit per fold on
the coarse grid {lottery, order} x sigma {6, 10} then list-walk {0, 0.2};
reports/survival_loro_rival.md). The fitted point is the SAME in all 41
folds. Held-out shown log loss: fitted wins 35 of 41 rooms, pooled mean
0.528 against 0.613 (delta -0.085). The one human room (the Omnibeta
draft): 0.752 against 0.842, a win. Row-pooled whole-pool log loss:
0.1916 against 0.1832, worse by 0.0084, inside the 0.010 guard. The six
losses include two of today's three sheet-board rooms (10713941 +0.23,
10714820 +0.03), which is worth a look when more sheet-board rooms exist.

Against the pre-registration: objective PASS, pool guard PASS (fit and
LORO), human room PASS, LORO majority PASS, LORO pooled PASS.

DECISION: config.yaml (global; the rival model is not league-specific)
moves to rival_draw order, sigma_early 10, sigma_late 45,
autopick_list_prob 0.2. Pick churn of the point on the headline board,
ten seats of the Omnibeta log: see the line under this entry. Stated in
advance and now true: the engine will say "take him now" more often on
players past their ADP. The bridge was restarted on the new point.

Churn of the fitted point vs the old defaults, headline board, ten seats: 32
of 150 picks (21%), rounds 1-13, position-neutral (QB 5, RB 15, WR 10, TE 2
left and taken alike). The sim now takes fallers off the board sooner; the
roster shapes do not move.

## 2026-09-04 (52) — two follow-ups from the room 10726459 review

* Bench band tiebreak needs a margin. At pick 85 Pierce went over Tate on a
  band of 13.2 against 13.1 with Tate 3 projection points better; at 76
  Dowdle over Pollard and at 96 Mahomes over Dart went the same way on
  wider gaps. The tiebreak now fires only when the range is at least
  BENCH_BAND_MARGIN (20%) wider. Value still decides outside the 2-point
  tie. Test added.
* Runner-ups instead of padding. The engine always held each open market's
  #2 and #3 (the shortlist behind its representative) and threw them away,
  so with one slot open the plan was one real row and two 'padding' lines.
  Tracker keeps them (_market_alternates), yahoo_bridge.runner_up_rows
  appends them after the named rows with their own survival and gap to the
  first choice ('runner-up at TE: the engine's #2 choice there, 6 pts behind
  its first · 92% chance ...'), the driver and the scrutiny report label
  them, board-order padding remains only below that. Test added. Suite 730.

## 2026-09-05 (53) — near-ties between skill players break on projected touchdowns (user decision)

The user questioned Rice over Javonte Williams at pick 27 of room 10727517
(4.7 apart on the ranked number, 2.8 of it own-edge, both markets flat) and,
after the ECR and range comparisons, asked for projected touchdowns as the
tiebreak. Measured before building:

* 2024 and 2025 FantasyPros draft projections against actuals, same-position
  pairs projected within 6 points: the player with MORE projected touchdowns
  scored less 58% of the time at RB (273 pairs) and 57% at WR (623 pairs),
  in each season separately; QB 45% (98), TE 54% (54). Earlier ADP as the
  same tiebreak: 51-53%. Across positions, RB-vs-WR pairs within 6 points
  pick the RB 80% of the time and he scored more 49%. Touchdowns are the
  least repeatable part of a stat line, so the rule prefers the projection
  most likely to regress.
* The user weighed that against role ("javonte is gonna get the yards too,
  he's the workhorse") and reaffirmed. It ships as asked, with the evidence
  here.

What shipped. `proj_td` (rush + rec + pass touchdowns from the source stat
line; a count, no games or basis scaling) on the tiers csv and in
boardrow.ENGINE_FIELDS. Engine knobs `tie_break` (scarcity | touchdowns) and
`tie_window`, global defaults scarcity / 1.0 = today's rule byte for byte.
planner.pair_rank: for two RB/WR/TE candidates whose pairs are within
tie_window and whose touchdown counts differ, the higher count goes first
and the label reads "near tie (N pts) with X: more projected touchdowns (a
vs b)"; the rule decides that pair in either direction, so the reversed pair
cannot swap back on scarcity. A pair with a QB, K or DEF, or equal counts,
keeps the scarcity rule inside NEAR_TIE. leagues/keefamania.yaml: touchdowns,
window 5.0 (wide enough for the 4.7 that prompted it). Seven tests. Suite 737.

Measured after building, keefamania:

| instrument | result |
|---|---|
| season replay, 10 slots x 200 seasons, touchdowns vs today | -5.0 pts/season, se 0.4; 0 slots better, 4 worse, 6 tied (-0.3%) |
| churn, our first-seven-round picks in the six sheet-board rooms | 4 of 42 change |

All four changes go from a WR or TE to an RB: JSN -> McCaffrey at 7 (13.3 vs
9.6 TD), Rice -> Javonte at 27 (11.9 vs 10.5), Fannin -> Tuten at 54 (10.7
vs 5.7) and Fannin -> Judkins at 55 (8.7 vs 5.7). Two of the four take a
running back over the last TE at his tier, because tight ends score fewer
touchdowns than backs at the same value; that is a position tilt built into
the rule, not a read on those players. Restricting the comparison to RB vs
WR is one line (planner.TD_TIE_POSITIONS) if the user wants the TE timing
left alone.

DECISION: shipped for keefamania on the user's call, default off everywhere
else. The season replay is bench-neutral and cannot see a starter tiebreak
worth 4 picks in 42, so the -5 is noise-sized and not the verdict; the
instrument that can judge it is the 2026 actuals against the rooms drafted
under it.

### #53 addendum (2026-09-05 09:50 PT): reverted

The touchdown tiebreak ran for one room (10790713, seat 5). It fired once,
at pick 36: the engine's arithmetic had Etienne 0.8 ahead of Rice, the
scarcity rule would have kept Etienne (39% to survive against 59%), the
touchdown rule promoted Rice (10.5 against 8.4) and the page said so. In
hindsight Rice plus Skattebo at 45 was worth 52 of edge against 41 for the
Etienne path. One firing is an anecdote. The user reverted it the same
morning: leagues/keefamania.yaml is back on tie_break scarcity, window
1.0, today's rule byte for byte. The knob, the proj_td column and the seven
tests stay, measured and off, like the bench knobs.

## 2026-09-05 (54) — the DraftSheet headline is reproduced from the workbook's inputs under the league's rules

The user handed over the 09-04 copy of the FantasyPros workbook and said it
is the DEFAULT-settings copy: the loader has to apply Keefamania's rules and
land on the right number whatever the Scoring tab says. What the copy said:

* Scoring tab #TEAMS 12 (Keefamania is 10); roster and scoring identical to
  the league. Team count moves only VBD and PS on the page, never PTS.
* Every headline 7-9% higher than the 09-02 copy with the raw lines nearly
  unchanged (139 of 475 tab lines moved, almost all rounding; Gibbs +6
  carries, Sadiq and Mason Taylor at TE, Daniel Jones). The Aggregate
  formulas changed: LOW/AVG/HIGH scale by (17 - missed) instead of
  (16 - missed), and the headline is AVERAGE(AVERAGE(LOW,HIGH), AVG,
  ECRpts) (three-way) instead of AVERAGE(LOW, AVG, HIGH, ECRpts).
* The TE block is half-edited: row 3 says 17, rows 4-52 still say 16, and
  the cached page values follow the formulas, so on the page every tight
  end sits about 7% below where the other three positions sit. McBride
  reads 164.8 on the page and 175.7 on a consistent 17 basis.

What shipped (draftkit/external.py, projections.py, config.yaml, tests):

* `from_sheet(line="headline")` no longer copies DraftSheet PTS. It rebuilds
  it: tab low/base/high scored with the LEAGUE yaml plus the rookie bump,
  times (games - RISK missed games for the player's ECR slot) / 17; the
  ECR-slot points as the k-th largest AVG of the position's ranked block
  (k = the player's slot, window read off the LARGE range); the average in
  the workbook's form. `sheet_headline_spec` reads games, form and windows
  off the Aggregate formulas on every row of every block, takes the
  majority, and names blocks that disagree (`off_basis_positions`). The
  reproduction runs every position on the majority basis, so the stale TE
  block does not become a position tilt on the board; the CLI warns.
* The row carries its basis (`pts_basis`, new schema column; the basis
  table's fixed 16 for the headline source is gone) and
  `source_basis_expr` reads it first. The board scales 16/17 on the 09-04
  copy; the shift against the 09-02 board is (m/17)(1/17) of the line,
  under a point.
* `sheet_scoring` reads the Scoring tab into draftkit keys and the loader
  reports every difference from the league yaml (none on either copy);
  `sheet_updated` reads the 'Updated:' cell, which is now the as-of.
* Parity (tests/test_sheet_parity.py) runs over BOTH copies: tab lines
  exact on both; the reproduced headline against the page exact to the
  cent on QB/RB/WR of the 09-04 copy and on all four positions of the 09-02
  copy, one deep-tail row (Ty Simpson, QB40) 0.05 off on both from a
  VLOOKUP miss inside the workbook's own block; TE on the 09-04 copy
  flagged and confirmed stale (page/board ratio 0.85-0.96). Synthetic
  tests cover both formula forms, the reported-not-applied scoring, and a
  half-edited block.

Board rebuilt on the 09-04 copy; the diff against the 09-02 board and the
bridge restart are on the line under this entry.

DECISION: the workbook the league runs on is whatever the user downloads,
settings and all; draftkit owns the rules. If FantasyPros ships a shape the
detector does not recognise, the loader raises; it never falls back to the
page.

Board on the 09-04 copy against the 09-02 board (226 players both): mean
+1.4 points (the three-way average lifts the middle of the range; the
17-game basis cancels against the 16/17 scale within a point); 147 players
move more than 1 point, 19 more than 3, 4 more than 5 (Gibbs +7.6 on his
own line refresh); by position QB +2.3, RB +1.8, WR +1.5, TE +0.9. Value
rank moves of 5 or more inside the top 120: Garrett Wilson 55 to 46, Jaylen
Waddle 86 to 73, Bucky Irving 49 to 58, Jayden Daniels 42 to 47, ten others
by 5 to 8. AJ Dillon enters the ECR window, Adam Randall leaves it. Rice
169.9 to 170.2, Javonte 175.5 to 177.8, McBride 164.1 to 165.3 (on the
consistent basis; the page's stale TE block reads 164.8 against 175.7).
Bridge restarted on the new board and verified.

## 2026-09-05 (55) — bench ranks on the raw edge, ties break on the ceiling; starter near-ties break on the floor (user design)

Three rooms in a row (10727517, 10728751, 10790713) spent picks 105-125 on
running backs projected BELOW the waiver-wire back over receivers projected
above theirs. Mechanism, watched live at pick 105 of 10790713: once a
reserve is held, every further reserve at the position is worth 0-2 points
of insurance, the insurance formula floored a negative edge to zero so a
sub-wire back TIED a receiver worth 2, and inside that 2-point window the
late-round tiebreak preferred the wider published range. Rodriguez's range
was 22 wide on a 77-point projection; Sutton's 4 wide on 117. Every version
of Sutton outscored every version of Rodriguez and the engine still took
Rodriguez. The user specified the fix.

Shipped, no knob (the old behaviour was the defect):

* `bench.insurance_value` returns `value_raw` / `edge_raw` (edge before the
  floor x weeks) beside the floored `value` / `edge`. `_bench_candidates`
  picks each position's row and sorts across positions on the RAW value;
  the reason string still shows the floored number. A man below the wire is
  negative and cannot tie a man above it, and he is no longer the
  position's row at all: the wire's own best back (raw ~0) is.
* Bench near-ties (within BENCH_TIE 2.0 on the raw value, per position and
  across positions) go to the higher CEILING: `proj_hi`, else `proj_pts +
  proj_band / 2`, else the order is left alone. Width is gone
  (BENCH_BAND_MARGIN and the band tiebreak removed, DECISIONS #47 item 2
  and #52 item 1 superseded).
* Starter near-ties (planner.pair_rank): after the survival pass, adjacent
  rows within NEAR_TIE whose survivals are within FLOOR_SURV_TOL (5 points)
  go to the higher FLOOR when the floors differ by FLOOR_GAP (3 points) or
  more: `proj_lo`, else `proj_pts - proj_band / 2`, else left alone. The
  reason names the counterparty: "near tie (0.5 pts) with Rashee Rice:
  higher floor (161 vs 150)". A 2-point survival difference no longer
  decides a coin flip on its own.
* So that `proj_hi` / `proj_lo` ARE a ceiling and a floor: a single
  source's own published high and low lines (the sheet's high/low rows,
  scored in league settings, on the headline basis) now become
  `pts17_hi` / `pts17_lo` in combine(); with two or more sources the
  cross-source max/min stand as before. On the Keefamania board 190 skill
  rows carry hi >= pts >= lo; projections and VORP are unchanged.

Tests (tests/test_bench_rows.py, test_planner.py, test_external.py): the
raw value beside the floored one; Rodriguez against Sutton (Sutton heads the
bench list, Rodriguez is not the RB row, the wire back is); twins that tie
on the raw value break on proj_hi, then on the band fallback, and are left
alone without either, never on width; Javonte against Rice (Rice 0.5 ahead
and 2 points scarcer: the survival rule keeps him, the floor rule moves
Javonte up and says why), the rule stays out at a 20-point survival gap,
needs 3 points of floor, falls back to the band, and leaves a floorless pair
alone; the sheet's high/low become pts17_hi/lo. Three band-width tests
removed. Suite 752.

Measurements are on the lines under this entry (season replay against the
insurance arm of the 09-05 morning run; bench churn against the last four
rooms' actual picks).

Measured after building. Season replay, keefamania, 10 seats x 200 seasons,
insurance (new rules) against a VORP bench on the 09-04 board: +5.1 points
a season, paired se 0.6, 6 seats better, 3 worse, 1 tied. (The morning's
run had the old insurance rules at 1551.4 mean on the 09-02 board; the new
rules land at 1554.2 on the 09-04 board, whose VORP-bench arm is 1549.1, so
the rule and the board refresh are confounded there and only the paired
+5.1 is clean.) Bench churn against the four rooms' actual picks (24 bench
picks after pick 70, K/DEF excluded): 18 change. In room 10790713, the one
room drafted on today's board, exactly the three sub-wire backs change,
Rodriguez -> RJ Harvey (108 pts), Randall -> Rachaad White (106), Tracy ->
White, and the other three bench picks stand. In the three rooms drafted on
the 09-02 board the WR row moves Pierce -> Tate, the QB2 Mahomes -> Dart and
the first RB reserve Dowdle -> Henderson; those ride on the board refresh
(Henderson 134.9 -> 136.9 against Dowdle 128.2 -> 129.5) as much as on the
rule and are not separable here.


### #54 note (2026-09-05 11:30 PT): the league-settings copy

The user entered Keefamania's settings into the same 09-04 download
(`DraftSheets_2026_Keefamania_10tm_halfPPR_1flex_v2.xlsx`: Scoring tab 10
teams, 1/2/2/1/1 + 6 bench, scoring identical to the league yaml, Updated
2026-09-04). Checked against the default copy: 0 of 485 tab lines differ,
0 of 237 page PTS differ, the TE block is half-edited in this copy too (so
it is FantasyPros' template, not the download's settings), and
`from_sheet` yields the same headline, band, low/high lines and basis for
every one of 492 players to the cent. tiers.keefamania.csv rebuilt on it is
byte-identical. That is the direct proof of the ask: the loader applies the
league's rules to whatever copy it is handed. The v2 copy becomes the
configured sheet_path because its page (VALUE, PS, tiers) is the one that
matches the league when the user reads it; a test now holds the two copies
to one board.

## 2026-09-05 (56) — review of the morning's changes (e4065c8..HEAD): ten findings, all fixed

Eight review angles over #53-#55 plus the sheet swap, verified against the
code and the live board. What was wrong and what changed:

1. **The board sat at page x 16/17.** projections scaled every row by
   games/basis; the 09-04 headline is stated on 17, so Gibbs read 274.2 on
   the board and 291.4 on the sheet, against #45's "engine and page agree on
   every number" (true on the 09-02 copy only because its basis was 16). A
   row that STATES its own basis (pts_basis) is now taken at face value:
   proj_pts = pts17. Board now equals the page on QB/RB/WR to 0.1 (the TE
   block is on the consistent basis, #54). K/DEF synthetic lines keep the
   16 scale, so K/DEF slide a few value ranks; every skill number rises 17/16.
2. **The headline block only held Sleeper-matched rows.** The workbook's
   LARGE() block ranks every tab player; four unmatched deep names (Bam
   Knight, Connor Heyward, Riley Nowakowski, Hollywood Brown) became zeros
   and shifted the ECR-slot points of everyone below them (Guerendo 7.66 vs
   5.76). reproduce_headline now runs over every parsed tab row, matched or
   not, keyed by (pos, name). Test with an unmatched RB1.
3. **The ceiling tiebreak could promote a man below the wire** (raw -0.6
   inside 2.0 of raw +1.1). Below-wire never wins a tie against above-wire,
   per position and across positions. Test.
4. **A lineless single source read its point as a floor and a ceiling.**
   pts17_lo/hi coalesce to the point when a source publishes no lines, so
   on a Sleeper-only board the floor rule would have been "higher projection
   wins". One helper, boardrow.published_range: lines when they are a range
   (both ends on the point is not one), else the point +/- band/2, else
   None; used by the planner floor and the bench ceiling. Tests.
5. **The floor pass left a stale "scarcer player first" label** on a row it
   demoted. The touchdown, survival and floor rules are now one comparator
   in one bubble pass, one label per swap: TD (knob) inside tie_window;
   inside NEAR_TIE survivals more than 5 points apart -> scarcer first, else
   floors 3+ apart -> higher floor, else any survival difference -> scarcer.
   Same outcomes as the passes; no stale labels. Test with the order reversed.
6. **rank_window defaulted silently** to 50/100 when the LARGE() range was
   not recognised. It raises now, like the games basis and average form.
   And the page is the oracle: when the Scoring tab matches the league,
   more than two page rows at 20+ points off by >0.05 raises instead of
   shipping a board built on a misread formula.
7. **The two-pick and survival-discount arms still scored on the floored
   value.** Both now use the raw value (knobs stay off).
8. **tie_break was a free string**; a misspelling silently ran scarcity
   under the wrong log stamp. apply_engine_cfg rejects anything but
   scarcity / touchdowns. Test.
9. **Triple _line_touchdowns definition, triple pts_basis key** (a patch
   applied three times). One of each.
10. **Stale prose**: the TD rule described as live (config.yaml, tracker,
    planner), "basis 16" in external/projections, the module docstring
    saying the high/low lines are ignored, the band tiebreak said to ride
    late_round_dispersion. Rewritten. sheet_path / sheet_as_of moved from
    config.yaml to leagues/keefamania.yaml (a league fact; a league without
    one has no sheet source, reported, and a blank path can no longer open
    the repo root as a workbook).

Also from the review, recorded and not changed: the ECR-slot parser is now
one whitespace-tolerant function (_split_slot) used by the spec, RISK and
ECR readers; the bench churn artifact's 19th "change" was Mahomes vs
Mahomes II in a name compare (the entry's 18 stands); the parity module is
~40 s of the suite and could share workbook fixtures; combine(mean) carries
no basis (mean mode is off and unjudgeable before 2026 actuals, #30); the
majority-vote basis stands over a per-row basis because the page's stale TE
block would otherwise become a position tilt on the board. Suite 769.

Board after the fix (v2 workbook): every QB/RB/WR headline row equals the
page within 0.1 except the five availability-`out` players the board zeroes
(Tyson, Jacobs, Charbonnet, Pacheco, Conner); Gibbs 291.4, Rice 180.8,
Javonte 188.9, McBride 175.7 (consistent basis). K/DEF move at most 4 value
ranks (Texans 39 -> 40, Fannin 40 -> 39 the only top-40 change). Bridge
restarted on it and verified.

## 2026-09-05 (57) — the floor rule compares floors over each position's replacement

First live firing of the #55 floor rule, room 10795644 pick 31 (seat 10,
the turn, survivals to pick 50 both ~0): the pair had McBride 0.9 ahead of
Hall; raw floors 161 (TE) against 166 (RB) moved Hall up. McBride went at
33, the TE slot fell to Fannin at 70 (19 edge against McBride's 56), Hall
in the flex was worth 29 against a near-zero flex market at 70: about 8
edge points against the rule. The defect is the currency: the pair number
prices every player against his position's fallback, and the floor rule
compared raw points across positions, so a tight end's 161 (51 above the
TE he would otherwise start) lost to a back's 166 (16 above his back).

Shipped (user, 2026-09-05): planner._floor returns the published floor
MINUS fallback[pos] when the pair carries a fallback table (always, on the
live path); the label reads "higher floor over replacement (16 vs 10)".
Without a fallback (greedy path, tests) raw floors stand as before.
FLOOR_GAP 3 is now three points of floor edge. Test: an exact pair tie
where raw floors say Hall and the pair's currency says McBride, the
reverse case with the label, and the inside-the-gap case. Suite 770.
The bench ceiling rule compares raw ceilings across positions with the
same weakness in principle; bench rows are already priced against each
position's wire, so it is left as is and noted.

## 2026-09-05 (58) — a handcuff's uplift counts only in his starter's weeks (knob, measured, off)

Room 10796348 pick 73: Monangai (115 pts, backs up our flex D'Andre Swift)
was the RB insurance row at 47 points over Pollard (142) at 35 and Warren
(144) at 36. The whole margin is the handcuff uplift: his 6.8 a week is
lifted to 9.9 (x1.46, capped at Swift's rate) and that rate is multiplied
by all 9.6 cover weeks, which are the expected absences of all three
starting backs. He inherits Swift's role only when Swift is out (about 4
weeks); when Achane or Love is out he plays at his own 6.8. Split that
way he is about 33 and Pollard is the row.

Shipped as engine.handcuff_split (default off = the DECISIONS #8 pricing,
which the worked-example tests encode). bench.insurance_value(...,
split_handcuff=True) prices the starter's own absence weeks
(weeks_needed(pos, 1, 0), capped at the cover) at the uplifted rate and the
rest at the backup's own rate; the reason string's per-week edge is the
blend; `handcuff_weeks` is returned. Test on the Monangai numbers, both
settings.

Measured, keefamania season replay, 10 seats x 200 seasons, split against
today: -0.8 points a season, paired se 0.1, 0 seats better, 1 worse, 9
tied. The grader is nearly blind to it (a handcuff row rarely changes who
starts in the replay) and where it saw anything it went the wrong way by a
hair. DECISION: off. The pricing argument is recorded; the knob is one line
away if the user wants it on. It cost nothing in the room: Pollard lasted
to 88 and we took him there.

## 2026-09-05 (59) -- staged ranking replaces pair-first (user design, no knob, mocks are the check)

The user's design, shipped as written on the afternoon of the draft.
Starter rounds (draftkit/staged.py): 1. urgency picks the position,
markets within 1.5 of the top stay live; 2. value (points over the player
you would otherwise end up with, a FLEX entrant against the best flex
fallback) picks the player, within 2.0 goes on; 3. scarcity banded on
survival to my next pick, a 0.15 gap takes the lower, all under 0.20 or all
over 0.85 goes to the pair; 4. variance by round, the higher floor through
round 7 and the higher ceiling after, both over the fallback (#57), skipped
without a published range on every side, within 1.0 to the pair; 5. the
pair decides what is left. At the turn the pair leads and stages 2 to 4
break its ties. Bench rounds (tracker._bench_candidates): every position
pooled on insurance with the role-shift term always priced, score =
insurance x (1 - survival) so a handcuff who will still be there waits,
insurance alone at the last bench pick, ties within BENCH_TIE to banded
scarcity then the ceiling (a man below the wire never wins a tie against one
above it, #55), no pair; all-zero insurance falls through to the ceiling
over the position's wire, then role-shift flags, never board order.
Upgrades keep their market row and lead; bench rows follow in staged order;
the revived market rows trail; no cross-currency re-sort at the seam.

Found on the way: the survival sim scores a market with no survivor at
replacement (VORP 0), so a market that can empty in the window carried a
LEVEL in its urgency and a baseline shift moved it by shift x P(empties).
Under pair-first that only touched the greedy tiebreak; with urgency first
it decides the position. The tracker adds P(empties) x the fallback
player's VORP back, so stage 1 is baseline-invariant with the adaptive
fallback on (test_fallback records the leak and the fix).

The user set aside the deadline rule and the knob for this one: no
measurement gate, the mock rooms are the check. Replay of room 10797402
(the last pair-first room) through the staged engine: the seven starter
picks unchanged; bench order changes only inside the tie band, where late
rows all score under 1 (everyone 90%+ to survive) and the 2.0 band makes
the late bench effectively ceiling order until the last pick. Recorded, not
judged. Knobs bench_survival_discount, bench_two_pick, bench_contingency,
bench_row_wins_dedupe stay registered and switch nothing. Suite 782.

## 2026-09-05 (60) -- what the first staged rooms found: the host's position cap, a 0-point bench pick, a stage-1 market slip

Three rooms, three fixes, all shipped the same hour.

1. **Yahoo refused our seventh running back**, twice (room 10797402 pick 126
   Gainwell, room 10798461 pick 130 White): the thunk timed out, the click did
   not land, the driver logged action-timeout then noland and fell to the next
   name with 7-8 s of the clock gone. The room store carries the rule
   (settings.settings.position_draft_caps: RB 6, WR 8, TE 4, QB 4, K 4, DEF 4).
   guardrails.position_max in the league yaml, enforced in _pos_allowed; the
   driver sends the room's own caps as position_caps and the bridge writes
   them over the yaml (merge_position_caps). The engine already held QB and TE
   at 2 and K/DEF at 1, so only RB and WR were ever exposed.
2. **A 0.0-point Josh Jacobs at pick 116** (room 10799518). Two RB starters
   and two reserves held: a third back covers 0.0 weeks, every back's
   insurance is exactly 0, a receiver at 0.01 kept the zero-insurance
   fallthrough from firing, and the scarcity stage took the "scarcest" of 26
   worthless rows, Jacobs at 57% survival off a stale ADP of 49. Bench
   candidates must now be viable (projection above 0, not out, the wire's own
   test), and the fallthrough fires when everyone is under BENCH_ZERO (0.5
   points) rather than at exact zeros.
3. **Stage 1 read the last market written, not the one kept.** A player who
   wins WR and FLEX had his _mkt overwritten by the FLEX loop, so the ranker
   read 21.9 as the top urgency when the kept WR row said 43.5 (room 10799518
   pick 7). Each player now records every market he won and the ranker reads
   the most urgent.

Also observed and left: in the first staged room six of seven starter picks
were settled by urgency alone (the 1.5 band was entered once, at 56, where
the floor decided Adams over Tuten); the bench timing multiplier behaved as
designed at 76/85 (Harrison at 18% survival first, Pollard at 24 insurance
still there at 85); the survival scorecard over-promised above 50% again,
and the multiplier leans on those numbers, so the refit is next.

## 2026-09-05 (61) -- engine.prefer: the user's named calls inside a market

The user wants Chase over Nacua at pick 3. The sheet has them 1.6 apart
(248.4 vs 246.8) and the engine's tiebreak for a first-round coin flip is the
floor, which Nacua wins by 9.5 (range 247-252 vs 237-257); Chase's case is
the ceiling (+4) and the market (ADP 3.5 vs 5.0). A taste call, not a fact,
so it does not go through overrides.csv (that is for dated facts, per the
deadline conduct rule). engine.prefer in the league yaml holds [preferred,
over] pairs in board names; when a market's best is the second name and the
first is in that market's shortlist, the first becomes the row and the
reason opens with USER PREFERENCE so the trail shows whose call it was.
Inert when the preferred man is gone; malformed entries raise. Tests in
tests/test_prefer.py. Seat 3 with Bijan and Gibbs gone now reads Chase,
Taylor, Nacua.

## 2026-09-05 (62) -- every market row goes through the stages (same-position candidates included)

The user asked whether a market's one representative was properly compared
with the next man at his own position. It was not: each market sent one row
(its top VORP, an ADP tiebreak inside 2 points) and the stages ran only
across markets, so Chase lost to Nacua on 1.6 VORP before any stage ran,
and the same for Taylor against McCaffrey or Allen against Lamar. Under
the design "candidates within 2 points go to step 3" says nothing about
position, and a same-position pair is where the floor and ceiling rules do
the most work because the pair term is identical for both.

Now each market orders its top three (VORP, the ADP tiebreak for the head,
the head still anchors the plan's alternates) and every one becomes a row
carrying the market's urgency. Stage 1 keeps whole markets live or dead;
stages 2 to 5 run over all live rows. A dead-heat pair (within 1.0, the
same-position case: same partner, the pair cannot separate them, and its
own near-tie rule read the floor in any round) falls back to the round's
variance rule, floor through round 7 and ceiling from round 8. A published
range counts as a range whatever the source count (the one-sheet
Keefamania board has LOW and HIGH lines and one source; requiring two
sources would switch stage 4 off for the draft). engine.prefer became a
final reorder (preferred above the named man wherever both appear) instead
of a swap at market selection.

Seat 3 with Bijan and Gibbs gone, preference off: Nacua, Chase, JSN as
three WR rows (value 120.5 vs 118.9, both under 20% to survive, the pair
decided on that 1.6), then Taylor, McCaffrey, Cook. Preference on: Chase
first with the USER PREFERENCE tag. Tests rewritten where they encoded the
one-representative rule (the flex-bound guard now asserts the flex-fallback
pricing directly; the Δ rule is asserted on the market head; the
dispersion tests follow the round's variance rule). The plan's top three
now often come from one live market; the page shows 25 deep.

## 2026-09-05 (63) -- the band, the flat floor, the fitted survival point, the shown-row calibration, and the expectation that follows it

Rooms 10801633 (seat 2) and 10802514 (seat 7) showed the cost of a strict
1.5-point urgency band: TE 21.6 vs WR 15.4 left London (value 62.5)
uncompared with McBride (43.2); QB 27.6 vs RB 24.4 left Henry dead; WR 21.3
vs RB 16.2 left Javonte and Hall dead. And in a two-pick window QB 6.5 over
WR 0.4 decided a position while London out-valued Allen by ten. The user:
"implement your recommendation and mock". Shipped, no knob:

1. A market is live within URGENCY_BAND (1.5) OR within URGENCY_REL (30%) of
   the top urgency.
2. Under URGENCY_FLOOR (8.0) nothing is urgent: the pair leads and stages 2-4
   settle the winning band, as at the turn (label "STAGED (flat: ...)").
3. Survival on the study's fitted point (reports/survival_fit_study_2026-09-05.md,
   eleven rooms, shown objective, baseline corrected to the live engine block
   after the first run ranked draws against a stale literal): rival_draw
   floored, sigma 6/27, autopick_list_prob 0.4; shown log loss 0.525 against
   0.585 for the order/10-45 point #46 chose over four rooms.
4. engine.survival_calibration: a piecewise-linear map through the fitted
   point's shown-row bucket means at 1000 sims (0.16->0.14, 0.40->0.21,
   0.60->0.43, 0.81->0.73, 0.96->0.88), applied to survival (the stages,
   the bench multiplier, the page); survival_raw stays the sim's number.
   The display shrink #26 retired was fitted on a broken horizon; this one
   is fitted on the corrected horizon over 5.5k shown rows. Not LORO-checked:
   the study does not persist row-level predictions at the fitted point, and
   the user's rule for today is that the mocks are the check.
5. Each market's e_best_next and urgency are recomputed from the calibrated
   survivals with urgency.expected_best (the page's independent walk);
   the sim's numbers stay as e_best_next_raw / urgency_raw. Without this the
   stages read a 23% Javonte while urgency still promised a 180-point back at
   47 (room 10802514 pick 34; Judkins was the back at 47).

Replayed through the new engine, room 10802514 pick 14 still takes Allen
(QB drop 20 vs RB drop 13, the pair agrees), pick 27 becomes a flat state
and the pair takes Jeremiyah Love over McBride, pick 34 still takes Rice
over Javonte on the (old) expectation; item 5 is aimed at that.

## 2026-09-05 (64) -- stage 1 picks the position on the deadline horizon, not the one-turn drop

Room 10804278 (seat 7, the complete #63 set) took Josh Allen at 14 and Trey
McBride at 27. The user: "allen and McBride as early picks is really fucking
us". The stage trail:

| pick | one-turn urgency | value on the deadline horizon |
|---|---|---|
| 14 | QB 27.7, RB 17.3 (62% of the top, dead) | Achane 83.9, Allen 55.1 |
| 27 | TE 14.6, WR 6.4 (dead) | Rice 55.1, McBride 47.0 |

Stage 1 measured each position by one-turn urgency: the best now minus the
expected best at my NEXT pick. That is the right two-pick lookahead only when
both positions get filled within the next two picks (RB and WR early). For a
position the plan defers to its deadline, QB and TE, nobody refills next
turn, so the cliff past the three outliers is not a cost anyone pays; the
value stage already prices the deferral correctly against the deadline
fallback, and it was overruled by 29 and 8 points. Room 10803391 dodged the
same trap only because RB urgency landed inside the 30% line. #63's band and
line were widenings of the wrong number.

Change (draftkit/staged.py, no knob, user: "do the rewrite u recommend
before next room"):

1. Stage 1 picks the position by the best deadline-horizon value in each
   market (staged_value of its best row); markets within VALUE_BAND (2.0) of
   the top stay live. Position and player are now chosen in one currency.
   URGENCY_REL is gone; the band tags carry the one-turn urgency for the record.
2. One-turn urgency moves to a tiebreak: inside a value tie across markets,
   a gap of URGENCY_BAND (1.5) or more takes the more urgent market's rows
   on alone; same-market ties skip it. Then scarcity, variance, pair as before.
3. The turn and flat exceptions (URGENCY_FLOOR 8.0) stand: with nothing
   urgent the pair still leads.

Replay of room 10803391 through the new stage 1: pick 14 Achane (RB 83.9
vs WR 69.3, as before); pick 27 Jeremiyah Love (RB 57.4 vs QB 55.1) where
the room took Allen; pick 34 Rice (WR 55.1 vs RB 53.0) where it took
McBride; 47 onward unchanged (flat boards, then bench). Suite 800 passing.
A QB or TE is now taken when his value over the deadline fallback beats the
best back or receiver's, which is what the plan meant by value all along.

Addendum (same room, pick 114): the bench tie broke on the RAW ceiling, so
Mahomes (290) won a 33-row tie against backs and receivers whose ceilings
read 120-160, by position alone. The tie now breaks on the ceiling over the
position's wire (ceil minus 17 weeks of the k=3 wire), the currency the
zero-insurance fallthrough already used; the label reads "higher ceiling
over the wire". A QB2 still wins when he is the best ticket over his wire.
tests/test_bench_rows.py::test_a_bench_tie_breaks_on_the_ceiling_over_the_wire_not_raw_points.

## 2026-09-05 (65) -- no backup quarterback in the Keefamania draft

The user, after mock rooms 10806035 (Lawrence at 92 behind Allen) and
10806744 (Dart at 102 behind Daniels): in a 10-team one-QB league the
bench slot belongs to a high-upside back who can be moved to an IR slot if
hurt, letting a free agent in without a waiver claim; a QB2 cannot be
stashed and sits as dead weight. `guardrails.qb2_earliest_round: 99` in
leagues/keefamania.yaml (was 10; 15 rounds, so a second QB is never
allowed). The yaml position cap could not do it: the room's own draft caps
(QB 4) overwrite the yaml's in merge_position_caps. Verified offline on
room 10806744's states at 99/102/119: the bench rows are all backs and
receivers. Bridge32 restarted on the new league file 17:40 PT; the engine
code is unchanged (commit 93836dc, DECISIONS #64 and the engine lock).

## 2026-09-05 (66) -- the user's two calls: Chase over Nacua, Javonte over Love (preferences, not a wider band)

Asked which thresholds would flip them: Javonte over Love needed VALUE_BAND
2.0 -> 3.0 (the 2.7 gap then reaches the round-3 floor rule, 172.7 vs
171.2); Chase over Nacua is not reachable by any threshold (tied inside the
band, both 18% to survive, the pair takes Nacua's 1.6; Nacua also wins the
floor 246.8 vs 237.3, Chase only the ceiling). The user asked for the band
move plus the Chase preference.

Tried: VALUE_BAND 3.0 replayed on room 10803391 pick 27 pulled Allen (55.1)
into the tie with Love (57.4) and the cross-market urgency tiebreak (QB
17.9 vs RB 2.0) took the QB in round 3, the #64 outcome the user had just
ruled out; Javonte was never compared. Reverted to 2.0 the same minute.

Shipped instead: leagues/keefamania.yaml engine.prefer =
[[Ja'Marr Chase, Puka Nacua], [Javonte Williams, Jeremiyah Love]] (final
reorder, USER PREFERENCE rows, DECISIONS #61). Verified on the engine:
10803391@27 -> Javonte, pick-3 state with Gibbs/Bijan gone -> Chase. Suite
subset green (staged, prefer, calibration). Bridge34 restarted 17:49 PT on
commit of this entry; draftkit/staged.py carries only a comment change
against 93836dc.

## 2026-09-05 (67) -- round floors: no QB before round 4, no TE before round 3

User (17:52 PT), after the #66 finding that any widening of the value band
hands round-2/3 ties to the QB market through the urgency tiebreak: ban the
positions outright early instead. `guardrails.earliest_round: {QB: 4, TE: 3}`
in leagues/keefamania.yaml; Tracker.position_earliest_round is enforced in
_pos_allowed (the single guardrail gate, so markets, the bench and the
two-pick planner all honour it) and set by yahoo_bridge.build_tracker like
the caps. VALUE_BAND stays 2.0; the two engine.prefer lines stand.

Replayed: room 10804278 pick 14 -> Achane (no QB row; the room took Allen),
pick 27 -> Rice (TE row present in round 3, loses on value; the room took
McBride), pick 34 -> Rice; room 10806035 pick 12 -> Achane. Test in
tests/test_position_max.py. Bridge35 restarts on this commit once room
10807800 closes; this is the engine for the league draft.

## 2026-09-05 (68) -- the Keefamania draft (league 49649, seat 2 of 10, 7:00 PM PT)

Engine: commit bc1bb02 on bridge35 (deadline-horizon stage 1 #64, bench
ties on ceiling over the wire, no QB2 #65, prefer Chase>Nacua and
Javonte>Love #66, QB from round 4 and TE from round 3 #67). Entered the
room at 18:41 through the Draft Central "Launch Draft Application" anchor
(target window enternewdraft_49649_3; a first click from a tab named
fandraft opened an invisible popup, renaming the tab to the target fixed
it). Fingerprint identical to the mock rooms; five of ten managers away.

Picks: 2 Gibbs (RB 149.5 vs WR 120.5; team 7 passed on both backs at 1),
19 London (flat turn, floor 54 vs 48 over Brown), 22 A.J. Brown (WR 60.6
vs RB 54.1), 39 Etienne (Allen led on value 52.9 vs 47.0 from pick 31 and
went at 34), 42 Skattebo (FLEX 33.1 vs QB 14.7), 59 Daniels (Hurts at 58),
62 LaPorta, 79 Dowdle, 82 Warren, 99 Dobbins, 102 Michael Wilson, 119
Pittman, 122 Golden, 139 Steelers, 142 Loop. 15 of 15 by the driver,
action path, latency median 380 ms after the re-inject.

Incidents:
1. The room page reloaded on its own at about 19:35 (between picks 85 and
   86), taking the injected driver with it. The user noticed first ("what
   happened resume the engine"); re-injected at 19:36:15, no pick was due
   in the gap (ours were 82 and 99). A stall watchdog on the plan stream
   (40 s) was added for the rest of the draft. The driver's pick records
   for picks 2-82 were lost with the page, so mock_scrutiny attributes
   those nine to Yahoo autopick; the plan stream at each on-clock moment
   shows the driver took the plan leader every time. Fix owed: persist the
   records (localStorage) and have the trail mark store-only picks as
   "driver, records lost" when the plan log agrees.
2. Pick 102, Michael Wilson: ten bench rows inside the 2-point band, all
   worth 0-2 points of insurance, and the scarcity tiebreak (50% vs 75%)
   ran before the ceiling. On a band that flat scarcity is noise; the
   ceiling over the wire should decide first when every row in the band is
   under a few points. Owed as a bench-rule change after the season starts.

Survival scorecard (shown vs observed): 0-30% 17->2, 30-50% 39->41,
50-70% 61->70, 70-90% 81->89, 90-100% 95->96. A five-autopick room is
more predictable than the sim assumes in the middle.


## 2026-09-09 (69) -- a trade is read in slots, one currency per side

The gate-1 counterparty test (`their_delta >= 0`, in my point projections)
is retired. Measured today: it surfaces packages worth +0.6 a season to the
other manager, which nobody accepts, and the only thing that passed it was a
dead-weight sweetener. The market-mode replacement tried in its place (he
says yes at >= 110% FantasyCalc gain) is roster-blind: it recommended Caleb
Williams + Derrick Henry for Amon-Ra St. Brown to a manager who has Jalen
Hurts and would never start Caleb -- 113% as counted, 80% on the players he
could actually use. Caleb starts for one team in the league, by 4.4 points.

The user's model, adopted: a manager reads an offer in slots. Each received
player is a starter upgrade, usable depth (best backup at his position AND
better than the wire), or dead weight -- nothing, whatever the market says.
The counterparty is modelled on perception, in two tests that must BOTH
pass. Test 1: a player I send is a POSITIONAL rank upgrade -- he beats the
worst incumbent starter at his own position on overall ECR, flex-starters at
that position included. Positional and label-free: a slot name (RB2, FLEX)
is an artefact of fill order and is never compared across the trade, but
"their RB got better" is a fact about the player and survives Monangai
sliding to the flex label. Test 2: the FantasyCalc value of his starters
after the trade, backfill included, is not below before -- a roster-state
test, so dead weight and the body he must drop never enter it. Net rank over
all his starters is printed as a flag, never gated: it is the
rankings-reader's view, and it disagrees with Test 1 exactly where the
expert board and the trade market disagree (Javonte -> Wilson: positional
upgrade, net -13, market +1,086). The ledger decides which view this
league's managers hold. Three earlier drafts of Test 1 -- slot-label,
whole-set, net -- each failed on a case the user named; the whole-set
version rejected Javonte -> Wilson by treating an RB and a WR as
interchangeable seats. My side stays on points:
the joint re-solve and depth_risk. The per-source range is REPORTED -- mean
and range in pts/wk on every row -- and is NOT a gate. User's words: "that
last gate is my discretionary decision to reject or approve, you just tell
me the mean and the range I'm getting on points/wk." The earlier -5 veto
hid Henry + Fannin -> McMillan + Smith, a row his side accepts and the blend
prices at +1.07/wk with range -1.2 to +2.9; that row now appears with those
numbers on it. The market ceiling stays advisory.

Also recorded, because it will be forgotten otherwise: the surplus from
moving ONE player is a property of the two players around him, not of him.
Bijan, Henry and Javonte to ayatollahabdullah all score +7.2, because in every
case the same body (Deebo, 151.7) fills the vacated flex and the same starter
(Monangai, 144.5) loses his seat; the traded player cancels out of
gain - cost. And it is one-shot: after the first RB moves, the next scores
-5.5.

Plan: docs/plans/2026-09-09-slot-based-trades-plan.md.

Built 2026-09-09/10, steps 1-7: position-aware backfill a043fd2;
classify() adba7b7; rank_panel() e339933; accepts() 3a8adbe;
verdict(mode=) and Deal.acceptance 9f743c2; tradeable() chips 39f4639;
the radar bffc1d5, which flipped MODE to slots. 1,089 tests. Three live
checks caught what fixtures could not: a wire DEF credited to a 2-for-1
as backfill (D3; K/DEF now excluded from backfill); the FantasyPros
`position=OP` board read as the one-QB overall list when it is the
SUPERFLEX board (Caleb Williams at overall 8 -- the board is now chosen
from the league shape and every row says which); and a DEF and a K at the
top of the chip list (tradeable() skips them). The Henry + Fannin package
now prints as an OFFER at mean +1.07/wk, range -1.20 to +2.94, his side
accepting on two UPGRADEs with the rankings-reader flag at -42; the
decision is the user's, as specified. Step 8, the review, follows.

Step 8 review (2026-09-10), three defects fixed. (1) The range was on the
wrong scale: `per_source` is a SEASON total and `ros` is prorated, so
every per-source world carried the package at `last_week/weeks_left` times
its size inside a prorated roster -- invisible at week 1 (factor 1.0),
2.1x by week 10. Per-source values are now put on the row's own basis by
`ros / ros_season`, and a source counts only when every player in the
package carries it. Measured at week 6: range -0.42 to +2.93 around a
+1.33 mean, where the unfixed code bracketed a different quantity than
the mean beside it. (2) An UNRANKED incumbent (300) made the Test 1 floor
300, so any ranked body I send was an "upgrade" over him -- and it was
live on the mirror fallback, where the file is keyed by name alone and
Justin Jefferson the linebacker overwrote the receiver. Unranked
incumbents now stay out of the floor; a seat with none ranked is FILLER
and says so; `ecr.fetch` skips IDP rows. (3) DEPTH_LOST was judged against
the wire AFTER the fill had claimed its best body; a departing backup the
roster could have replaced any Tuesday read as depth lost. The given side
now uses the pre-fill wire. Also: the rankings-reader flag needs a
half-point (mirror ranks are fractional; -0.3 printed "worse by 0"), and
a rejection on both tests names both. 1,097 tests.

UAT 2026-09-10 (Omnibeta, live). The engine searched 58,240 packages
where I receive a WR (34 s); 788 passed his two tests and my lineup; the
top rows by my mean were Henry + Harvey -> Wilson + Flowers
(ayatollahabdullah, +2.82/wk, range +1.52 to +4.75, flag -67) and
Henry -> Evans + London (DihtrickCohones, +2.22/wk, +1.17 to +3.11,
flag -31). Walked five packages check by check; every number traced to a
player and no test passed for a reason other than its own. Findings:
Test 2 moved under 2% on all five (a floor, not a discriminator); the
rankings-reader flag is what separates a plausible yes from a laugh; the
depth advisory is count-only (Kaelon Black at 59 ROS counts as RB cover).
Two design questions closed: D2 (the 2-for-1 receiver must drop someone)
moves no number we compute -- every his-side test reads his starters --
and is retired; D3 (backfill credited for an available-today upgrade) was
measured at 0 of 2,514 positive 2-for-1s on the live wire and stays a
named artefact. One defect: the radar recommended Henry + Warren for
Egbuka + A.J. Brown with Brown Out -- the trade path never read
injury_status and the player file was a day old. Fixed as fence 7 in the
plan: three-hour player file in season, `marginal.injury_discount()` on
every roster and the wire before pricing, and an INJURED line per piece.
The same package re-prices at +0.31/wk and his side refuses on market.
Also found and fixed on the way: `defense.points_allowed()` handed
Sleeper scoring keys to polars as column names and took `build_context`
down the first week real stats landed (110a75a).

## 2026-09-16 (70) -- the scheduler never ran four of its five jobs; end-to-end review

An end-to-end review of ingestion, analysis and automation (asked for the
day the Yahoo API went live) found the automation running at about a
fifth of its design. GitHub fires this repo's crons late: over all 38
scheduled `weekly` runs since 08-28 the lag from the cron slot was median
128 minutes, worst 357 (public API, `actions/workflows/weekly.yml/runs`).
The dispatcher gated each job on a two-hour Pacific wall-clock window, so
of 38 green runs exactly three did anything -- the Tuesday waiver briefs,
whose 23:00-UTC cron happened to land 49-66 minutes late inside a
three-hour window. The Monday planner (0 of 6 Mondays), the daily
healthcheck (0 of 20 days), the Friday scout and the Sunday backstop
never ran on schedule. Consequences: state/week_plan.json stayed on week
1 from 08-31, gate_hours.json on 09-02, the 15-minute gate ticked against
week-1 kickoffs through all of week 2, and the whole delivery record is
seven issues. The `notify` workflow could not see it: nothing failed.

Decision: the rule is "not yet run this period, and past its start", not
"inside a window". weekly.yml fires hourly; `jobs.SCHEDULE` runs each job
on the first tick after its start time on its day and records the run
per period (date for the healthcheck, ISO week otherwise) before the job
runs, so a crashing job is not retried hourly. A deadline exists only
where a late run is worse than none: waivers 18:45 (bids close 19:00),
Sunday backstop 09:45 (the early slate). Tuesday is the planner's
catch-up day. `gate.run_gate(live_week=)` replans when the committed plan
is for another week, and the cheap guard (`scripts/gate_guard.py`) also
ticks on a missing or six-day-old plan, so a dead planner can no longer
keep the gate asleep. Also: `.githooks/pre-commit` called `python`, which
Git Bash on this host does not have, so every `brief:` commit from the
local scheduled jobs aborted silently from 09-01; the hook now prefers
the venv.

The rest of the review, in the order it will be built: Keefamania has no
in-season coverage at all (context.py refuses non-Sleeper; the API now
carries everything build_context needs) -- next; `injuries.py`, the code
behind every [ACT NOW] alert, has no tests; the nflverse schedule is
cached once and never refreshed (December flex moves kickoffs); the Vegas
snapshot is a manual weekly chore; the committed kv.json carries 160 KB
of source caches; the ledger (season-manager v2 layer 4) is unbuilt, and
it is the only thing that will ever grade any of this.

## 2026-09-16 (71) -- Keefamania gets the whole manager: one seam, seven reads

`draftkit.briefs.build_context` now takes a `source` for the seven reads
that know which site hosts the league (league, rosters, users, identity,
the platform's injury designations, matchups, transactions); everything
else it does is NFL-wide and unchanged. `SleeperSource` wraps the old
calls, `manager/yahoo_context.YahooSource` answers the same seven from
the Yahoo API in Sleeper's shapes, and `manager.context` dispatches on
`platform`. No module downstream branches. Players resolve to Sleeper
ids the way manager.yahoo does (id map, then name within position; a
DEF by team code, which is its Sleeper id).

Two defects the first Keefamania dry run exposed, both fixed before
anything shipped. K and DEF projected 0.0 because the yaml scoring block
is offense-only -- the league's scoring now comes from Yahoo's own
`stat_modifiers` mapped onto Sleeper keys, the yaml fills gaps, and a
disagreement is reported (none today). And both IR stashes were reported
as an invalid roster: the IR-eligible statuses were derived as the two
Sleeper flags OR ("Out",), which never contained IR itself -- latent on
Omnibeta, whose reserve slot has been empty. `reserve_statuses()` starts
from IR/PUP/COV/NA and a platform may pass its own list. Rolling-list
leagues no longer read FAAB bids: claim priority and the waiver order
take their place (`ctx["faab"]`).

Not yet done, and needed before Keefamania is actually scheduled: the
manager's state (store, week plan, gate hours, delivery bookkeeping) is
one directory shared by every league, so a second league would collide
with the first on every key; and the Yahoo refresh token lives only on
the local machine, so Actions cannot yet call the API. Both done the
same day: `manager.context.state_dir()` keeps the default league at
`state/` (no migration) and gives every other league `state/<league>/`
(store, week plan, gate hours, delivery bookkeeping); the guard reads
every league directory; both workflows run every league per tick; the
refresh token CAN ride as a repository secret (`YAHOO_REFRESH_TOKEN`,
bootstrapped into the token file by `yahoo_api._load`) -- but the user
declined to paste secrets into GitHub, and the assistant does not enter
credentials anywhere, so that path is optional and unused. The path in
force instead: the machine that signed in does the reading.
`python -m manager --league keefamania yahoo-sync` (hourly at :50 from
Task Scheduler, `scripts/YAHOO SYNC.bat`) fetches the seven resources
YahooSource reads and commits each payload to `state/keefamania/yahoo/`;
on Actions `yahoo_api.get` finds no credentials and answers from those
files, and YahooSource notes their age in every brief (a warning past
six hours). Same pattern as the committed Vegas snapshot, for the same
reason: no key ever leaves this machine. Verified: with the credentials
removed from the environment the scout renders from the synced files.

Superseded the same evening: the user prefers every schedule on GitHub.
The GitHub CLI was installed and `scripts/GITHUB SECRETS.bat` set the
five repository secrets from the local .env and token file through
`gh secret set` (values never displayed; the owner did the `gh auth
login -w`). A dispatched gate run replanned both leagues (issues #8, #9)
and a dispatched healthcheck built Keefamania's context on Actions
without a Yahoo failure (issues #10, #11). All six local Task Scheduler
jobs are DISABLED, not deleted: the two syncs (now redundant), the ADP
diff (a draft-time tool) and the three legacy season briefs (the Issues
carry everything they produced). The synced-file path stays in the code
as the no-credentials fallback and is what a fresh clone without
secrets would use.

## 2026-09-16 (72) -- the ledger: every recommendation written down, then graded

Season-manager v2, layer 4, built last because everything above it had to
exist first and needed most because nothing above it had ever been
graded. `manager/ledger.py`. Emission is one call inside each brief and
records what the brief already computed: the lineup as recommended with
its projections and the whole pool it was chosen from; the scout's
totals, margin and win probability; the top waiver adds with class, rank
and the drop each was paired with; every trade package the radar priced,
sent or not, with the mean, the range and the acceptance verdict. Rows
are JSON lines under the league's state directory, one file per week,
each carrying the provenance stamp. A dry run emits nothing.

One pre-registered ruler per kind, and the season scoreboard is the only
place they are summed: lineup = chosen points over the best lineup the
roster could have fielded in hindsight (and the bench points left
behind); scout = margin error and the Brier score of the win probability;
waiver add = the add's points that week beside the suggested drop's;
trade offer = the pieces' realised points each week, given against
received, a series the slot model is judged on at season's end.
Actuals are Sleeper's weekly stat lines scored in the league's own
settings (the Yahoo league's from its stat_modifiers), so both leagues
grade on one basis. The Tuesday `ledger` job grades the week just
completed and delivers the scoreboard; `python -m manager --module
ledger --week N` grades any week by hand.

What it will settle, in order of how soon: whether the lineup optimiser
beats the lineup the user would have set (weeks); whether the scout's
win probabilities are calibrated (a couple of months); whether the
waiver ranks pick players who outscore the drops (a couple of months);
and the DECISIONS #23 source gate and the slot-based trade model
(#69), which need the season. Nothing in it is tuned to look good: the
rulers were fixed before the first row was written.

## 2026-09-17 (73) -- two conventions, four silent joins, and a warning nobody saw

THE BRIEFS ARE REWRITTEN FOR A PHONE (see the commits of 09-16/17). The
user's verdict on the first production samples was that they were
unreadable and not actionable: "if i can see the same basic information in
the league app, i dont need it, i need things that re actioanble ... mainly
sit/start, bench drop/waivers, and injuries notification/changes needed,
and league deadlines, and getting this info as quick as its available."

So `manager/phone.py` renders everything delivered, from a structured
summary each builder stashes on `ctx["_summary"]`; the long form still goes
to `reports/manager/*.md`. Nothing to do means nothing sent. The scout is
computed and graded but never delivered, the daily healthcheck speaks only
when the week's plan is missing, and the injury sweep moved from twice a day
to every hourly tick because a designation change is the one thing that
cannot wait. Each action carries a rationale: both projections and the one
fact that separates them for a swap; last week's usage, the rest-of-season
points against the drop's, the experts' rank and the bid logic for a claim.

THEN THE USER ASKED WHO TO START, AND THE ANSWER WAS BUILT ON A DAY-OLD
ROSTER. Four defects, all of the same shape -- two data conventions that
never met, and nobody told:

1. TEAM CODES. The schedule carries draftkit codes (SFO, NOS, GBP, KCC,
   TBB, NEP, LVR, JAC); roster rows carry Sleeper codes (SF, NO, GB, KC,
   TB, NE, LV, JAX). `manager.games.week_games` emitted the former and
   every caller intersected it with the latter, so for eight franchises the
   intersection was EMPTY: no inactives check was ever scheduled for them
   and they never appeared in a lock time. Measured on the live week-2
   plans: three San Francisco players in Omnibeta (including the kicker and
   the defence) and five players in Keefamania had no slate check at all.
   `manager.vegas` hit this exact bug on 09-08 and fixed it locally, which
   is why the map existed; it now lives in `draftkit.seasondata`
   (`SLEEPER_CODE`, `to_sleeper`, `to_draftkit`) and the conversion happens
   at the seam the schedule enters through. `defense.schedule_strength` had
   the same bug in the other direction -- it filtered the schedule with a
   roster code, so the trade radar reported "bye-heavy or unscheduled" for
   a quarter of the league.

2. PLAYER NAMES. Sleeper's `position` is the DEPTH-CHART slot;
   `fantasy_positions` is what the player is eligible at. Three separate
   inline joins (consensus/espn, fantasypros, yahoo_context) matched on
   `position`, so a source calling Travis Hunter a WR (he is `DB` /
   fantasy `WR`) matched nothing -- he was the largest unmatched row in the
   ESPN feed -- and every fullback went with him. The same joins dropped
   any name held by more than one player, so three Kyle Williamses (two
   retired, no team) hid the live New England receiver. One shared
   `draftkit.ids.NameIndex` now does it: eligibility first, then the team
   the feed names, then live players over retired namesakes, and a genuine
   tie between two live players is still DROPPED, not guessed -- a wrong
   match does not surface as a missing player, it surfaces as a lineup
   change nobody ordered. ESPN unmatched rows 9 -> 2, ambiguous 1 -> 0,
   consensus population 646 -> 650.
   LEFT UNFIXED AND MEASURED: Riley Nowakowski (Sleeper TE, ESPN RB) and
   Matthew Hibner (absent from Sleeper entirely). Accepting a unique
   name+team across disagreeing positions would catch the first, and the
   two players it would buy are worth less than the guard it would spend.

3. THE STALE WARNING WAS INVISIBLE. Without Yahoo credentials loaded,
   `yahoo_api.get` silently serves whatever the last local sync committed.
   That is the right degrade for Actions, but the age warning was a log
   line and a report footer, and the report footer is exactly what the
   phone rendering drops. A 22-hour-old roster was therefore read as
   current, missing a player the user had added, and the lineup advice was
   built on it. `notes` (provenance, report) and `warnings` (this can make
   the ADVICE wrong) are now separate: a source's warnings ride
   `ctx["data_warnings"]` and `phone` prints them ABOVE the actions.

4. THE CLAMP NOTE BLAMED THE WRONG THING. "N consensus ratios clamped --
   check for a bad name match" sent the reader hunting a join bug. Measured
   across both leagues: all six clamped rows were honest disagreements (an
   injured Tank Dell against a preseason base; wire players on stale season
   numbers), none was a mismatch, and none was on a roster the user owns.
   The note now names the players and says what it actually is.

THE LESSON, AND IT IS THE SAME ONE AS #70: every one of these failed by
returning nothing rather than by raising. An empty set intersection, a
dropped name, a footer nobody reads. The guard against that class is not
more care at the call site, it is a measurement of the join itself -- how
many rows matched, how many did not, and who they were -- which is why the
new tests assert the counts and not just the happy path.

## 2026-09-17 (74) -- the record learns which engine wrote it

`props/engine/` is a vendored copy of the nfl-prop-research skill installed in
Claude chat. It had been edited IN CHAT -- no history, no tests, no review --
while the record it produces is committed to this repo every fifteen minutes a
game is within six hours. Nothing on a row said which build made the call.
`git tag` was empty, there was no version constant, and the only label,
`model_state` from `score_game.py:1109`, is hand-written per market and
currently says `receiving_hier_v1` for a model the registry and the report both
call v2. Two engines' calls would have pooled into one scorecard with no way to
separate them, and no way to notice.

THE IDENTITY IS THE CONTENT. A git tag or commit sha cannot be computed by the
chat container (no git, and the installed skill is not a checkout), Actions
checks out at depth 1 with no tags, and two commits with identical engine trees
are one engine rather than two. `props/engine_version.py` hashes the tree
instead: every file, CRLF folded to LF, paths sorted bytewise, excluding
`resources/credential.env` and build caches. The tag is a label from
`props/engine.lock.json`, attached only when the computed hash agrees with it.

The normalisation is not fussiness. This host checks out CRLF while the index,
Actions and the installed skill are LF, so raw bytes would give one engine
three identities. And the sort key is the ENCODED PATH, not the `Path` object:
`sorted()` over `Path` compares case-folded on Windows, which puts `SKILL.md`
after `scripts/` where git and POSIX put it before. Measured: the two orders
produce different hashes for the same tree. Had that shipped, this laptop and
the runner would have stamped byte-identical code with two hashes and the
scorecard would have refused to pool it -- a failure that looks exactly like a
real model change.

Proof the definition holds, run three ways and reported in one line each: the
CRLF working tree, `git archive HEAD` (the LF blobs Actions sees), and the
INSTALLED skill at
`…/skills-plugin/…/skills/nfl-prop-research` -- different line
endings, plus a credential file the public repo must never hold -- all hash to
`911a3de45e315fb1f5722b14753f5b070196c69b5128018fc16300b39e41e371`, 29 files.

`engine_hash` joins `persist.PREDICTION_KEY`. That is what makes "never pool
two engines" mechanically possible rather than a convention: without it,
re-scoring a game under a new engine REPLACES the old engine's rows -- same
line, same side -- overwriting their `p_model`, `gap` and `tier` and
restamping them with the new version. The old engine's record would vanish and
its survivors would misreport their own provenance. `LINE_KEY` does not gain
it: a book quote is a market fact, so the stamp on an archive row says which
build captured it.

THE 103 EXISTING ROWS WERE BACKFILLED, NOT LEFT NULL. `git diff b4d8a0e HEAD --
props/engine` is empty and the tree object is `9e754537` at every commit since
it was vendored, so every recorded row provably came from this engine and the
hash is derived rather than guessed (`props/tools/backfill_engine_stamp.py`
computes it and refuses a hash on the command line). Leaving them null would
have been worse than incomplete: with `engine_hash` in the key, the next
capture of the same board -- identical lines, same engine -- would not have
deduped against unstamped rows, so week 2 would have held two copies of one
board and the scorecard would have refused to pool two "engines" that are the
same code. Verified after backfilling by rebuilding a scorer-output directory
from the record and re-filing it: 33 -> 33 and 70 -> 70, every row replaced,
and the files byte-identical afterwards.

WHERE THE LOCK CHECK DELIBERATELY DOES NOT LIVE. `props.yml` runs
`pytest props/tests -q` before every capture, so an assertion in that
directory that the engine matches the lock would convert an unreleased engine
edit into a skipped NFL slate. A lost closing line is unrecoverable; a
mislabelled tag is a one-line fix. So `record_run.py` stamps the computed hash
either way, withholds the tag on a mismatch, and warns on stderr; the
lock-match check belongs on pull requests, where a human is waiting, and it
arrives with `props-ci.yml`. The only hard refusal left in the capture path is
a missing `--engine-dir`: with no engine tree there is nothing to stamp, and an
unstamped row cannot later be told apart from another version's.

`notify.yml` now watches `props`. It runs every fifteen minutes and commits the
record, and its failures were silent.

Still to come, in order: one call per player/market per event (the record holds
33 rows for a 32-line board because a line moved between two capture ticks and
`line` is in the key -- correct as history, wrong as a call count); the chat
bootstrap that makes the installed skill a thin loader fetching this repo at a
tag; then the workflow pin, `props-ci.yml` and the release runbook.

## 2026-09-18 (75) -- the engine is pinned, and the gate it does not have yet

Entry 74 gave every record row an engine hash. This pins which engine runs,
adds the other end of the closing-line measurement, and gates props changes on
pull requests -- with one deliberate omission, recorded here so it is a choice
rather than an oversight.

THE PIN. `props/engine.lock.json` on main names a tag and the content hash of
the engine at it. The capture workflow exports the engine from that tag into
RUNNER_TEMP -- not `git checkout <tag> -- props/engine`, which stages it, so
the existing `git add props/record` commit step would have pushed the pinned
engine over whatever main has -- and verifies the hash before scoring. The
glue (guard, record_run, persist, settle, scorecard) stays on main, because
the schedule trigger runs main's workflow file regardless and glue cannot
alter a probability or a tier.

A FETCH FAILURE DOES NOT SKIP A CAPTURE. If the tag cannot be fetched or does
not verify, the run uses main's engine and stamps `engine_source=main-fallback`
onto every row, and a final step fails the job AFTER the record is committed
so notify.yml opens an issue. The two requirements are in tension inside one
step -- a failed step stops the ones after it -- so they are separate steps.
The reasoning is the same as the lock-match check's: a closing line missed is
unrecoverable, and a run that can be identified after the fact is not.

THE OPENING SWEEP. Closing-line value needs two ends. The capture window opens
six hours before a kickoff, by which time the board has absorbed most of the
week's news, so Thursday 22:00-24:00 UTC now records where the week's numbers
started, once per ISO week on the same marker mechanism the Tuesday settle
uses. A test pins the case that matters: the sweep must not swallow the tick
that would otherwise have made the Thursday nighter's decision capture.

THE GATE, AND WHAT IT DELIBERATELY IS NOT. `props-ci.yml` runs on pull
requests touching `props/**`: the props tests, the lock-match check, and --
only when `model.py`, the priors or the calibration change -- a walk-forward
CRPS backtest whose four numbers are printed to the job summary.

It does NOT gate on those numbers. No reference JSON, no tolerance, no
seed-noise study, no `resolve_engine.py`. A tolerance is a claim about how
much CRPS moves between two runs of the SAME model, and answering that needs
a seed sweep and a second engine version to sit against; there is exactly one
released engine.

WHAT THE FIRST CI RUN MEASURED, which removes one of the two obstacles. The
smoke on this very pull request took 38 seconds for the walk-forward and 57
for the whole job, cold cache included -- so runtime was never the reason to
defer, and the CI timeout drops from a guessed 45 minutes to 20. It also
reproduced `methodology.md`'s recorded validation exactly: crps_rec_model
1.0082 against baseline 1.0502, crps_yds_model 13.2764 against 13.9523,
N=1895, versus the documented 1.009/1.050 and 13.27/13.94. The vendored
engine behaves as its own documentation says, which is the first independent
confirmation of that. What remains genuinely unmeasured is the seed-to-seed
spread, and that is the number a tolerance has to be built from. Typing a threshold now would be a number invented rather
than measured, which is the thing CLAUDE.md's "measure before cutting"
forbids, and a gate calibrated by guess either blocks good changes or waves
bad ones through. The smoke prints CRPS so a reviewer sees it move; the gate
arrives with v1.2, when v1.1 is a baseline to compare against.

THE LOCK-MATCH CHECK LIVES IN CI, NOT IN `props/tests/`. props.yml runs that
directory before every capture, so an assertion there that the engine matches
the lock would turn an unreleased engine edit into a skipped NFL slate. It
belongs where a human is waiting.

HYGIENE. `props/record/` joins `state/` as machine-written data and `props/`
joins the code prefixes, with state winning the overlap so the workflow's own
`git add props/record` still passes. The hazard is concrete: `record_run.py`
in `local` mode writes into the checkout, so a hand-run while editing code
sweeps rows into a code commit.

props-v1.1 IS THE WORKED EXAMPLE, and it fixes two real defects rather than
being a ceremonial bump. `backtest.py` used the pandas 2.2 `include_groups`
keyword, which is a TypeError on the 1.5.3 this repo pins -- so the paired
bootstrap, the one tool that compares two engines, crashed under production
dependencies (demonstrated both ways on 1.5.3 before and after the fix). And
`score_game.py` stamped `receiving_hier_v1` onto every row for a model the
registry and the report both call v2: the record was mislabelled at precisely
the field whose stated purpose is "so a later fix can be scoped".

Those two edits moved the engine hash from 911a3de4 to 37b8ec71, which is the
release mechanism demonstrating itself: the tag was withheld the moment the
tree changed, and returned only after the lock was rewritten.

Follow-ups, unchanged from entry 74 and still deliberate: narrowing the hash
scope so a docs-only edit does not split the bucket; per-row `snapshot_type`
(guard marks a whole run `close` when the soonest kickoff is inside the hour,
so an early-afternoon run also stamps the late games -- `calls.last_per` is
written to tolerate exactly that); stamping `commence_time` onto prediction
rows; the root `tests/` suite in CI; and a GitHub ruleset protecting
`props-v*` against a forced tag move.

## 2026-09-18 (76) -- the record can say whether a call was wrong, not yet why

A scorecard that prints 11-14 has told you something is wrong and nothing
about what. The stated purpose of capturing at all is to review calls and
improve the model, and the record as it stood could not support the second
half: grading joined an outcome to a probability and kept neither the usage
that produced the outcome nor the game it happened in. Three gaps, all closed
with data already in hand, none of them a new fetch.

**Lead time.** Prediction rows carried `logged_at_utc` and nothing about the
game's clock, so "the model is stale" and "the model is wrong" were the same
column. The line archive carries `commence_time` and the shadow log does not,
so `record_run` joins them at the one moment both files are open and stamps
`commence_time` and `minutes_to_kickoff`. A row whose event the archive never
saw gets neither field rather than a guess -- a wrong lead time is worse than
a missing one, because a missing one is not averaged. This was listed as a
deferred follow-up in (75); it moved up because it is an input to the review,
not a refinement of it.

**Why it missed.** Settled rows now carry `miss` (actual minus `model_mean`,
signed, so a systematic bias reads as a column of same-signed numbers rather
than as a feeling), the player's actual role (`targets`, `carries`,
`target_share`, `air_yards_share`, `wopr`) and the game around it
(`opponent`, `team_points`, `opp_points`, `game_total`). These separate the
two failures that need different fixes: a role the model priced wrong, and a
game script nothing could have priced. The usage columns are already in the
weekly stats file settle downloads; the scores come through `guard.load_games`,
which shares the schedule cache the capture path keeps. **A diagnostic never
gates a settle** -- an unreadable schedule prints one line to stderr, costs the
four context columns and grades the week anyway. Settle runs on Tuesday
against a record that is already written; losing the grades to a failed
schedule fetch would be trading the thing that matters for the thing that
decorates it.

**What the lineup knew.** The ledger's lineup row recorded the starters, the
pool and every projection, which answers "was there a better lineup". It could
not answer the question that actually follows a bad Sunday -- did the
optimiser start someone it had reason to doubt -- because the injury
designations live in the store and move every hour, and the if-inactive table
was written to one key per week and overwritten each run. Both now ride on the
row: `status` (only the non-empty designations; a blank status is a real
answer, so absence from the map means the platform reported him healthy at
decision time) and `contingency`.

Not done, and still listed: narrowing the engine hash scope, per-row
`snapshot_type`, and the CRPS tolerance gate, all of which wait on a second
released engine or on evidence that the current scope is costing something.
Nothing here changes a probability, a tier or a decision; it changes only what
is written down beside them.

## 2026-09-18 (77) -- one eligibility test, and what the calibration table is not

Three of six directives from the user's props review. The other three (one
simulation pipeline for live and backtest, the frozen weeks 2-4 holdout, and
by-market calibration in the scorecard) are separate work; this is the part
that changes what the scorer CLAIMS, and it wanted to land on its own so a
later bisect over the holdout has something legible to land on.

**Eligibility was three functions that disagreed.** `score_game.py` answered
"is this a play" three ways: `clears_edge_rule_if_validated` (gap and ER from
the posted price), `is_play` on the betting card, and the ladder's ER-max
pick. The card's version -- the one the report showed the reader, as "N of M
posted props are at a line we'd play" -- derived its threshold from
`P_NEEDED = (1 + min_er) / (1 + 100/110)`, which **assumes every prop is
priced at -110**. Props routinely are not. At -140 the break-even win
probability is about 4.5 points higher, so the card counted lines as playable
that the edge rule in the same run rejected, and the real price was sitting
unused in the same DataFrame. All three now call `scripts/eligibility.py`.

**Measured, not predicted**, on a live MIA@SF week-2 board (Sleeper prices,
24 yardage/reception lines): the old price-blind rule called **17 of 24**
playable; the price-aware rule calls **2**. Five of the fifteen it now
rejects have NEGATIVE expected return at the posted price — Caleb Douglas
Over 2.5 receptions at -192 is ER -0.094, Deebo Samuel Under 3.5 at -172 is
-0.089 — and the old card presented every one of them as "a line we'd play".
The rest are rejected by the wide-gap rule, which was already the tier
policy but had never been enforced where the edge was computed.

`model_state` was the same class of problem one level down. It was assigned by
matching market-name strings (which is how it once said `receiving_hier_v1`
for a v2 model) and it **gated nothing**: every row was `decision = "PASS"`
and the card went on calling the prop a play beside the MODEL_UNVALIDATED
label. A status that changes no outcome is a comment. It is now one of the
reasons a prop can be refused, which -- since `VALIDATED_MARKETS` is empty --
means nothing is currently eligible. That is the honest reading of the
evidence and it matches what the report's own preamble already said.

The verdict carries `eligible` (enforced) and `priced` (the edge rule with the
status gate suspended), because the record's long-standing
`clears_edge_rule_if_validated` column has to keep meaning what it says, and
because a prospective record of "what we would have bet if we trusted it" is
the thing that eventually decides whether to trust it.

`_missing()` fails closed on NaN. Every comparison against NaN is False, so a
NaN expected return would have passed `er < min_er` and been reported as
clearing the rule -- silently, and in the direction of placing a bet. A NaN
`er` is the one recoverable case: it is an optimisation the caller passes so
the two arithmetic paths cannot drift, so it is recomputed from price and
p_win, which are themselves checked first.

**The 2025 calibration table is not calibration against a sportsbook.** It is
built by placing lines at fixed offsets from the model's OWN median (+/- 0.5
to 3.5 receptions, +/- 5 to 30 yards) over every player-week. Two consequences
the engine was not stating:

  - Each of the 1,895 player-weeks is reused at 8-10 offsets, so a bucket
    reading `n=1823` does not rest on 1,823 independent games. The `n` column
    overstates the evidence by roughly an order of magnitude.
  - A real call only happens where the model and the book DISAGREE. The table
    covers every player-week symmetrically, so the selection -- which is the
    entire mechanism by which betting either works or does not -- is absent.

The table is kept: distributional self-consistency is worth knowing, and the
backtest comment shows the author had already avoided the narrower
circularity of using model quantiles. What is removed is the claim built on
it. `score_game.py` said "Validated: receptions and receiving yards"; the bet
card carried a column headed **Backtest**, described as "realized hit rate in
the 2025 walk-forward test for calls in this probability bucket", sitting
beside the Kelly stake. That column is now **Self-check** and says what it is.
`methodology.md`, `score_week.py` and `SKILL.md` carried the same claim and
now carry the same correction. Validated against posted lines: nothing.

**Parlay pricing is gated off.** `ENABLE_PARLAYS = False`. The simulation does
induce real within-team correlation -- one team-volume draw, multinomial split
-- which is exactly why a parlay number built from it reads as authoritative.
Nothing has ever compared the simulated joint distribution against realised
joint outcomes; the backtest scores each market marginally and never looks at
pairs. A correlation factor wrong in the second decimal turns a +450 fair
price into a losing bet, and the marginal CRPS that HAS been measured cannot
detect it. Singles keep being recorded prospectively. Joint pricing waits on
its own holdout, per the user's instruction to validate joint outcomes
separately first.

Found while gating it: the confidence-tier log lived INSIDE `if not
PARLAY.empty:`, so a slate with no parlay candidates printed no tiers either.
Turning parlays off would have made that permanent. They are independent
outputs and are now logged independently.

Not in this entry, and still owed: the shared simulation pipeline (the
backtest builds its own independent per-player draws via `draw_block` and
never calls `simulate_team_game`, so the CRPS in CI does not measure the
pipeline that makes the calls), the frozen holdout over weeks 2-4, and
by-market calibration and returns in the scorecard.

## 2026-09-21 (78) -- the expected-points start/sit model does not beat consensus

The user proposed a start/sit framework: project opportunity from the implied
total and spread, value each touch by field zone, apply a capped efficiency
adjustment, use touchdown share as a variance proxy, and log decisions against
consensus. Built as `manager/xfp.py`, evaluated by `scripts/xfp_eval.py`, report
in `reports/xfp_eval.md`. Research only: nothing in the live manager calls it.

**Method.** Touch values and the volume regression are calibrated on the prior
season only. The framework's open knobs -- the prior's weight, a last-4-weeks
window versus season-to-date, the efficiency step -- were tuned on a 2025
walk-forward (weeks 2-18, each predicted from earlier data only, N = 2,674
player-games), then frozen and tested on 2026 week 2, predicted from 2025 and
week 1 alone. Population: RB/WR/TE who played and whom Sleeper projected at 5+.

**Result: consensus wins, and not narrowly.**

| | model | Sleeper weekly | season-rate consensus (verified pre-game) |
| --- | --- | --- | --- |
| 2026 wk2 MAE | 5.43 | 5.07 | 5.09 |
| 2026 wk2 start/sit pairwise | 64.1% | 69.1% | 65.4% |
| 2025 MAE | 5.49 | 5.38 | -- |

On 2025 the gap is established: MAE +0.10, 95% CI (+0.02, +0.18), game-
clustered. On week 2 alone it is +0.36 with a CI of (-0.10, +0.79) -- one week
cannot establish it, but it points the same way. When the model and Sleeper
order a pair differently, the model is right 43% of the time on 2025 and 37% on
week 2. Its overrides lose.

The conclusion does not rest on the unverifiable baseline. Sleeper's weekly
`updated_at` is stamped at serve time, so its numbers cannot be proven pre-
kickoff; the season-rate consensus committed Wed 2026-09-16 17:52 PT can, and it
also beats the model. And the model was handed an advantage it still could not
use: players ruled out were excluded rather than scored as its misses, because
it has no injury feed.

**Why, in one line:** consensus carries injury news, depth-chart moves and
coaching reports -- the framework's own "manual override" step, which it names
as where most of the edge is, and which a backtest by construction cannot run.

**What the build did settle, and these are worth keeping:**

- *The 1.5-point coin-flip rule is real.* Pairs whose projected gap is under
  1.5 points are ordered correctly 52-56% of the time by the model AND by
  Sleeper -- chance, for both. `lineup_opt.COINFLIP = 1.5` is measured now, not
  assumed.
- *Season-to-date beats last-4-weeks* at every one of the six (k, efficiency)
  settings tried. The framework's "lean on the last 3 to 4 weeks" loses.
- *The touchdown-share variance proxy does not work.* Spearman against relative
  miss is -0.005 on 2025 and -0.11 on week 2; the claim was positive.
- *Touch values, calibrated* (full PPR, 2025): outside-10 carry 0.51, 6-10 carry
  0.86 (the framework said ~1.2), inside-5 2.33, targets RB 1.56 / WR 1.70 /
  TE 1.80.
- *The efficiency step* helped at every setting but by ~0.01 MAE, well inside
  noise.

Decision: consensus stays the projection source. The model is not wired into
the lineup path. It remains as research, and the one lever plausibly worth
testing before revisiting is the injury feed -- vacated opportunity when a
teammate is ruled out -- since that is the information consensus has and it
does not.

## 2026-09-21 (79) -- anytime_td_v1 replaces v0; the case is calibration, and it is now established

The user specified a five-layer touchdown model built around the touchdown
event, and set the build order: team TD backtest, allocation backtest, sim,
pricing. Layers 1 and 2 are done and ship as anytime_td_v1 (PROTOTYPE). Layer
3 (the joint sim, for co-scoring) is next; parlays stay gated until it passes.

**Layer 1, frozen.** Offensive touchdowns ~ Binomial(10), mean = implied
points x league offensive TDs per point x (implied / mean)^0.25, D/ST a flat
0.144 a game. Tuned on 2022-23 and scored AS-IS on 2024-25 and 2016-19; every
step clears zero in both eras. The framework asked for a negative binomial on
the premise of overdispersion; touchdown counts are UNDERdispersed (variance
~0.76 of the mean), which a negative binomial cannot represent. n is a
dispersion parameter, not a possession count. Team-specific TDs-per-point was
worth nothing once shrunk.

**Layer 2.** Five channels on raw opportunity counts, blended toward last
season's role; a slot prior (x0.4) for players with no history; an absent
player's share reallocated across the active roster. Given the team's
touchdowns, better than the engine by -0.0029 (-0.0052, -0.0006).

**End to end vs the anytime_td_v0 structure: -0.0034 (-0.0056, -0.0012).**
The previous configuration was not established (-0.0021, CI to +0.0000); the
scaled slot prior took it across. Split: layer 1 alone -0.0004, allocation
-0.0030. The case the user made for the merge is calibration, and the mass
diagnostic shows its mechanism directly: active players score 0.997 of their
team's offensive touchdowns; v0 gives them 0.932 because an absent or
departed player's share is never reassigned; v1 gives them 0.990. v0's mean
predicted scoring rate is 0.135 against 0.148 actual, ~3 points low in the
0.2-0.3 band where most lines sit -- the DET@BUF pattern. v1 predicts 0.145.

**Five things tested and dropped, each against the simpler version:** the
negative binomial; team-specific TDs-per-point; gamma applied to the total
(D/ST is flat, so it bent the low end); expected-touchdown weighting of
opportunities (+0.0026, worse -- the channels already carry the yard line);
a Beta-distributed share (-0.0000, no effect).

**Four harness defects caught before they measured anything:** franchise
codes silently zeroing Oakland/San Diego/St. Louis touchdowns (a 0.042 CRPS
"gain" that was the join); conditioning layer 2 on per-channel counts, which
leaks the answer (QB log loss 0.32 -> 0.08 for that reason alone); movers
counted on their old team in week 1; the active set taken from in-game snaps
instead of the pre-game list. The reconciliation check now stops on missing
touchdowns as well as excess ones.

**One implementation.** scripts/td_v1.py is called by both score_game.py and
the backtest, so the number validated is the number priced. The prior season
is bundled as RAW inputs (build_td_priors.py, through the backtest's own
loader), not finished shares. At release, every non-touchdown output of the
scorer was byte-identical before and after on a live board.

**No fair odds.** v1 is outcome-backtested, not tested against posted lines:
no "take Yes at +X", no expected-value claim, never eligible. The edge test is
log loss vs the no-vig market and CLV on logged TD prices. The td_model column
survives into the settled record so a v0-fallback row is never graded as v1.
Known weak spot, flagged on the first live board: a newly arrived running
quarterback (Malik Willis, 4.6% vs the book's 26%).


## 2026-09-21 (80) -- anytime_td_v1.1: the starter's QB-rush rate; out-of-sample checks; cap and Beta closed

The user reviewed v1 (#79) and raised six items. What was done with each:

**1. The test set had been read three times.** Layer 2 and the end to end had no
as-is check on an unseen era. v1 exactly as shipped in props-v1.4, scored as-is on
2018-19: -0.0058 (-0.0081, -0.0037) end to end vs the v0 structure, all of it
allocation (layer 1 alone +0.0000 there). The established claim is clean. The
harness only loaded the season before the tune window, so a test window that did
not follow tune crashed; it now loads the prior season of every scored season.

**2. The 0.99 cap.** Tuned on 2022-23 from 0.99 to 0.999: worse at every step, at
every QB setting. Raising the cap spreads the extra mass pro rata, i.e. mostly to
high-share players, not to the low bin. The low-bin miss has another cause. Cap
stays 0.99.

**3. The Beta share on the top bins.** Tabled with the rows binned by the fixed-share
prediction so every column is the same players. The Beta squeezes every bin in
proportion: c=20 brings 0.45-0.6 to 0.499 (actual 0.492) only by pulling 0.2-0.45
below actual, and log loss on the rows priced above 0.45 does not move (0.6846 vs
0.6846). It is not a top-bin fix. Not carried into layer 3.

**4. Willis.** Confirmed as the user diagnosed: his qb_rush share was 0.886 and
Miami's qb_rush weight 0.063. The weight is now keyed to the starter: his QB-rush
touchdowns over his teams' offensive touchdowns in his starts over 3 seasons,
shrunk to league by beta team touchdowns. Tuned beta=40 on 2022-23. Test 2024-25:
-0.0009 (-0.0016, -0.0003) end to end vs v1; starting QBs -0.0141 (-0.0214,
-0.0064). Held out, 2016-17 (read for the first time, after the choice): -0.0006
(-0.0010, -0.0002). New-to-team starters are not established (n 67). Willis goes
from 9.5% to 19.8% on current inputs, book 26%. Starting QBs remain low on average
(0.123 vs 0.148); the gain is ranking.

**5. Registry carry-overs.** The one-way market disclosure is restored to the v1
entry and the chat contract. The v0 fallback is now a measured property: the
player card and the sources table say it runs about 1.3 points low.

**6. Build order.** Accepted: layer 3 for structure, with the market-as-prior blend
built in shadow alongside it so its weight can be estimated as the logged-line
record deepens.

At release, every non-touchdown output on MIA@SF 2026 week 2 was byte-identical
to props-v1.4 with the same cached inputs. Lock at props-v1.5.

## 2026-09-21 (81) -- questionable players are priced both ways, never blended

User direction: "No need for discounted share, just provide the results for if
he's playing or if he's out. User will make discretionary decision."

The scorer used to scale a Questionable player's shares by 0.86 (a
normal/limited mixture conditional on playing) and price his teammates as if he
played. Now:

- The main run prices a Questionable player at his NORMAL share, as if he plays.
  No discount.
- For each Questionable player, the scorer re-runs itself with him OUT
  (`--assume-out`): his share is redistributed by the same path an Out player's
  is, and anytime_td_v1 drops him from its active list. The report gains an
  "If a Questionable player is out" section listing every line that moves by a
  point or more, plays vs out, side by side. Neither case is weighted by a guess
  at whether he plays.
- The re-run prices the SAME lines: the main run saves its lines and spread/total
  (`--odds-snapshot`), so the scenario fetches nothing, spends no Odds API
  credits and writes no archive rows. Its outputs go to OUT/scenarios, which
  record_run never reads, so a scenario can never enter the record.
- Captures pass `--no-scenarios`: the record needs one pricing per line.

Verified on MIA@SF 2026 week 2: with no Questionable players the outputs are
byte-identical to props-v1.5; with George Kittle marked Questionable the
section appears (McCaffrey Over 4.5 catches 65% -> 82% if Kittle is out).
Eligibility still treats Questionable as ineligible; nothing is eligible while
every market is unvalidated. Lock at props-v1.6.

## 2026-09-21 (82) -- diagnostics before layer 3: no count effect, a top-share level bias, a QB share squeeze, an Out-path overstatement

The user asked for two checks before the sim and two fixes to PR 36. Code
review ran on everything before pushing; its main catch changed a conclusion.

**Share by team TD count (reports/td_diagnostics.md).** The hypothesis was that
q falls with k for the top-share player (late TDs to backups). It does not:
realised/expected for the top-q player is roughly flat across k (0.86, 0.87,
0.93, 0.93 on 2022-23; 1.00, 0.83, 0.94, 0.93 on 2024-25). A first cut by FINAL
margin showed 0.76 when trailing -- but the player's own touchdowns move the
final margin, so that split manufactures the effect (review finding). Split by
what he cannot move: flat by pre-game spread (0.90-0.93); lower when the
OPPONENT scores 27+ (0.81-0.86, CI below 1 in both eras). So: (a) the top-q
player is over-predicted ~10% at every k and spread -- a level bias consistent
with under-shrunk top shares, which a proportional Beta cannot fix; (b) a real
but modest script signal tied to the opponent's scoring. Consequence for layer
3: shares are drawn once per game, not per touchdown; the script latent links
the opponent's scoring to the channel mix.

**Starting-QB level.** Not the drift the user suspected: the channel weight is
right on 2024-25 (0.0807 predicted vs 0.0810 realised). The miss is the
starter's share WITHIN the QB-rush channel: 0.70 predicted vs 0.88 realised
carry share, 0.71 vs 0.90 even for established starters. Mechanism: a share is
his opportunities over his team's in the games HE played, so a backup who
played only while the starter was out carries a starter-sized share (CIN's
backup 0.958; Willis at GB 0.883). With both active the channel sums past 1
and the 0.99 cap squeezes the starter (Love 0.52). The same flaw applies to any
fill-in at any position. Proposed fix, not yet built: role-conditional shares
(a player's share from games where he held his current depth-chart role).

**Out path spot check (reports/absence_te1.md).** 48 team-seasons, 198 games
where a TE1 (15%+ share) sat. Against the scorer's rule (absent share to the
eligible set, pro rata), RBs get 0.55 and WRs 0.48 of the predicted gain, the
lead back 0.24; other TEs take 9.7x theirs. The Kittle example (McCaffrey Over
4.5 catches 65% -> 82%) is mostly an artefact. Proposed fix: redistribute by
position first, as the TD layer's 'position' mode does.

**Record fixes.** Rows priced while a teammate is Questionable carry
questionable_teammate, kept through record, settle and a scorecard bucket.
And a defect of mine: td_model was never in record_run's PRED_FIELDS, so the
#79 claim that it survives into the settled record was false -- no recorded row
carried it. Fixed, with a test.

**Review fixes.** The scenario re-runs now use only a snapshot written in the
same run, and clear their output file before each re-run.

## 2026-09-21 (83) -- the Out path: an absent player's share goes mostly to his replacement

The v1.6 Questionable section showed swings like McCaffrey Over 4.5 catches
65% -> 82% if Kittle sat, from an Out path that handed an excluded player's
whole share to every priced teammate pro rata. The user asked for a
position-first rule, the cross-position fraction tuned on 2022-23 absence games
and scored as-is on 2024-25.

The data asked a prior question (reports/absence_tune.md): does the share go to
the priced teammates at all? When a player with a 15%+ target share sits,
players who had under 5% of targets go from 0.112 to 0.267; for a 20%+ carry
share, from 0.057 to 0.220. The replacement takes most of it. So the rule has
two parameters: y, the fraction that stays with the priced set, and x, the part
of that spread across all of them (the rest to his position). Goal-line
(inside-10) targets and carries are measured and tuned on their own.

Tuned on 2022-23, scored as-is on 2024-25; test loss vs the shipped x = 1, y = 1
(x 1e-4 squared share, bootstrap over events):
- targets x = 0.2, y = 0.25: -14.9 (-21.5, -9.7)
- carries x = 0, y = 0.25: -96 (-136, -62)
- inside-10 targets x = 0, y = 0: -90 (-121, -62)
- inside-10 carries x = 0, y = 0.25: -375 (-617, -206)

Code review, before pushing, caught two defects in my first version of the
harness and they changed the targets answer. An 'absence' was any week the
player was not active for the team, including weeks before he joined or after
he left -- roster turnover credited to 'replacements' (first cut: 0.127 ->
0.367 and y = 0). And a teammate's share without him was pooled over games the
teammate also missed. Both fixed: absences are weeks on that team's roster but
not active; each teammate is measured only over games he was active in. The
TE1 check (reports/absence_te1.md) was rerun with the same fix: against the old
rule the lead back gets 0.08 of the predicted gain, other TEs 8.6x theirs.

Consequence: the Kittle swing on catches and yards is gone. TD rows still move
through the TD model's own reallocation ('all', validated in the layer-2
backtest); given this finding that setting deserves the same absence check.
Known limit: the replacement himself is still priced off his own small share.

Scorecard: anytime-TD rows are labelled by td_model; rows recorded before
td_model reached the record are 'model unknown', never v1. The calibration and
tier tables use v1 anytime rows only; v0 and unknown rows appear only in the
By-market split.

## 2026-09-21 (84) -- the starter's QB-rush share fixed at 0.92; role-conditional shares null; the opponent-points effect is channel mix

The user set the order: role-conditional shares first, gated on the top bins;
then the opponent-points mix split, which feeds layer 3.

**Role-conditional shares: null.** A player's share taken only from past games
in his current pre-game depth-chart role, four variants (off, exact slot, tier,
QBs only), tuned 2022-23, scored 2024-25 (reports/td_role_tuning.md). Best (QB
only) -0.0003 on test, not established; starting QBs 0.117 -> 0.120 against
0.152. Weekly depth charts do not mark fill-in starts -- Cincinnati's backup,
whose starter-sized share started the diagnosis, goes only 0.958 -> 0.857. Not
shipped; the code was not merged.

**The direct fix: the starter's share within qb_rush fixed.** The active QB
highest on the pre-game depth chart gets a tuned share of the QB-rush channel;
others are scaled to fit under the cap. Tuned 0.92 on 2022-23 (-0.0019 end to
end, established; starting QBs -0.0108). Scored as-is: 2024-25 -0.0004 and
2016-19 -0.0004, neither established; starting-QB level 0.123 -> 0.158 vs 0.148
and 0.092 -> 0.112 vs 0.117. The gate held: the 0.45-0.6 and 0.6+ bins are
unchanged in both eras, so no per-rank calibration is triggered. The lowest bin
slips ~0.003. Shipped on the calibration case, like v1, with the registry
stating the gain is not established out of sample. Live on MIA@SF week 2:
Purdy 13.0% -> 21.4% and Willis 9.9% -> 19.0% (books 27% and 26%); nothing
else moves.

**Opponent points (reports/td_diagnostics.md).** The user's hypothesis holds in
both eras: when the opponent scores 27+, rushing TDs fall from 0.34-0.38 of a
team's offensive TDs to 0.26 and red-zone passing TDs rise from 0.39 to 0.46,
while the top-share player's share WITHIN the rushing channels stays at 1.06 and
0.98. His per-TD share drops (0.86, 0.81) because the mix moved. For layer 3:
condition each team's channel mix on the other team's simulated count; draw
shares once per game.

**Where the flat ~10% top-share bias lives.** The top-q player's share within
the PASSING channels is 0.43-0.83 of expected in every opponent bucket, while
his rushing channels sit near 1. The over-prediction of stars is in their
receiving-TD share -- the place for a calibration or a source fix, now that it
has a location.

Code review before pushing: qb_beta (40) had been tuned while the starter's
within-channel share came from history, then qb_share tuned with qb_beta held
fixed -- two parameters on the same product. Re-tuned jointly (qb_beta 20/40/80
x share history/0.85/0.88/0.92/0.95): 0.92 with 40 is still best. And the
diagnostic's QB columns are now labelled from the configs, not hard-coded versions.

Lock at props-v1.9.

## 2026-09-21 (85) -- layer 3: an exact joint model; structure real, not established on test; parlays stay gated

Built as the user specified, with one design change the math allowed: pairs and
small parlays have a CLOSED FORM given the joint pmf of the two teams' counts
and each player's per-TD share, so layer 3 is exact rather than simulated -- no
Monte Carlo noise, and its single-leg prices equal anytime_td_v1's to 1e-15.

Pieces, each measured (reports/td_layer3.md; tuned 2022-23, scored 2024-25,
pairs of players priced 10%+, ~25,000 of each kind):
- teammates share their team's count: P(both) 0.0594 -> 0.0553 vs 0.0543
  actual; -0.00032 (-0.00067, +0.00003), not established (tune established).
- each team's channel mix conditioned on the opponent's count (the user's
  channel-mix hypothesis, #84): the DEPENDENCE alone, against the product of the
  shifted marginals, -0.00012 (-0.00020, -0.00004) on cross-team pairs,
  established.
- the two counts are NOT independent: residual correlation +0.15 (+0.06, +0.23)
  on 2024-25, +0.21 on 2022-23. A one-factor Gaussian copula (r = 0.5, tuned on
  the likelihood of actual score pairs) preserves each team's distribution and
  improves that likelihood in both eras; on pairs it is not established
  (-0.00026, CI to +0.00012) and overshoots the level (0.0642 vs 0.0626).

The gate stays closed. The structure is right in direction; the size of the
gain is not established out of sample; and the largest remaining pair error is
in the legs -- two high-priced players together run high (0.090 vs 0.079),
the top-share passing-channel bias. That is the next single-leg item; layer 3
is rerun after it.

Code review before pushing caught three things, all fixed: the mix shift was
scored against v1's product although it also improves single legs, so its
first figure (-0.00025) mixed a better leg with dependence -- the dependence
alone is -0.00012; a thin opponent-count bucket was silently set to "no shift"
and printed as if measured -- buckets are now shrunk toward 1 by 200 TDs with
their counts shown; and the blend pooled books with different holds in one
market term -- each book now has its own intercept.

Also built: the market blend in SHADOW (props/blend.py). The record already
holds p_model, p_novig and the outcome for every call, so the blend needs no
engine change: the Tuesday scorecard fits logit(p) = a + b_model logit(p_model)
+ b_market logit(p_market) + a per-book intercept on settled v1 anytime-TD
calls, within one engine version, with game-clustered intervals and leave-one-week-out log loss for
model, market and blend -- and prints no weight below 300 calls.

## 2026-09-21 (86) -- engine conveniences from chat use: aliases, markets filter, TD board, fantasy export

The user listed thirteen repo changes from using the engine in chat; all are in
props-v1.11 except where noted.

1. CLI team aliases LAR->LA, WSH->WAS, JAC->JAX, LVR->LV (score_game and
   score_week --games).
2. A matchup miss names where the pair actually meets that season. --week is
   optional and resolves to the NEXT meeting (divisional teams meet twice).
3. score_week --date YYYY-MM-DD / --today; an empty date names the next game day.
4. --markets receptions,rec_yds,rush_yds,td filters every output and prints a
   short summary (summary_*.md) instead of the full report, still written.
5. Anytime-TD rows get their own td_board_*.csv (the bet card excludes them).
6. The header's two TD figures are labelled: all TDs incl. defence and special
   teams (the yardage model's anchor, e.g. NYG 2.2) vs offensive TDs (the mean
   anytime_td_v1 prices from, e.g. 2.1). They differ by design.
7. Quota reads "n/a (priced from Sleeper)" instead of None.
8. The 'Everything else' <details> is closed unconditionally. It was opened
   always but closed only when the betting card had rows, so a TD-only run left
   it open; the MIA@SF full report balanced because it had a card.
9. DraftKings anytime prices: ESPN's free prop feed was probed -- it lists
   'Anytime Touchdown Scorer' markets but with EMPTY price fields, even for
   upcoming games. So a TD-only run (--markets td) takes DK prices from The
   Odds API when the newest cached quota shows 100+ credits, else Sleeper; the
   sources table says which. Captures price every market, so they stay on
   Sleeper.
10. A run inside 60 minutes of kickoff is flagged as a candidate closing
    snapshot (report housekeeping, log, summary).
11. Engine SKILL.md: a fast-path section, and two output rules -- state plainly
    when no row has positive EV (now the report's first line), and call
    present_files on the report.
12. fantasy_points_*.csv: each joint-simulation draw scored with league
    settings (--fantasy-scoring ppr|half|std|file.json|'rec=0.5,...'; keys as
    in leagues/*.yaml), median/p20/p80/mean and P(TD) per player. TDs are
    drawn from anytime_td_v1 (team count, then each TD by per-TD share), so the
    export's P(TD) matches the v1 price (McCaffrey 0.677 vs 0.680). QB rows are
    rushing only: passing is not modelled. Yardage and TD draws are independent.
13. Lock and tag props-v1.11.

A defect found while testing: with --markets td the betting card is empty and
had no columns, which crashed the player cards; the card now always has its
columns.

Code review before pushing: --today used the host clock, which is UTC in the
chat container and on Actions, so on a Monday night it read Tuesday and missed
Monday Night Football; it now uses the US Eastern date (games.csv's calendar),
and so does score_game's next-meeting choice. And a --lines-file run was
labelled 'priced from Sleeper' in housekeeping; the label names the real source.

Checks: MIA@SF 2026 week 2 full run -- shadow log identical to props-v1.10,
<details> balanced (3/3); TD-only run balanced (3/3) with the short summary.

## 2026-09-22 (87) -- the end-zone split ships; the rank multiplier fails its gate; layer 3 in shadow; the parlay gate fixed

The user's review of #85: fix the star receiving bias first (it gates parlays),
try the end-zone split before a fitted factor, do not ship the copula at r = 0.5,
ship joint + mix shift in shadow, and define the parlay gate now.

**The end-zone split -- and the hypothesis behind it was wrong in the useful
direction.** The expectation was that primary receivers' red-zone share
overstates their TDs (bracket coverage). Measured on 2022-25: their share of
END-ZONE targets is HIGHER than of other red-zone targets (0.29 vs 0.22), and
end-zone targets convert ~40% vs ~13%. Pooling the two bins under-prices
WR1/TE1s (red-zone share 0.25 vs TD share 0.27; the split reproduces 0.27) and
over-prices backs, whose red-zone targets are checkdowns -- and the top-q
player is usually the lead back, which is where the passing-channel bias sat.
Shipped as a sixth channel, pass_ez (props-v1.12). Paired against v1.2 on
identical players in 2022-23, 2024-25 and 2018-19: log loss flat, every
position's level moves toward actual, the top-bin gap narrows in two eras of
three, the top-q player's passing ratio goes from 0.43-0.83 to 0.81-0.86.

**The rank multiplier (the fitted fallback) is not shipped.** Tuned on 2022-23
on top of the split (0.7, grid edge): it fixes the top-q ratio (to ~1.0) and
the tune-era top bin, but on 2024-25 the 0.45-0.6 bin flips to under-prediction
(0.505 vs 0.538). Gate failed.

**The copula** is not in the shadow model. r is set by matching the pooled
residual count correlation (+0.175 -> r = 0.43), not by the score-pair
likelihood (whose cusp at 0.5 the user flagged), and marked provisional; on
pairs it is not established on 2024-25 and worse on 2018-19.

**Layer 3 in shadow.** Joint + mix shift is computed for every pair of TD legs
priced 10%+ on every board and logged to record/joint/ in its own stream
(JOINT_KEY); nothing renders; the chat contract forbids quoting it as a parlay
price. The mix-shift table is bundled from 2022-25.

**The pair test rerun** (2024-25 and 2018-19, pairs and three-leg combinations):
three-teammate parlays beat the leg product in both eras; teammate pairs are
established in one; the cross-team shift's dependence vanished after the split.
Gate (b) fails everywhere: actual/predicted 0.8-0.95 in most large buckets,
the legs' level.

**A defect of mine in the gate itself:** the summary table first read "pass"
everywhere while the rows said FAIL -- a numpy bool is never `is False`. Fixed
with a regression test before anything was reported.

**THE PARLAY GATE (fixed now, per the user):** (a) a star pass-share fix passes
its top-bin gate in both eras -- open; (b) actual/predicted within 5% in every
lift bucket with 1,000+ combinations, both eras -- failing; (c) a three-leg
check exists -- done; (d) single-leg CLV on logged TD lines at least neutral --
not yet measurable. All four, or parlays stay closed.

## 2026-09-22 (88) -- the slot pull ships (largest single gain); gates (a) and (b) as defined are below the data's resolution

The user: forget (d), do (a) and (b).

**(a) and the slot pull.** Both calibration misses -- the top-q player ~7% high
at every TD count and spread, the lowest bin low -- are the two ends of one
winner's-curse pattern: players ranked by an ESTIMATED share carry its noise.
The textbook fix is empirical-Bayes shrinkage toward the middle, here each
active player's depth-chart slot's league share. One parameter, tuned on
2022-23 jointly with kappa (both shrink; the qb_beta lesson): 0.2 with kappa 5.
Scored as-is: -0.0060 (-0.0084, -0.0039) on 2024-25 and -0.0038 (-0.0056,
-0.0021) on 2018-19 vs v1.3, both established; vs the v0 structure -0.0105.
Shipped (props-v1.13): an established out-of-sample gain in two eras is the
standard every earlier change met, independent of the parlay gate.

Gate (a) as defined (0.45-0.6 bin within its current gap or better, both eras):
2018-19 passes (+0.042 -> -0.013); 2024-25 fails on the point estimate (+0.011
-> -0.025). A ~500-row bin has a standard error of ~2.2 points, so both 2024-25
numbers are about one standard error from zero.

**(b).** The shadow model was re-chosen on tune by a rule fixed before the test
eras were read (worst |actual/predicted - 1| over large lift buckets): plain
joint beats joint + mix shift and both copula variants on tune; the live shadow
now logs plain joint. With the slot pull the legs are no longer over-priced, so
2018-19 passes pairs and mixed three-leg combinations. But every bucket was now
scored with a game-clustered 95% interval, and EVERY failing bucket's interval
includes 1 -- pairs +-8%, three legs +-13-25%, because combinations in a game
share players and a script and each era has ~540 games. A 5% point tolerance is
tighter than the data can resolve: a perfect model fails it often, a flawed one
can pass it.

The gate was the user's to set and is theirs to change; it has not been changed.
Proposed, for the user: (a') the top bin within its 95% interval in each era;
(b') every large bucket's 95% interval contains 1 in each era, AND the pooled
two-era point estimate within 5%. Today (a') passes; (b') FAILS on three
teammates in the low-lift bucket: 0.895 (2024-25) and 0.875 (2018-19), pooled
~0.885. Each interval includes 1, but the same ~11% over-prediction in both eras
looks like a real bias: the model's negative dependence among three teammates
is too weak where the leg product is already small. A candidate cause is
game-to-game variation in how a team splits its touchdowns (a player's share
is not fixed within a season), which makes three teammates scoring together
rarer than a fixed-share model says. (Code review caught the first draft of
this paragraph claiming both proposed gates would pass.)

## 2026-09-22 (89) -- the parlay gate is a script; three classes open; the Dirichlet moves three teammates to unresolved

The user adopted (a') as written and (b') with a resolution clause, because
"every interval contains 1" passes on noise: per class, the pooled two-era ratio
within 5% AND the pooled interval half-width under 10%; a class meeting the
first but not the second is UNRESOLVED and stays closed; classes open
individually. And the gate is a script output committed with the run, never a
hand-written verdict -- #88's draft claiming both proposed gates would pass is
the reason. td_joint_backtest.py now writes td_parlay_gate.json, and the scorer
reads the bundled copy to decide what renders.

The user also judged the worst-bucket selector wrong (it punished the copula's
level and threw out the established mix shift) and asked that all four
candidates be logged in shadow. Each class now gets the candidate with the
lowest pooled tune log loss; all four are logged on every board. On the
end-zone re-binning the user asked about: pass_rz was redefined and pass_ez
added, and the mix multipliers were re-estimated on the new bins both in the
backtest (at run time) and in the bundled table.

The Dirichlet: each team's split of its touchdowns varies game to game, which
makes three teammates together rarer than a fixed split implies while leaving
single legs nearly unchanged. Exact (Beta moments in the inclusion-exclusion;
matches a 40,000-game simulation). c = 100 tuned on the three-teammate class of
2022-23; single-leg log loss unharmed (0.34629 -> 0.34626).

The computed gate (2024-25 and 2018-19, 1,056 games): (a') passes both eras;
cross-team pairs 1.007 (+-0.052) OPEN, teammate pairs 1.014 (+-0.057) OPEN,
mixed 3-leg 0.991 (+-0.092) OPEN, three teammates 0.969 (+-0.112) UNRESOLVED.
Before the Dirichlet three teammates FAILED at 0.926. Mixed 3-leg opening was
not expected; it clears both clauses (2018-19 alone is 0.927).

Code review before pushing: the scorer rendered the opened classes with the
2022-25 mix-shift table and a hard-coded r, while the gate had scored the
2022-23 table and r = 0.432 -- a model the gate never validated, under a
heading saying the gate opened it. The gate JSON now carries the full
specification it validated (mix-shift multipliers, copula r, Dirichlet c), and
the scorer builds both the shadow and the rendered pairs from it; the rerun
reproduced the identical verdict.

The report renders the open pair classes (prototype, no fair odds); mixed 3-leg
is open but not rendered; three teammates never renders. Gate (d) (single-leg
CLV) is set aside by the user for now.


## 2026-09-22 (90) -- layer 4 live (provisional); the cross-game parlay builder

The user's read: cross-game legs are independent, so a cross-game parlay is the
product of its legs and is +EV only if every leg is; each leg's hold compounds
(Sleeper ~12% a leg, a 3-leg entry pays ~68% of fair). Same-game opposing
scorers are the one place the joint model matters (the +0.15 count correlation,
~4% lift, confirmed at 1.007 of actual), and whether that is an edge depends on
the book's same-game engine, which only a typed-in quote shows. Teammate work
changes none of the user's prices. So the remaining value is the single-leg
price, and layer 4 -- the market blend -- is the whole game.

**Layer 4, live, provisional (td_market.py).** Every anytime-TD row now carries
the de-vigged market (exact for Sleeper's two-sided prices; a provisional 7%
hold removed from one-way books) and the logit blend of model and market at a
provisional weight of 0.5, logged beside the model through the record and the
settled file. The shadow fit already in the Tuesday scorecard (blend.py)
estimates the real weight and per-book hold once 300 v1 calls settle; no
weight is claimed before then. On MIA@SF week 2 the blend moves every price
halfway toward the book on the logit scale (Deebo Samuel's model edge of 25%
relative becomes 12%).

**The cross-game builder (td_builder.py, in the slate summary).** The top
single-leg TD edges on the blend, one leg per game (and so one per team), 2 or
3 legs, each clearing the TD edge floor on its own (25% relative, positive EV
at the posted price); the combined fair probability, fair American price, the
minimum decimal payout (= the Sleeper multiplier) and, for a single
sportsbook, the product price and its EV. Sleeper pays from a fixed pick'em
table, so no product price is shown there. When no leg qualifies the summary
says so. No new validation: the legs are independent by construction.

Code review before pushing: (1) the builder measured each leg's edge against
the BEST-PRICED book's own market -- price shopping then picks the lowest market
opinion as "the market" and inflates the edge (a stale one-way +300 against a
two-sided +230 read as +20% instead of ~7%). The edge is now measured on the
blend with each player's CONSENSUS market (the two-sided no-vig where any book
offers one, else the median de-vigged price), and EV is taken at the best posted
price. (2) v0-fallback legs could enter a parlay; only anytime_td_v1 legs do.

## 2026-09-24 (91) -- the capture refreshes its inputs; settle runs when the cron finally fires

Two capture-path defects found while inventorying the repo for the
consolidation plan.

**Stale inputs.** `score_game.fetch` returned any file that already existed,
and `props.yml` restores `props/.cache` on every tick. So the first capture's
play-by-play, weekly rosters, injuries, depth charts and snap counts were
reused by every capture after it: week 3 would have been priced without week
2's usage or this week's injury report. `settle.load_stats` had the same
shape, which would have graded every week after the first settle as unplayed.
Both now refresh a copy older than a set age (6 h for the scorer, 3 h for
settle) and fall back to the stale copy, loudly, when the refresh fails -- a
capture on older inputs beats no capture. Engine change: props-v1.17.

**Settle never ran for week 2.** The guard settled only inside Tuesday
14:00-16:00 UTC, a window meant to absorb GitHub's cron lag. It did not: on
2026-09-22 the scheduled ticks landed at 12:28 and 17:13 UTC, both outside it,
and there is no settled file. Settle is now due from Tuesday 14:00 UTC until
it has run (the per-week marker already stops a second run), through
Thursday 12:00 UTC; a due capture takes the tick first, since a missed close
cannot be recovered and a settle can wait one tick. Week 2 is settled by a
dispatched run after this merges.

## 2026-09-24 (92) -- consolidation step 1: core/, the registry, and guardrails that run in CI

The user's goal (plan: docs/plans/2026-09-24-consolidation-plan.md): serve
discretionary props and discretionary fantasy decisions from one data layer,
four models, one CLI and one skill, and make improvement mean replacing a
versioned component rather than adding a parallel engine. The inventory behind
it found play-by-play fetched in six places with no shared cache, fantasy
scoring implemented six times, name normalizers in five, and nine things
producing numbers across three packages.

Step 1 is a refactor: no output changes.
- `core/scoring.py` is the one scoring function. seasondata.score_projection,
  manager.consensus._score and draftkit.consensus's inline sum are now the same
  object; draftkit.dataset re-exports the nflverse column map; a sixth copy
  found by the new guardrail in scripts/projection_backtest.py moved over too.
  The manager keeps its historic "no scoring block -> unpriced" behaviour behind
  an explicit `required=False` until it moves onto fantasy/.
- `core/ids.py` is draftkit/ids.py, moved (draftkit.ids re-exports it), plus
  `sleeper_gsis`: Sleeper id -> nflverse gsis id. Live on 2026-09-24 it mapped
  7,403 players, 1,231 of them only through the gsis_id Sleeper carries (the
  DynastyProcess map lacks many rookies), covered 737 of 816 active skill
  players (the rest have no NFL snaps), and listed four disagreements -- two a
  mutual swap -- that name matching would have hidden.
- `core/fetch.py` + `core/manifest.py`: the age-checked, .part-then-rename,
  stale-but-loud download from props-v1.17, generalised, recording every read.
  The ID map now loads through it. The fantasy gate will read the manifest
  instead of a hand-written receipt.
- `core/registry.py`: every model and projection source with a status. Honest
  labels: rush_yds_v0, the td_market blend weight and the rest-of-season
  consensus are `provisional` (in use, unvalidated, with what would validate
  them); model_projection, xfp and the props fantasy export are `deprecated`
  with the step that deletes them.
- Guardrails (tests/test_core_guardrails.py): no new module may fetch football
  data or re-implement scoring outside core/ (ratchet allowlists that may only
  shrink); the registry must be complete; experiments/ carry an expiry date.
- `.github/workflows/tests.yml` runs the root suite on every PR. Until now it
  ran only on whoever's machine, so a guardrail there would have been advice.
- CLAUDE.md gains the architecture rules.

## 2026-09-24 (93) -- consolidation step 2: the projection contract, two weekly sources, and a measured range

**The contract** (fantasy/contract.py): every projection is a mean plus, when
known, quantiles at p10/p25/p50/p75/p90, validated for coherence. Floor and
ceiling are p10 and p90 -- computed, never adjectives -- which is what the
user's start/sit rule (likely win: better floor; likely loss: better ceiling)
needs.

**Two weekly sources behind it**, both registered:
- `sleeper_weekly`: Sleeper's weekly projection scored in the league's scoring.
- `market_points`: migrated from the fantasy skill. Conversions unchanged (the
  tests pin four golden values from the skill's script); it now reads through
  core.fetch, scores through core.scoring, keys players by Sleeper id instead
  of name, and fixes one bug: a QB's anytime-TD price was scored as a passing
  TD (4) when the market pays for the QB's own score (a rush, 6). QB market
  totals remain partial -- no passing-TD market is ever posted -- and say so.

**The range: dispersion_v0** (fantasy/dispersion.py). Empirical quantiles of
(actual - projected) by position and projection size, from Sleeper's pre-game
weekly projections vs Sleeper's actuals, interpolated between bucket centres.
Fitted on 2024, tested on 2025. Both leagues PASS: the p10-p90 range held
81.6% of 2025 outcomes for Omnibeta and 80.5% for Keefamania, and it beats the
baseline on pinball loss overall -- by about 2% (1.465 vs 1.494 Omnibeta,
1.351 vs 1.384 Keefamania). The baseline is a normal sized to each projection
bucket and floored like the table; the first version used one normal per
position, which a bucketed table beats almost by construction (code review),
and against it the margin looked like 7-10%. Two things were measured before
trusting it:
- *Leakage.* Sleeper's past projections carry a last_modified after kickoff. A
  post-game revision would show near-zero residuals; the 2024 spread was ~7
  points per player-week, which pre-game projections produce.
- *Ties.* The first run failed on a p25 miss driven by tight ends: 24.5% of
  2025 TE weeks sit exactly on a p10 of 0.0. Coverage for a distribution with
  atoms is a bracket (strictly below, at or below); the verdict uses it. The
  change was made only after measuring the ties, and the report prints both.
Kept, not tuned away, and carried with every range at that position: QB is no
better than the scaled normal and its low tail runs heavy (14.5-15% of 2025
weeks below p10); RB outcomes ran under Sleeper's projections (p25-p75 each
3-5 points high), a bias of the source rather than a width problem. TE has no
caveat once ties are counted. Two-way players (Travis Hunter: fantasy_positions
['DB', 'WR']) are placed at their first fantasy position.

The rest-of-season consensus moves into fantasy/ in step 4, where the waiver
command first needs it; step 2 is the weekly (start/sit) layer.

## 2026-09-24 (94) -- consolidation step 3: `nfl` -- status, lineup, scenario; a gate that reads what was retrieved

One CLI, `python nfl.py`, for both use cases (props game|slate pass through to
the props engine unchanged).

**`nfl status`** says what is posted before anything is priced: per game the
kickoff, spread, total and Sleeper board; whether Sleeper's weekly projections
are published; whether the week's practice reports and game designations are
in; and, for a league, where its roster comes from and how old it is. Its
first real run found Keefamania's roster data 185 hours old: the Yahoo sync
has not run since 2026-09-16, when the local scheduled jobs were switched off,
so the automated Keefamania manager has worked from a week-old roster since.

**`nfl fantasy lineup`** applies the user's start/sit framework. The weekly
mean is `weekly_blend_v0` (PROVISIONAL): Sleeper's projection, blended with
market_points where the player has a full market board at a weight decaying
from 0.6 in week 1 to 0 by week 9 (config.yaml), with dispersion_v0's range.
The decision rule -- likely to win, better floor; likely to lose, better
ceiling -- is implemented as maximising P(win) over the best-by-mean lineup
and every legal one-player swap, drawing each week from the player's
quantiles; a test pins that a favourite then prefers the steady player and an
underdog the volatile one at equal means. Opportunity/role evidence and an
opponent-adjusted matchup are named in every report as not yet covered (step 4).
Scoring uses the platform's settings over the yaml (the only place K and DEF
weights live); the gate checks the yaml against them.

**The gate** (fantasy/gate.py) computes, from the Manifest and the league view:
roster read during this run; every yaml scoring key equal to the platform's,
stat by stat (a key the platform does not report fails as unverified); no stale
input; every player covered. For Yahoo it reads the RAW API scoring: the Yahoo
source fills missing keys from the yaml, so comparing against it would have
verified the yaml against itself. A FAIL makes the verdict CONDITIONAL.

**`nfl fantasy scenario`** answers "how does X project if teammate Y is out"
three ways, side by side: the props engine priced as posted and with Y out
(`--assume-out`, the measured absence rule); the games Y actually missed this
season and last; the market now. First run (Bijan Robinson without Drake
London): model +0.6, but in 2025's five London-less games Bijan averaged 17.9
against 23.4 -- the kind of disagreement the side-by-side exists to show. QB
absences are PROVISIONAL (the rule was not tuned for them). props-v1.18 adds
gsis_id and p10/p25/p75/p90 to the engine's fantasy table so the join is by
id; props_fantasy_export moves from deprecated to provisional as its consumer.

**Chat stays read-only.** A chat run writes its report and decision record to
the outputs folder; only `--record` appends to the graded ledger. No scheduled
run passes it yet -- wiring the scheduled jobs to this command is part of step
6's Actions rework -- so until then these recommendations are not graded.
When they are, the scheduled run and chat run the same command, so what is
graded is what chat says.

Code review (high) fixed before merge: every run appended to the tracked
transactions log (build_context now takes write_state=False for read-only
callers); locked players could be swapped and finished games were still
projected (a final game now counts its actual score, and nobody whose game has
kicked off moves); P(win) was drawn around a different mean than the one shown
(draws are re-centred on the displayed mean) and could draw weeks below zero
(floored); the scenario loaded a whole league just for its scoring; and weeks
before a teammate joined the team counted as games without him. Deferred to
step 5: a chat container has the skill's Yahoo credentials, not this repo's
env vars, so Keefamania from chat reads the sync copy until the skill passes
them through.

## 2026-09-24 (95) -- consolidation step 4a: the usage evidence table and measured noise bands

The start/sit and waiver frameworks' first two questions -- how big is the role,
and has it changed beyond normal noise -- as code (fantasy/evidence.py), keyed
by gsis id: snap share (snap counts joined through the pfr id, never by name),
target, carry and air-yard shares, aDOT, WOPR, inside-10 targets and carries,
two-minute opportunities. Built from play-by-play through core.fetch.

**noise_bands_v0** is what "judged against the normal week-to-week noise of
that metric" means: the robust SD (1.4826 x MAD) of a player-week around the
player's own season mean, players with 8+ weeks, by position AND usage level.
A role CHANGED when the last two games differ from the earlier ones by more
than a calibrated z times the SD of that difference (sd x sqrt(1/2 +
1/n_earlier)); fewer than four games is INSUFFICIENT_SAMPLE.

The threshold is MEASURED, not assumed. The code review asked for the flag's
false-alarm rate, measured by shuffling each player's games (no role change,
same distribution): a fixed 2-SD rule fired on 8-36% of shuffled 2025 seasons
(QB snap share, nearly all-or-nothing, worst). Each threshold is now the 95th
percentile of the shuffled 2024 statistic -- z 2.3-3.0 for most metrics, 4.3
for TE air-yard share, 6.6 for QB snap share -- and on shuffled 2025 seasons
the flags fire 3.3-7.0% (limit 10%). Bands within 12% across seasons.

The same review found one SD per position hid a backup's 10% -> 25% carry
jump inside a band sized by starters' swings (hence the level split and the
robust SD), a missing snap row could slide an older week into the recent
window (now INSUFFICIENT), a game with unusually few snaps read as a role
change (now marked "includes a partial game" -- an injury and a benching look
alike in snap counts, so it is labelled, not dropped), and air-yard share ran
past 100% in screen-heavy weeks (shares now use air yards floored at zero).

The first fit FAILED the stability check on three bands -- TE carry share
(its SD moved 2.4x), QB target share, RB air-yard share -- metrics that mean
nothing for the position (a tight end has ~0.6% of carries). Each position is
now flagged and judged only on the metrics that define its role (QB snaps and
carries; RB snaps, carries, targets, WOPR; WR/TE snaps, targets, air yards,
WOPR). That scope was chosen after seeing the failure, so the report prints
the excluded rows beside the rest rather than dropping them.

The lineup report gains an "Opportunity and role" section; its "not covered
yet" line now names only the opponent-adjusted matchup (question 4).

## 2026-09-24 (96) -- consolidation step 4b: `nfl fantasy waiver`

The user's waiver framework as a command (FAAB out of scope, their decision):

- **Horizon first** (`--horizon`). `stream`: an add is worth the rise in THIS
  week's P(win) with him in the best lineup and the chosen cut gone. `season`:
  the points he adds to the best lineup over the remaining weeks, counting only
  weeks he would start, byes included, fantasy-playoff weeks shown apart. The
  rest-of-season rate is the manager's consensus (Sleeper, ESPN, FantasyPros;
  registered provisional).
- **Role vs output** from the evidence table and its calibrated flag;
  **why** a role changed names a same-position teammate who played earlier and
  has been absent since. The probability that a changed role lasts is NOT
  modelled yet, and the report says so -- a base-rate study is its own piece.
- **Standing**: a contender (top half) ranks season adds by points added; a
  team behind ranks them by ceiling among the adds that improve the lineup.
- **The blocking rule**: an established role (60%+ of snaps, role not falling)
  is never proposed as a cut on production alone.

First run found a false STAND PAT: the blocking rule was applied after the cut
was chosen, bench players who never start all cost zero, the tie fell to a
protected backup QB, and every pairing was refused. Protected players are now
excluded before the cut is chosen, and ties go to the cheapest cut. Omnibeta
week 3, RB/WR, season: Wan'Dale Robinson for Emmett Johnson, +7.9 season
points, all of it bye-week coverage (a 2-0 first-place roster has no hole the
wire fills); WR/TE stream: stand pat.

Candidates are UNROSTERED in the league; claim eligibility (waiver period, add
limits) is not checked, and every report says so.

Code review (high), all fixed before merge: the role cause could never name a
teammate (positions were looked up only for players in the report, and the
teammate who explains a role almost never is); all-zero standings (week 1, or a
failed Yahoo read) read as a tie for first; injured players were credited full
rest-of-season weeks (missed weeks are now assumed from status -- Out/Doubtful
this week, IR/PUP/NFI the four-week minimum -- and said to be assumptions);
with no lineup set, starters became cut options (the bench is now whoever the
best-by-mean lineup leaves out); the consensus refetched three sources every
run (cached locally for 12 hours, since the manager's store is committed state);
and a team behind ranked by this week's p90 instead of rest-of-season upside
(now the most optimistic source's rate).

## 2026-09-24 (97) -- consolidation step 5: one chat skill, `nfl-research`

The two chat skills (nfl-prop-research, nfl-fantasy-research) become one
harness. What chat runs is a RELEASE: the files `skill/release.py` defines
(core/, fantasy/, draftkit/, manager/, props/engine/, leagues/, nfl.py,
config.yaml, CHAT.md and the tracked data they read -- 178 files, 3.4 MB),
hashed with the props algorithm's rules (LF-normalised, byte-sorted paths),
locked in `nfl.lock.json` and tagged `nfl-v1.0`. The props engine lock stays
as it is; props capture in Actions still runs `props/engine.lock.json`.

- **The routing and output rules live in the repo** (`CHAT.md`, shipped in
  the release), so a rule change ships with a tag and never needs a
  reinstall. The installed SKILL.md says only: run the bootstrap, read
  `$REPO_DIR/CHAT.md`, disclose the release.
- **Credentials pass through, never through the repo.** The bootstrap copies
  the skill's `credential.env` to where the props engine looks and turns the
  Yahoo bundle into `YAHOO_*` variables in a `.env` beside the release (both
  outside the hashed file set, so a cached release still verifies). Yahoo
  checks a refresh against the registered redirect URI, and the chat app's is
  not this repo's "oob", so `manager/yahoo_api.redirect_uri()` reads
  `YAHOO_REDIRECT_URI` first. Keefamania now reads live from chat, which also
  ends its stale-sync CONDITIONAL there.
- **The lock is checked against its tag in CI** (`release.py check-lock`),
  not against the working tree: main moves ahead of the release freely, and a
  PR that changes fantasy code does not have to bump the lock. Before the tag
  is cut, HEAD stands in for it.
- **The vendored fallback is the release as an archive** (the uploader takes
  one SKILL.md per package, and the release carries the props engine's).
  Any fetch or verify failure runs it and says so on the first reply line.
- **The tag is cut by `release.py cut-tag`, never by hand**: it tags main's
  HEAD only when HEAD matches the lock. A lock written on a branch describes
  that branch; if another release-touching PR merged first, a hand-cut tag
  would send every chat session to the fallback and fail check-lock on every
  later PR.
- **The Odds API key is optional.** Sleeper is the primary price source; the
  Odds API is its fallback for a game Sleeper has no lines for, and the
  DK/FD closing source under `--source oddsapi`. A skill built without the key
  prices from Sleeper and says so.

Code review (high), all fixed before merge: the hand-cut tag above; a token
file left by an earlier refresh overrode a reinstalled Yahoo bundle (the
bootstrap now deletes it when it places the bundle); CHAT.md sent "add X over
my bench" to the waiver table with no rule for an X outside the capped pool;
check-lock had no test; an unverified `--tag` fetch was disclosed as plain
"fetched"; the redirect-URI docstring asserted an unread value; the auth URL
was not URL-encoded; and git archive took one pathspec per release file
(Windows' 32K command line), now the whole ref filtered in Python.

Measured before merge: a clean copy of the release file set, with nothing
else from the repo, ran `nfl status`, `fantasy lineup --league omnibeta` and
`fantasy lineup --league keefamania` (live Yahoo, gate PASS). Chat itself is
tested after the user builds and installs the skill.

## 2026-09-24 (98) -- the yardage harness: four seasons, and the models are too narrow

The yardage markets are brought to the anytime-TD model's standard
(docs/plans/2026-09-24-yardage-harness.md; replaces consolidation step 7).
Step 1 is measurement only:

- **Grade the sampler that ships.** Rushing yards were drawn inline in
  score_game.py; the draw moved to `model.simulate_team_rush` and the scorer
  and backtest both call it. score_game output checked byte-identical before
  and after (KC@MIA week 3; only the kickoff clock line differs).
- **`backtest.py --seasons`**: 2022-2025 walk-forward, each season from priors
  built from the season before by the current builder (the rebuilt 2024
  priors match the committed ones), the live scorer's opponent settings and
  team-volume blend, dispersions from the priors, nothing fitted on the
  season under test. Weeks 2-18, reported as 2-4 and 5-18. Rushing yards are
  scored for the first time. The old single-season protocol still runs.
- **Result:** receptions, receiving yards and rushing yards all beat
  baseline A on both test seasons (intervals exclude zero) and are unbiased
  on average -- and all three are too narrow: 26.1%, 23.0% and 32.1% of
  outcomes outside the model's p10-p90 (20% expected); an 85% Over wins about
  75-81%. The miss is worst on the low side.
- **User decision: width is part of the bar, and fixing it comes first.** A
  market is `live` only if it also has 20% +/- 3 outside p10-p90 and every
  60-90% reliability bucket within 3 points. `receiving_hier_v2` moves from
  live to provisional in core/registry.py (its evidence, calibration_2025.csv,
  predates the joint sampler; the current code reproduces the overconfidence
  under the old protocol too). Nothing in the pricer changes: no market was
  eligible as a play before this either, since none is validated against
  posted lines.

Code review (high), 9 of 10 fixed before merge: live mode used each player's
last four games as this season's evidence where the scorer uses every game
(now the full season, with the scorer's denominators -- the averages improved
to 1.00 and the width verdict held); the cached priors, frames and features
were keyed only by season, so a changed builder would have been read stale
(now keyed by the code that built them, priors never built into the engine's
own resources); relabelling the model status would have changed the
model_state strings in record rows mid-season (the labels are kept, the
comment carries the evidence); the rushing draws shifted the single-season
protocol's PIT randomization (restored order); live mode read a player's
first slot of the season, which can come from a later week (now the latest
pre-game chart at or before the week; the single-season protocol keeps its
convention); the four-part verdict had no test; a falsy-zero in the width
line; dead state. Skipped, recorded as a follow-up in the plan: the slate's
must-win pick still treats receptions and receiving yards as the calibrated
markets. The scorer's sampler output is byte-identical; its report wording
about model states changed.

## 2026-09-24 (99) -- the width settings: the yardage markets pass (props-v1.20)

-> superseded by #187 (2026-10-06: under starter-only grading QB passing fails width) and #197 (2026-10-06: at the stand-in lines the Overs hit more often than the engine said).

Step 2 of docs/plans/2026-09-24-yardage-harness.md. The samplers held a
player's share, catch rate and yards per touch fixed within a game; each can
now vary game to game, mean-preserving, with "off" the old sampler draw for
draw (score_game output byte-identical with no settings file). The settings
live in props/engine/resources/width_params.json; the scorer reads them, and
so does the harness by default (`--width off` reproduces the old sampler).

- **Tuned on 2022-23 only** (`backtest.py --tune-width`, 36 settings,
  reports/width_tuning.md). Each team-game starts every setting from the same
  random state (common random numbers). The first run chose by CRPS alone and
  picked a receiving setting that barely widened anything: the top settings
  differed by ~0.1% of CRPS, noise. The rule became CRPS first, then among
  settings not measurably worse than the best (paired game-block interval),
  the width closest to 20% -- decided on the tune seasons. Which knobs to try
  was chosen after the first harness run had shown every season too narrow;
  the values were chosen without 2024-25. Chosen: target-share concentration
  40; carry-share concentration 20 and a 0.3 log-sd on yards per carry; catch
  rate and yards per catch fixed.
- **2024-25: all three pass the four checks.** Outside p10-p90: receptions
  19.0%, receiving yards 19.2%, rushing yards 19.6% (were 25.2 / 23.2 /
  32.3); worst 60-90% bucket 2.8 / 3.0 / 2.9 points (receiving yards exactly
  at the limit); a model 85% wins about 84-85%. Paired CRPS against the old
  sampler, in the committed report: receptions and rushing better, receiving
  yards 0.18% worse (interval excludes zero) -- accepted as the cost of
  calibrated ranges, which is what prices a line.
- `receiving_hier_v2` and `rush_yds_v0` are `live` in core/registry.py. Still
  none is eligible as a play: that waits for a holdout against posted lines.
- On KC@MIA 2026 week 3, 75-95% probabilities fall ~5 points (rushing ~8),
  near-the-line ones ~2.5, means unchanged; fantasy p10-p90 bands widen ~9%
  (the scenario command reads this export).
- Chat gets this as nfl-v1.1.

Code review (high), all 9 fixed before merge: the harness and the CI smoke
graded the pre-width sampler unless told otherwise (they now default to the
shipped settings); "the same random draws" was not true once a setting drew
extra variates (each team-game now has its own seeded stream, and the tuning
and test were re-run on it -- same choice, same verdicts); the paired
comparison lived only in a scratch log (now a section of the report); a
concentration of 0 would have handed every target to one player (settings are
validated, 0 is refused); the tie rule had no test; the two --from-results
pickle kinds could be confused (runs now say what they are); a JSON --width
could be mistaken for a path on Windows; the knob-design caveat above; and
tuning ran 108 pointless bootstraps.

## 2026-09-24 (100) -- QB rushing priced; the backs' calibration miss judged noise (props-v1.21)

-> superseded by #188 (2026-10-06) and #190 (2026-10-06): QB rushing is off the board -- simulated, not priced or recorded.

Step 3 of docs/plans/2026-09-24-yardage-harness.md.

- **Run defense:** the scorer already adjusts yards per carry for the
  opposing defense. Measured on the harness: dropping it makes rushing CRPS
  worse (-0.056, interval excludes zero). It stays; the "no run-defense
  adjustment" notes were stale.
- **QB rushing is simulated and priced (the starter only).** Own carry grid
  (QBs rarely lose yards; scrambles run long); kneel-downs drawn by the team's
  pregame spread (the book counts them), from a pooled grid when no spread is
  posted yet; his own width settings, because the RB-tuned ones made QBs too
  wide (14.9% outside p10-p90). Tuned on 2022-23 (reports/width_tuning_qb.md):
  QB share concentration 80, QB yards-per-carry sd 0.15. The starter is the
  active QB with the most expected carries, not the QB1 slot.
- **What moves on a live game (KC@MIA 2026 week 3, against props-v1.20):** the
  QB carry grid and kneel-downs alone leave every non-QB number byte-identical
  (measured). The QB split changes the backs' carries distribution (not its
  mean) and shifts the random stream for the second team's draws, so other
  players move at Monte-Carlo level -- at most 1.2 probability points on that
  game.
- **2024-25:** QB rushing passes all four checks (22.0% outside p10-p90, worst
  calibration bucket 2.9 points). Running backs: 20.3% and 3.4 points (2.9
  before the QB split; their CRPS change +0.002, within noise) -- 0.4 over the
  3.0 limit.
- **USER DECISION:** the miss is noise; do not let it stop progress. Running
  backs stay live. The 3.0 limit is unchanged for future changes -- this is a
  recorded judgement on this release, not a looser rule, and the report still
  prints the strict verdict.
- **Known, not noise:** QBs ran ~12% high in 2025; running backs run ~4% low
  pooled, because players' shares that sum past 1 are scaled down -- the next
  fix.

Code review (high), all 8 fixed before merge: the byte-identity claim above
(re-measured and corrected); no posted spread meant no kneel-downs while the
report said they were counted (pooled grid); the starter was the QB1 slot
(now the QB with the carries -- which also moved QB rushing from 3.2 to 2.9);
backup QBs were priced from an ungraded setup (starters only now); a 2025
caveat was pinned in the scorer's report text (it now points to the harness
report); a sign comment in build_priors contradicted nflverse's convention;
the book-spread conversion had no test; the QB tuning report called the old
behaviour "as shipped".

## 2026-09-24 (101) -- chat answers in the reply and never asks for league data (nfl-v1.3)

The user's first chat session with the single skill (log 2026-09-24) found
three faults in the harness contract, not the models:

- **It answered with files.** CHAT.md told chat to call `present_files` on
  every report, so the report became the deliverable. Rule 1 now: the answer
  is the reply -- decision first, then reasons; a file only when asked.
- **It asked for the user's Keefamania record** -- twice -- though the league
  data held it: the lineup report did not print it and the contract never
  forbade asking. The standing now lives with the league read
  (fantasy/league.py, a LeagueView property) and heads every lineup report
  ("Record: 1-1, 8 of 10") and its decision record; rule 2 forbids asking the
  user for anything a command can read.
- **It installed packages out loud.** The chat container's Python is
  "externally managed" and refuses a plain pip install, so the bootstrap's
  own install failed and chat installed by hand, narrating it. Rule 3: finish
  the install silently with --break-system-packages; the bootstrap now retries
  with that flag itself (reaches chat on the next skill rebuild; the contract
  covers it until then).
- FantasyPros failures now carry the HTTP status, so a source refused from
  chat's network reads as that, not as a mystery.

Trades: a trade is a two-sided waiver move, so `fantasy trade` will reuse the
waiver engine's season gain -- next.

Code review (high), all 4 fixed: the props contract (props/engine/SKILL.md)
still ordered `present_files` on every props report, so props answers would
have kept arriving as files (now: the reply is the answer; a file only when
asked -- props-v1.22); three rules each claimed a reply's first lines (the
order is now stated: release line, gate line, answer); '8 of 10' could read as
a record (now '8th of 10 teams'); the record line had no test.

## 2026-09-24 (102) -- `nfl fantasy trade`: the waiver arithmetic on both rosters (nfl-v1.4)

The user's point: a waiver add/drop is a trade with the wire, so trades need no
engine of their own. `fantasy/trade.py` reuses waiver.season_gain (best lineup
week by week, only weeks a player would start, byes and expected missed weeks,
fantasy-playoff weeks shown on their own), the consensus rates, the standing
and the blocking rule, and runs them for BOTH rosters -- a trade that only
helps me is an offer the partner refuses, so the report says whether they gain.

- Names resolve on the rosters ('AJ Brown' finds 'A.J. Brown'); a miss, an
  ambiguity or players from two rosters is an error, never a guess.
- `--back "NAME:WEEK"` carries a reported return week (the session log's A.J.
  Brown case: IR alone assumed the four-week minimum against a six-week
  report); otherwise the status minimum is assumed and labelled.
- Roster size: the league's ACTIVE limit (roster positions less IR slots;
  players in IR slots do not count). An overfull side drops whoever costs its
  lineup least (never the arrival, never an established role); a side left
  short fills the spot with the free agent who adds most to its lineup -- the
  best free agent by rate was a QB who would never start (first run: Henry +
  Deebo for Bowers read -45.1 with an empty spot, -22.9 with the right
  replacement).
- Verdict bands: 5 season points either way, the waiver command's season line.
  Not modelled: role duration, league trade rules, the partner's own valuation.

Code review (high), all 6 fixed before merge: the roster limit was inferred
from the longer roster, IR stashes included -- the partner in one test trade
gained a phantom free agent and read +3.7 instead of -12.0; the drop took the
lowest rate, which on the partner's roster was its only defense (-97.3 instead
of -3.0); Yahoo's status codes (O, D, PUP-R, IR-R) were not read as statuses,
in the waiver command too (now `waiver.miss_weeks`); a team behind was judged
on points, not upside, against the user's framework; `--back` matched
namesakes anywhere (now the traded players only); the data gate checked my
roster only (now both); and the both-sides evaluation had no test.

## 2026-09-25 (103) -- the backs' 4% under-projection: diagnosed, a fix tried, not shipped (props-v1.23)

The running backs ran ~4% under their projection on 2024-25 (DECISIONS #100).

- **Diagnosis (2022-23 only, new harness columns: projected vs actual
  carries, and the team's eligible-share sum).** When a team's eligible
  players' carry shares sum below 0.8 (15% of team-games), the sampler's
  'other' bucket takes whatever is left -- up to 30% -- and those players ran
  21% ABOVE their projection; above 1.0 they ran 4-9% below. Historically ~12%
  of carries go to players outside the eligible set.
- **The fix tried:** rescale the eligible shares toward 1 - rush_other_share
  (model.py `rush_other_share`, `rush_norm_strength`, `rush_norm_qb`, off by
  default), tuned by a new tuner that scores EVERY market a setting touches
  (`--tune-grid rushnorm`: backs + QB rushing together; reports/
  width_tuning_rushnorm.md).
- **Result on 2024-25: no better than what ships.** Backs 4.8% low (live:
  3.9%), QBs 7.2% high and BIASED (live: 4.9%), CRPS changes within noise.
  (Model excess = 1 / (actual/model) - 1.)
  Not shipped. The scorer's output is byte-identical to props-v1.22 (KC@MIA).
- **Disclosed:** two design variants (rescale the QB too, or not) were each
  run on 2024-25 before the choice between them was put into the 2022-23
  tuning; the final choice was the tuning's, and it did not pass.
- The backs' bias remains, below the 5% limit; the next attempt starts from
  this diagnosis (the share-sum bins), not from scratch.

## 2026-09-25 (104) -- a temporary troubleshooting log for chat (nfl-v1.5)

The user's suggestion after the first chat session: every `nfl.py` command
appends one JSON line to $NFL_OUT/nfl_session_log.jsonl -- release, command
and arguments, exit code, duration, the error if raised, the data gate
(PASS / FAIL: which checks), each input's source, status and age, the report
path, and the bootstrap's setup facts (release source, missing packages,
Yahoo live, odds key present -- booleans, never values). It never raises. On
for the chat shakedown via `session_log: true` in config.yaml; turning it off
is a one-line release. CHAT.md: chat does not mention it unless something
failed or the user asks, and attaches it only when asked.

The user then asked for the log to carry the conversation itself -- verbatim
prompts and replies -- so the data sources, the logic and the quality of the
answers can be checked. `nfl.py` cannot see either, so CHAT.md now has chat
append each turn to $NFL_OUT/chat_transcript.md before replying: the message
verbatim, the commands and exit codes, the gate and input ages, a five-point
self-check against CHAT.md's rules, and the reply verbatim. Same switch,
same silence. The route back is a download from chat: it lands in the user's
Downloads folder, which Claude Code reads directly for the audit (re-running
the same commands on the same release) -- no upload step, and no credential
given to chat to push anywhere.

## 2026-09-25 (105) -- QB passing yards priced from the team simulation (props-v1.24)

-> superseded by #187 (2026-10-06: graded on the QB who started, the width FAILS, too wide), #197 (2026-10-06: "right on average and the right width" corrected) and #199 (2026-10-06: round 38 scales passing by implied points).

Plan step 4. The starting QB's passing yards are his receivers' yards in the
same simulation that prices their props (`model.simulate_qb_passing`), plus
two facts the sampler lacked, both measured on 2021-25 play-by-play first:

- **Depth receivers.** 15-16% of a team's targets go to receivers under a 5%
  season share; the sampler's 'other' bucket carried them with no yards. They
  are now drawn at those receivers' prior-season catch rate (0.66) and yards
  per target (6.3).
- **The starter's share.** A team's passing yards equal its receiving yards to
  0.15%, but the QB who threw first keeps 96% of them on average (someone
  else also throws in about one game in five, usually a backup in garbage
  time or after an injury). His share is drawn per game from the prior
  season's grid, which is how the book settles his number.

Harness, 2024-25 (reports/yardage_harness.md, 940 starter-games):
actual/model 0.986, PIT 0.508, 18.1% outside p10-p90 -- right on average and
the right width, with no width tuning (`eff_sd_pass` exists and is off).
Beats baseline A pooled (+1.08, 95% CI +0.15 to +1.99) and in 2025 (+1.30);
in 2024 +0.86 with an interval that includes 0 (-0.55 to +2.30). Every
60-90% bucket within 3 points except Under 80-90% (16 bets, won 62.5%
against 81%) and Over 60-70% (+3.2 points, 0.2 over).

**User decision:** priced, the misses noted, the bar unchanged for every
market -- the same call as the backs in #100 (the 18-bet bucket was put to
the user; the 0.2-point miss appeared on the rerun below and falls under the
user's standing call that sub-point misses are noise). Where the gain lives:
weeks 2-4 (+4.9 yards); from week 5 the model ties the no-shrinkage version
(+0.18, interval includes 0). Mid-season it ran 4.3-5.4% high in 2022-24 and
2% low in 2025 -- watched, within the 5% limit pooled.

**The starter, from the code review.** The starting QB was the QB with the
most expected carries. The scorer's QB pool is the depth-chart QB1 plus any
QB with 20%+ of the team's carries -- exactly the running backup who would
win that contest and take the team's passing yards. `starter_qb_index` now
takes the depth-chart slot first (QB1, then QB2; a QB with no QB slot last)
and carries only as a tie-break, in the scorer and the harness alike, and the
harness grades that starter -- including a backup who starts when QB1 is out
-- instead of every QB1-slot row. QB rushing is graded on the same starter:
1870 player-weeks, not 1898 (one starter per team-game; some team-weeks had
two QB1 rows); unchanged on every shared row, and it still passes (21.9%
outside p10-p90, worst bucket 2.9 points). A posted passing line for a QB
the model does not start is logged and named in the report.

Scorer: `player_pass_yds` for the starting QB (the same starter the QB
rushing prop uses), priced from Sleeper's `passing_yards` (the primary
source, no quota); the Odds API fallback request is unchanged. Settle grades
it on nflverse `passing_yards`. The other markets' output is byte-identical to
props-v1.23 (KC@MIA: only new rows and the disclosure lines differ). Live
check: Mahomes 235 vs Sleeper 236.5; Malik Willis 162 vs 177.5, flagged WEAK
(new team).

## 2026-09-25 (106) -- the Vegas-line environment: tuned, not better; the yardage market blend in shadow

-> superseded by #134 (2026-10-01: throws 25% toward the market), #197 (2026-10-06: reopened) and #204 (2026-10-06: the backs' carries 50% toward the market).

Plan step 5, two parts.

**The market environment (`--env market_fit`).** Each team's plays and pass
rate blended between its own history (the live environment) and a
regression on its own spread and the game total fitted on the season before,
at weights 0.25 / 0.5 / 0.75 / 1.0, each paired against the live run on the
tune seasons 2022-23 (reports/market_env_tuning.md,
props/tools/pick_market_env.py). The rule was fixed before the last two
runs finished: CRPS summed over the five markets, each relative to live;
among weights not measurably worse than the best, the smallest, live
counting as 0. Best: 0.5 (4.985 against live's 5.000), but live is not
measurably worse -- on the score itself resampled by games (+0.0154, CI
-0.0020 to +0.0322) and on the tuner's per-row composite (+0.0047, CI
-0.0008 to +0.0101; the code review found this one weights receiver rows
about 7 to 1, so both are reported) -- so **the live environment stays** and
the test seasons were not read. Per market at 0.5: QB passing 1.5% better
(interval excludes 0), receptions 0.07%, receiving yards 0.25% and rushing
0.30% better, QB rushing 0.6% worse. The QB-passing gain is a
lead -- a pass-volume-only market environment would be a new design, chosen
on these seasons and read once on 2024-25. No engine change: the scorer's
output is untouched. (The docstring of `model.market_environment_fitted`
has the spread sign backwards; the code is consistent. Fixed with the next
engine change rather than cutting a version for a docstring.)

**The market blend.** Blending each yardage probability toward the book's
de-vigged number cannot be tested on 2022-25: there are no posted prop lines
for those seasons. It is learned from the settled record instead, exactly as
the TD layer is (#90): `props/blend.py` now fits
logit p = a + b_model logit(p_model) + b_market logit(p_novig) on settled
yardage calls -- receptions, receiving, rushing and QB passing yards pooled,
an intercept per book and per market -- within one engine version, printed
on the Tuesday scorecard. Nothing is priced from it; below 300 calls it
prints no weight, and with one settled week it says the out-of-sample check
needs two (it printed "nan" before, for TD too). First look, props-v1.3's
371 week-2 calls: model weight +0.12 (CI -0.68 to +0.90), market +1.24
(-0.34 to +2.93) -- one week, too thin to read.

Found on the way, and the next thing to fix: the scorecard keys every
section on the engine version, and every release so far has cut one, even
when no price moved (props-v1.24 changed no existing market's output). Week
2's calls are split across four engine versions; the blend's 300-call floor
is per version. Narrowing the engine hash to what can change a price is the
plan's listed follow-up, and it now gates both blends.

## 2026-09-25 (107) -- the record groups on the pricing model, not the whole engine tree

The problem (#106): the scorecard keys every section on `engine_hash`, a hash
of the whole `props/engine/` tree, and never pools two. Every edit -- a
docs line, a harness report's generator, an offline tuning script -- made a
new "engine", and the week-2 calls sit in four sections. The shadow blends
need 300 calls per section.

**The user agreed to the change.** `engine_hash` keeps its job: the lock pins
it, the bootstrap verifies it, and every row still carries it. A second
identity, `price_hash`, covers only what can change a price: the pricer's
scripts (`score_game.py`, `score_week.py` and everything they import or
launch, read from the source with `ast`, today 11 of 21 scripts) and every
data file under `resources/` but the `*.md` prose -- 33 of the 52 files.
`record_run` stamps both. `calls.CALL_KEY` and the scorecard use
`engine_version.model_id`: the row's own `price_hash`, else the one
`props/engine_prices.json` maps its `engine_hash` to, else the `engine_hash`
itself. `engine_prices.json` is computed from each `props-v*` tag's tree
(`engine_version.py price-map`), and props-ci recomputes every entry
(`--check`); no committed record row is rewritten. Settle writes
`price_hash` and `model_id` into the settled file; a scorecard section
names every release in it ("props-v1.21, props-v1.22 (one pricing model)").

**Measured, not predicted:** the 25 release trees are 23 pricing models --
only v1.9/v1.10 and v1.21/v1.22 merge -- because nearly every release did
change pricer code, if often without moving an output (props-v1.23's
switched-off settings are in model.py). Week 2 stays in four sections. What
changes is the future: a release that touches only docs, the harness or a
tool no longer splits the record. The rest is cadence: a pricer change
merged mid-week splits that week's slate, so the record is deepest when
pricer releases land between slates.

The call rule changes with it, so a re-settle re-elects calls wherever two
releases share a pricing model. Measured on today's record: no call changes
(week 2's releases are four pricing models; week 3 ran on one release). From
the code review: the stamp never lets the price hash cost a capture (a
pricer module that will not parse leaves the row on its engine hash, with a
warning), tags are read in release order, and changing what counts as the
price means a new `PRICE_ALGORITHM` and a regenerated map in the same change.

## 2026-09-25 (108) -- consolidation step 6: the props-only loader and xfp retired

Two deletions from the consolidation plan (section 2 and step 6), each
checked for a live consumer first:

- **The props-only chat loader** (`props/skill/`, `props/build_skill.py`,
  `props/tests/test_bootstrap.py`; PR #77). The user retired the
  nfl-prop-research skill on 2026-09-24; chat runs the one skill in
  `skill/`. Every protection the old tests pinned is covered by
  `tests/test_skill_release.py` for the one bootstrap; the absolute-path case
  moved there. The two suites' `bootstrap` modules no longer collide, so
  `pytest tests props/tests` runs in one call.
- **`manager/xfp.py`** with `scripts/xfp_eval.py` and its tests. Research
  only, no caller anywhere; its opportunity metrics (snap, target and
  air-yards share, WOPR) live in `fantasy/evidence.py`. It leaves the
  scoring allowlist, which now holds only the props engine's
  `parse_scoring`. `reports/xfp_eval.md` stays as the evidence the decision
  rests on; the script that generated it is in git history.

**Not deleted: `model_projection`.** Draft-only -- nothing in-season calls
it -- but `config.yaml` still names it as the projection source Omnibeta
drafted on, and `scripts/board_identity.py` (a byte-identity check CLAUDE.md
protects), the source-gate backtest and the tail-curve gate run through it.
**User decision:** frozen with the draft engine until August draft prep,
deleted when the draft switches to `fantasy/sources` and Omnibeta's board is
rebuilt on the external source. The registry says so (`retire_in`).

## 2026-09-25 (109) -- scheduled fantasy notifications switched off

Step 6 planned to slim Actions to props capture/settle, the Tuesday brief and
ledger grading, plus a scheduled `nfl fantasy lineup --record`. Asked which
fantasy notifications to keep -- injury alerts, waivers and weekly grading,
the game-day lineup check, scout and week-plan notices -- the user answered
"No need for these". So `weekly.yml` (hourly manager cron: planner, health,
waivers, scout, lineup, ledger, injury watch) and `gate.yml` (the 15-minute
pre-lock checks) lose their `schedule:` block and keep `workflow_dispatch`:
nothing runs or opens an issue unless dispatched by hand, and restoring the
block is the whole undo. No code is deleted -- `manager/` and `fantasy/` stay
usable from chat and the CLI. `props.yml` (captures, the Tuesday settle, the
scorecard) is unchanged. The scheduled `nfl fantasy lineup --record` is not
built; the ledger fills only from explicit `--record` runs.

## 2026-09-25 (110) -- the rest of step 6: the engine stays self-contained; settle fetches through core; the draft move waits for August

Two user decisions and one change:

- **The props engine does not import `core/`.** The capture runs the engine
  from a release tag while `core/` would come from `main`, so the engine's
  stamp would stop describing the code that priced a line. The engine stays
  one versioned unit; the plan's "props adopts core" applies to the glue
  around it.
- **Settle fetches through `core.fetch`.** Same file, same refresh rule, plus
  core's guard that an empty response never replaces the last good copy;
  `props/settle.py` leaves the fetch allowlist. The cache moves to
  `props/.cache/nflverse/` (one extra download the first time). Settle keeps
  its OWN name normaliser: it strips accents and only a trailing suffix,
  core's (`core.ids.normalize_name`) does neither and needs polars and
  rapidfuzz, which the props runner does not install -- swapping them would
  change which call joins which stat line, which is not a refactor. A test
  pins that props reaches core only through its stdlib modules. `guard.py`
  keeps its own day-cached schedule reader: it runs every 15 minutes before
  anything is installed, and caches a different shape.
- **The draft move under `draft/` waits for August**, with the frozen
  `model_projection` (#108): one change to the draft code, when it is being
  worked on anyway.

## 2026-09-26 (111) -- injuries before the start/sit answer: the injury watch, partial games, and a standing chat rule (nfl-v1.8)

From the second downloaded chat log (release nfl-v1.7). Asked Vele or Deebo,
chat answered from the lineup report and missed three injury facts until the
user raised them: Puka Nacua (Doubtful) behind the Ferguson/Fannin coin flip,
DJ Moore's game-time status, and that Moore's 31% week-2 snap share was a
second-quarter exit, which the first reply cited as role evidence. Chat then
promised to "be more aware next time" -- a promise it cannot keep, since it
keeps nothing between sessions. The fix is in the repository:

- **Injury watch** in `nfl fantasy lineup` (and in its record): each rostered
  skill player's own designation, and THIS WEEK's designations (Questionable,
  Doubtful, Out) on the teammates who move his volume -- the starting QB, a
  depth-chart 1-2 RB/WR/TE, or a top-200 Sleeper rank. Long-term IR/PUP are
  left out (already in the data; the first draft listed six SF receivers on
  IR). A teammate Out or Doubtful comes with the scenario command that prices
  his absence. Live on Omnibeta week 3: Ferguson <- Puka Nacua Doubtful, with
  the command; Moore Questionable.
- **Partial games** (`fantasy/evidence.py`): a week is compared with the
  median of the player's OTHER weeks, and the cut is 60% of it (was 40% of a
  median that included the week itself). Moore's week 2 is now marked, and
  the evidence row shows "(partial: wk 2)".
- **CHAT.md rule 8**: injuries are checked before a start/sit answer -- run
  the scenario a watch row names, check a designated player's practice
  participation and news (outside the engine, labelled) and when his status
  settles; never cite a partial game's snap share as a role change; never
  promise to remember.
No props engine change (props-v1.24 IDENTICAL).

## 2026-09-26 (112) -- the teammate-out scenario crash on pandas 3, fixed mid-week (props-v1.25)

Both downloaded chat logs showed `nfl fantasy scenario` losing its model half:
"TypeError: Invalid value 'Out (scenario)' for dtype 'float64'". The chat
container runs pandas 3.0.2 and numpy 2.4.4; this repo pins pandas 1.5.3. When
no eligible player in a game carries a designation, the injury report's status
column is all NaN, pandas types it float64, and pandas 3 refuses the string
the scenario writes into it (1.5.3 converts it silently, which is why no test
and no Actions run saw it). Reproduced in a scratch pandas-3.0.2 environment
(all-NaN fails; all-None and mixed columns do not).

Fix: the two status columns are object columns, and the Out/Doubtful/
Questionable/assumed-out logic is one tested function,
`score_game.apply_designations`; `props/tests/test_designations.py` pins it
and passes on pandas 1.5.3 and 3.0.2.

Measured:
- Under pandas 1.5.3 the fix is byte-identical, for a plain KC@MIA run and a
  Kelce-out scenario run: every output file.
- Under pandas 3.0.2 the unfixed pricer already priced KC@MIA identically to
  1.5.3 -- the betting card, ladder and player parameters byte for byte;
  fantasy points differing only in the 15th decimal place. Chat's prices match
  the capture's; the crash was the only break found.

Released mid-week at the user's call ("just fix it now"): a pricer change
starts a new pricing model (#107), so week 3's graded record shows two
sections -- the calls made before the tag on props-v1.24, after it on
props-v1.25.

## 2026-09-26 (113) -- one file when the user asks for the logs; two bugs the third log found (nfl-v1.10)

The user asked that "give me the logs" return a single file that includes the
transcript and a review of the session for issues. `python nfl.py log` now
writes `$NFL_OUT/nfl_session_<UTC>.md`: chat's review (`session_review.md`,
written by chat first), the verbatim transcript, and a table of every command
with its exit code, gate and failed or stale inputs, then the raw JSON lines.
A missing part says so. CHAT.md: a log request is answered with that one file
and a two-or-three-line summary; the review lists engine bugs, input
problems, gaps that forced work outside the engine and chat's own process
misses, each with its evidence -- and chat applies no fixes.

Chat's own review of the third session (release nfl-v1.9) found two real bugs:

- **Waiver stand pat tested the wrong row for a team behind.** Season adds
  for a team behind are ranked by upside, and the stand-pat check read only
  the upside leader's gain: Keefamania week 3 printed STAND PAT on Courtland
  Sutton's +0.7 while its table held Hunter Henry +7.4 and four more tight
  ends above the +5 threshold. `waiver.rank_adds` now puts the adds that
  clear the threshold first (by upside among them for a team behind, by gain
  for a contender) and stands pat only when none does; the stand-pat line
  names the largest gain.
- **The teammate-out scenario read "no change" for Ferguson without Puka
  Nacua**, which chat took for the engine ignoring the absence. The cause is
  different: Nacua was already Doubtful, the engine's as-posted run already
  leaves Out/Doubtful players out, so both runs priced the no-Nacua game. The
  report now says so -- the change is zero by construction, the engine has no
  with-him number, and the observed and market rows are the comparison.

Noted, not built: FantasyPros refusing chat (HTTP 403, known) is not recorded
in the manifest, so the command table does not show it; kickoff times and
lock order in the lineup report (rule 8 needed the scoreboard by hand);
start weeks per waiver add. No props engine change.

## 2026-09-26 (114) -- lock order, start weeks, a failed consensus source in the log; the review rule written down

The three items #113 left open, at the user's go-ahead:

- **Lock order in the lineup report's injury watch.** Each row now says when
  the designation settles (the inactive list, 90 minutes before that team's
  kickoff, in Pacific time) and which of the user's players AT THE SAME
  POSITION lock before then -- the players he would swap in. Live, Omnibeta
  week 3: Ferguson (Puka Nacua Doubtful) settles Sun 3:50 PM PT; Harold
  Fannin locks Sun 10:00 AM PT -- the choice comes before the news. The first
  draft listed the whole roster, defence included; position-matched is the
  answer to the question.
- **Start weeks per season waiver add.** `season_gain` can report the weeks
  a player is in the best lineup; the season table gets a "Starts (weeks)"
  column ("5, 8, 11, 13-14" for Brenton Strange's +14.4), so a season gain
  can be checked against the bye weeks it fills.
- **A consensus source that could not be read** (FantasyPros refuses the chat
  container) is now a FAILED input in the waiver and trade manifests, so the
  session log's command table shows it; before, it was only a note.

And the user's standing rule, now in CLAUDE.md: a code review after every
major piece of work, before its PR merges, not skipped for small or chat-only
changes. PRs #77-#84 merged without one; they are reviewed together with this
change before it merges.

**The review (#77-#84 plus this change), six findings, all fixed:**
- **Partial games mis-flagged a role that GREW.** Measured against all other
  weeks, a backup who took over (25%, 30%, 85%, 90%) had weeks 1-2 marked as
  exits, and rule 8 would have had chat dismiss the change. A week is now a
  partial game when it dips under 60% of the level ALREADY ESTABLISHED (the
  median of earlier weeks); week 1 is never marked. Moore's week 2 is still
  marked (31% after 77%).
- **A teammate placed on IR this week was filtered out** with the long-term
  IR list. An IR/PUP teammate whose Sleeper news is under 7 days old is
  watched (and gets the scenario command). Heuristic: news recency also
  admits a long-term IR player who happens to be in the news (live: Jonathon
  Brooks) -- one extra row beats a missed absence.
- **The scenario's already-out note** followed Sleeper's status; it now
  follows the engine: shown only when the as-posted run did not price the
  teammate (the engine reads the nflverse injury report, which can lag).
- **`nfl.py log`** reads its parts tolerating a stray byte.
- **A failed consensus source** is matched on consensus.py's exact wording
  ("<source>: <source> unavailable (<error>)"), commented there as
  load-bearing, not on any note containing "unavailable".
- A test for the rising snap series.

## 2026-09-26 (115) -- can chat reach FantasyPros? a check before any rebuild

Chat is refused (HTTP 403) by FantasyPros' KEYLESS partner feed every
session, so its rest-of-season consensus runs on two sources. FantasyPros'
official API takes the user's key -- held only in the GitHub secrets -- and
would also bring what chat has been web-searching: practice participation and
game-status probabilities. Keys cannot live in the public repo, so a new key
is the one change that needs the chat skill rebuilt (code never does; the
user asked, and was told so). Before asking for that rebuild,
`nfl.py status --probe-sources` tells which it would be. The requests are
made by `manager/fantasypros.reachability` -- the partner feed through the
real `_rows` call, the API as `_injury_page` calls it minus the key -- and
`core/probe.py` reads the answers: a bot wall (an HTML block page) or no
connection means a key would not help; the API's own no-key answer means a
key should, stated as "consistent with a missing key", never proof, since an
address block at the same gateway can answer the same way and only a keyed
call settles it. Every verdict carries its evidence (status, content type,
body excerpt). No key is sent or read; a missing key is "absent", not a
failed input. Rows go into the session log.
Baseline from the user's machine: the partner feed answers (106 running
backs); the API answers HTTP 403, application/json, {"message":"Forbidden"}
-- so chat's 403 on the feed is about the chat environment, and the API
question is what chat's own run settles.

Code review (the new rule): six findings, all fixed before merge -- the probe
first sent its own request rather than the real fetch's, read any JSON 403 as
"a key fixes it", copied the endpoints and hard-coded the season, counted a
missing key as a failed input, and recorded no evidence.

## 2026-09-26 (116) -- the FantasyPros key from the chat skill's credential file

Chat's own probe run (release nfl-v1.12): the keyless partner feed answered
this session (HTTP 200, 106 running backs -- intermittent from chat, blocked
in earlier sessions), and the keyed API gave its no-key 403. Chat also found
the gap: `manager/fantasypros._api_key` read only the environment, and the
chat bootstrap copies `credential.env` beside the props engine without
exporting anything. The fallback is in the repo, so the harness code does not
change: `_api_key` reads a `FANTASYPROS_API_KEY=...` line from that file when
the environment has none. With a key present, `status --probe-sources` makes
the one call that tells a missing key from an address block -- the API with
the key -- and reports "works with the key" or "refused WITH the key". The
key goes in the request header only; no row holds it, even if the server
echoes it back.

The user adds the key through chat, which can edit its own skill: a line in
the skill's `resources/credential.env`. What the key brings is the public/v2
injuries endpoint -- practice participation and game-status probabilities --
used today by `manager/fantasypros.injuries`; wiring it into the lineup
report's injury watch is the next step. It does NOT bring projections: the
module's own measurement stands (api.fantasypros.com/v2 answers a real key, a
bogus key and none alike), so the third projection source stays the keyless
partner feed, which chat reaches in some sessions and not others.

Code review: four findings. Fixed -- a keyed answer other than 401/403 (the
probe omits the player ids a real call sends) now reads as "the key was
accepted", not as a refusal; a quoted value in the file is the key without its
quotes; tests for quoted, commented and Windows-written lines and for keyed
400/401/403. Skipped -- calling `_injury_page` itself for the keyed probe: it
needs real FantasyPros player ids, and the probe's question is only whether
the key is accepted.

## 2026-09-26 (117) -- FantasyPros practice reports in the lineup's injury watch (nfl-v1.14)

Chat, after the user added the key to its skill: "FantasyPros API, called with
the key -- works with the key (HTTP 200 ... count 379 injuries)". So the
injury watch now carries what chat had been web-searching: each designated
player's practice participation (the week's three reports) and FantasyPros'
probability of playing, for his own row and for each designated teammate.

- `fantasy.lineup.fp_practice` asks `manager.fantasypros.injuries` about
  exactly the players the watch names -- no healthy player spends a keyed
  call -- joined sleeper -> fantasypros through the DynastyProcess id map, not
  the keyless ranking feed (the chat container reaches that only some
  sessions).
- It is an input like any other: recorded in the manifest (so the session
  log shows it), never raising; without a key the watch says in one line why
  there are no practice reports, and the manifest records nothing (a key the
  environment does not have is not a failed fetch).
- CHAT.md rule 8: quote practice and probability from the watch; web-search
  team reporting only when the row has none.

Code review: four findings, all fixed before merge. Practice reports now keep
their place (a dash for a day without one, "latest last"; a new
`practice_days` field beside the existing one, which trade radar keeps); a
watched player the lookup found nothing for says "no FantasyPros report"; a
finished lookup is read from the one success wording injuries() uses
(commented there as load-bearing), not from "failed" anywhere in a note; the
table cells are two tested helpers.

## 2026-09-26 (118) -- chat uses the engine as a tool and answers in its own voice (nfl-v1.15)

The user: the data is solid, but the answers are rigid and stiff -- "I thought
the chat would just use the engine as a tool but still answer flexibly." The
cause was CHAT.md: a fixed opening (release line, then gate line) on every
reply; the user's framework walked out loud in a fixed order; every caveat the
report printed repeated in every answer; report vocabulary quoted as-is. Each
rule answered a real miss; stacked, they turned a conversation into a reading
of the report.

The rewrite separates how chat THINKS from how it TALKS:
- The framework, the injury checks and the scenarios are still done before
  answering -- homework, not the reply's outline.
- The reply leads with the call and what decides it, matches its length to
  the question, brings chat's own judgment (news, matchup, the user's
  situation) marked as chat's, and raises a caveat only when it bears on
  this call. Follow-up questions are allowed; asking for what a command can
  read still is not.
- The release is recorded in the transcript and log, not recited in every
  reply (only on the fallback path, or when asked). A data check is announced
  only when it fails.
- Hard lines kept: never invent a number and call it the model's; never make
  a close call sound clear; injuries checked before answering; the answer in
  the reply, not a file; no betting language in a fantasy answer.
- Props: the engine's contract keeps the substance and its honesty rules;
  its full "prop guide" structure is for a full-game request, and a narrow
  question gets a direct answer in the same voice. (props/engine/SKILL.md is
  unchanged -- no engine release for a voice change.)
- The transcript's self-check now asks whether a friend who knows football
  would find the answer natural.

Code review: six findings, all fixed before merge. The important one: the
installed harness's own SKILL.md still ordered "the first line of every reply
names it", read before CHAT.md -- skill/SKILL.md now defers to CHAT.md, and
CHAT.md says it supersedes that older line an installed skill still carries
(a test pins the two agreeing). Protections the first draft loosened are back
in voice-neutral form: no home-made projections or averaged-in rankings (the
judgment is qualitative); a failed data check makes every call resting on it
conditional; an ASSUMPTION the engine made (missed weeks, a return week, a
provisional part) is always stated; a fallback or unverified release goes at
the top of every reply that session.


## 2026-09-26 (119) -- question tools: chat composes answers from small commands, not reports (nfl-v1.16)

The user, after #118: "Do you really need to make a report? Shouldn't you
give the chat the right tools and analysis at its disposal?" Right: #118
fixed the voice, but every chat command still built a whole report (seven
to ten seconds, one shape) and chat read an answer out of it. A question
like "Fannin or Ferguson?", "what if I start Kraft?", "chance Kelce gets 60?"
had no command of its own.

Built (repo only; no engine change, no new kind of number):
- fantasy/snapshot.py -- the league read once per chat session: every
  roster, every player on an NFL team with this week's weekly_blend_v0
  projection and range, the scoreboard, and the data gate as it stood. JSON
  in a session cache ($NFL_CACHE, else the temp dir -- never $NFL_OUT, the
  folder the user downloads from), reused for 20 minutes; `--fresh` re-reads; a broken
  file is rebuilt, never trusted. A follow-up takes about a second.
- fantasy/ask.py -- `fantasy player` (one or more players: owner, game,
  status with FantasyPros practice and when it settles vs who locks first,
  projection and range, usage and role, designated teammates; two or more
  add the winprob head-to-head), `fantasy swap` (P(win) against the lineup
  actually SET, never moving a locked player; without --bench every legal
  seat, best first), `fantasy roster` (mine, the opponent's, any manager's).
  A partial name resolves only when unique -- or when exactly one match is
  on the user's roster, then with a note naming the others.
- props/ask.py -- `props player` (every line priced for him, the engine's
  call and thresholds, his TD row as model/market/blend, the 'if he's out'
  scenario runs, fantasy points, the report's own paragraph on him),
  `props line` (any line off the ladder; whole numbers carry the push; a
  line the ladder lacks is bracketed, never interpolated), `props best`
  (the card in the engine's order, game or slate, or the survival picks),
  `props matchup` (the report's game frame). It runs score_game for the
  player's game when no run under 20 minutes exists, into one cache dir with
  one shared workdir, and READS the files the engine writes -- it computes
  no probability.
- The engine's honesty rules travel with the numbers: every props answer
  prints the `Rule:` lines that apply (no market tested against posted
  lines -- with the harness's calibration stated so it is not called a
  guess; TD: no fair odds, blend vs market; v0 fallback runs low; new team;
  Questionable priced as playing; WEAK/large gap = the book knows
  something). CHAT.md: follow every rule, say one when it bears on the reply.
- CHAT.md routes questions to the tools first; the reports stay for the
  whole decision (set my lineup, waivers, trades, a full game or slate).
- skill/release.py ships props/ask.py (it lives outside props/engine/), and a
  test fails when nfl.py imports a module the release leaves out.

Kept, deliberately: the four fantasy commands and the props guide are
unchanged (the scheduled runs, the ledger and the tests depend on them).

Code review: ten findings, all fixed before merge. The ones that mattered:
a partial props name ("Williams") matching the one game priced so far was
answered from it -- the cached-game shortcut now takes a full name only, and
the league-wide lookup lists every match (and two active players sharing a
full name are ambiguous, not first-wins); a clean engine run with no posted
lines read as an engine failure -- now "no book has posted props yet", and
an older log beside it is never served; a bare ValueError catch turned tool
bugs into "ASK" name questions -- only the tool's own refusals are ASK now;
CHAT.md now says outright that a narrow slate question is answered from
`props best --slate` in the engine's order, and "slate_summary in full" is
for the slate as a whole. Also: stray arguments are refused instead of
ignored, dispersion_v0's range caveats travel with a projection, and the
opponent-lineup rule is one function (lineup.opponent_lineup) for the report
and the swap tool. props/ask.season_week stays a copy of nfl._season_week:
props may not import beyond core.fetch (test_boundary).

## 2026-09-27 (120) -- props engine: the depth-chart step 10x faster, identical output (props-v1.26)

The user asked why props takes so long (the week-3 slate took 9 minutes on
the Windows host). Measured on CIN@PIT: 11 s for the game, 32 s with its two
"if he's out" re-runs; 8 of the 11 s was one step. anytime_td_v1's
current_inputs calls model.normalize_depth_charts with the whole season's
kickoffs (~550 team-weeks), and the modern-schema branch filtered the WHOLE
depth-chart table once per team-week -- 200 snapshots a team, most weeks
mapping to the same latest one.

Now: each team's snapshot times once, a binary search per team-week for the
latest snapshot strictly before kickoff, and each snapshot's slots computed
once, on first use, from its rows in table order. The legacy (<=2024) branch
is untouched.

Proof it changes nothing (the byte-identical check, CLAUDE.md):
- the function, old vs new, on the real 2026 depth charts and the season's
  kickoffs: identical CSV, row for row, on pandas 1.5.3 and 3.0.2, plus
  hand-made edge cases (a kickoff exactly at a snapshot, before any
  snapshot, a team the table lacks) -- 6.5 s -> 0.6 s;
- four games end to end from a frozen workdir and saved lines
  (--odds-snapshot): all 40 output CSVs identical except the run timestamp
  columns (snapshot_utc, logged_at_utc); every report line identical except
  timestamps. A game: 12 s -> 5.5 s;
- props/tests/test_depth_charts.py keeps the old loop as the reference and
  pins the two equal on a table built to hit the edges (it passes on the old
  code and the new).

A pure speed change still moves the pricer's price_hash, so the scorecard
starts a new pricing-model bucket at props-v1.26, though it prices
identically to props-v1.25 (above). The two stay apart: `scorecard.py
--pool` would pool EVERY engine version, not these two, so it is not the
tool. If the v1.25 bucket ever needs merging, it is an explicit mapping of
the two price hashes, recorded here first.

Review: five findings, all fixed -- the locks bumped (props-v1.26,
nfl-v1.17); the pooling advice above corrected; the starter-depth list is
one constant for both schemas (STARTER_DEPTH), so the backtest seasons and
the live one cannot drift; the equivalence test gained a row with no team;
the engine contract's "45 s cold" slate claim replaced by the measured time.

## 2026-09-28 (121) -- chat ran the vendored nfl-v1.0 for two days: the harness never unpacked props/ask.py (nfl-v1.18)

The user's week-3 defense log opened "VENDORED FALLBACK (04ccdab). Could not
reach nfl-v1.17 (hash mismatch: missing props/ask.py)". Cause: the installed
skill unpacks a release with ITS OWN copy of skill/release.py, frozen when
the user built it (nfl-v1.0 rules: core/, fantasy/, draftkit/, manager/,
props/engine/, leagues/ and a few files). #119 added props/ask.py to the
repo's rules only; the installed bootstrap skipped it, the lock check found
it missing, and every chat since nfl-v1.16 ran nfl-v1.0 -- no question
tools, no FantasyPros practice data, none of v1.1-v1.17. Our own tests
passed because they test the repo's rules, not the installed ones.

Fixed without a reinstall:
- the props tools move to core/props_ask.py, inside a directory the v1.0
  harness already unpacks (props may still reach core only via fetch,
  manifest and scoring; this module is core, so the boundary is unchanged);
- tests/test_skill_release.py pins HARNESS_RULES (the v1.0 rules) and fails
  when any release file falls outside them -- the check that would have
  caught this;
- replayed: the nfl-v1.0 bootstrap and release.py, run on the v1.17 tarball,
  reproduce "missing: props/ask.py"; on the v1.18 tree they unpack 183 files
  and verify against the lock.

For the next skill build (optional, whenever the user rebuilds): the
bootstrap now unpacks exactly the files the LOCK names, not its own frozen
rules, so a rebuilt harness can never fall behind the file set again; and a
rebuild refreshes the vendored fallback, still nfl-v1.0.

## 2026-09-28 (122) -- stream waivers: the adds were hidden, the week was over, and the units were wrong (nfl-v1.19)

Second finding from the user's week-3 defense log: `fantasy waiver --pos DEF
--horizon stream` printed an empty table and chat concluded "the engine does
not score team defenses", then built its whole recommendation from web
articles. The engine does project defenses; three bugs hid it:
- rank_adds listed only gains above 0.05 -- season POINTS in a season run,
  but five percentage points of P(win) in a stream run, whose own stand-pat
  line is one point. Every stream table since the command existed hid the
  +0.5..+5-point adds. Now MIN_LISTED per horizon (stream 0.005, the lineup
  command's noise floor; season 0.05).
- On a Monday the "current week" is the one ending: 1 of 16 week-3 games
  left, so every add read as zero. With fewer than half a week's games still
  to kick off and no --week asked, waivers evaluate the next week and say so
  (**Week:** line; decision_week, environment.games_left).
- With no opponent lineup set the stream gain silently fell back to points
  and printed x100 as "pp". The opponent now comes from
  lineup.opponent_lineup (set lineup, else best by mean); a true no-opponent
  week labels its gain as points.
Also: a defense shows its name (Sleeper's table has no full_name for one),
an add names the starter it replaces (the cut can be him instead, same
P(win) this week), and a missing range reads "no measured range", not 0.0.

On the week-3 data (omnibeta, week 4): Chicago +1.1 pp, New Orleans +0.8,
Giants +0.5 over the Bengals -- chat's outside-the-engine list (Tampa Bay,
Browns, Colts) did not include one of them. CHAT.md: an empty table is not
"not covered"; defenses and kickers are projected (no range); follow the
Week line; outside reads sit beside the engine's ranking, labelled.

Review: seven findings, six fixed. The roll never passes the league's last
week and a scoreboard it cannot read means no roll, not a crash; when next
week's matchup is not published (or synced) yet, the report stays on this
week and says so; a stream week with no opponent stands pat on one projected
point, not on "1 percentage point of P(win)"; the replaced starter comes from
the lineup actually SET, at the add's position. Skipped: the roll reads the
league twice (about 2 s, Mondays and Tuesdays only).


## 2026-09-28 (123) -- the skill's description covers what the release answers (nfl-v1.20)

claude.ai decides whether to use a skill from its description. skill/SKILL.md
still described nfl-v1.0: "start/sit ... waiver targets at RB/WR/TE ... how a
player projects if a teammate is out" -- no trades, defenses or kickers, no
head-to-head or what-if questions, no "chance he clears a line". A question
outside it may never reach the engine. The description now lists every kind
of question the release answers (697 of the 1024 characters allowed), and a
test pins the length and the main triggers. The credentials paragraph names
the FantasyPros key. skill/SKILL.md is not in the release, so the release
hash is unchanged; the lock moves to nfl-v1.20 so the rebuild prompt can
clone a tag that holds the new SKILL.md.

Review: the first rewrite put "decision: how" in the unquoted YAML
description -- a nested mapping to YAML, so the frontmatter would not parse
and the rebuilt skill would be refused. The colon is gone, and the test now
parses the frontmatter the way the uploader does.

## 2026-09-28 (124) -- every player is shown among his teammates (nfl-v1.21)

The user: a player asked about -- on waivers or anywhere -- should be seen
relative to his teammates, snap share, WOPR and the weekly trend. An add's
value is his place in his team's pecking order and its direction, which a
line of his own averages cannot show (a 20% target share as the clear WR2
behind an injured WR1 is not a 20% share as the fourth option).

evidence.team_context: the player's position group on his CURRENT team --
receivers WR and TE together (they share targets), backs together (carries);
none for a QB, K or DEF -- with each metric for the team's last four games
(receivers: snap %, target share, WOPR; backs: snap %, carry share, target
share), inside-10 volume, partial games and the noise_bands_v0 role flag,
all from the same usage table and evidence_for as the player's own line,
restricted to this team (a traded player shows only his weeks here). A week
the team played and a player did not is a gap, never a zero. Sorted by the
last two weeks of the lead metric; the asked-for player is always kept.
Shown by `fantasy player` (always, via for_sleeper(team=True)) and under the
top three adds of `fantasy waiver`; CHAT.md tells chat to frame a player's
role this way and show the table when it makes the point faster. Props are
unchanged: the props engine's own role paragraph already travels with its
answers, and props may not import the fantasy code.

Early-season caveat stays as it is: three games per player, so the role flag
reads INSUFFICIENT_SAMPLE until week four; the table shows direction.


Review: six findings, all fixed. A played week whose snap count is missing
(snaps publish after play-by-play) read '-', "did not play" -- now '?',
from a per-week `played` flag; a teammate with no id-map position but a
share of the volume was dropped -- kept, marked "?"; the header named a week
range over games, hiding byes -- it lists the weeks; role-change text printed
WOPR x100 as a percent; the table gained the season level of the lead share;
a test's cross-module import no longer assumes tests/ is a package.

## 2026-09-28 (125) -- fixes from the first full nfl-v1.21 chat session (nfl-v1.22)

The user's session log (40 commands, gate PASS throughout, the question tools
used as intended) and chat's own review turned up seven things, fixed as
engine output -- a check chat does not have to remember -- not as new rules:
1. Waivers named only the top 12 adds; chat, told "not in the table =
   outside the pool", said Sutton was not scored (he was the 13th). Every
   other improving add is now named under **Also scored**, with the count
   scored and the pool rule; CHAT.md's "outside the pool" rule reads it.
2. Chat answered several Ferguson questions before finding Fannin on the
   bench at 10.8 vs 6.2 (+6.3 points of P(win)). `fantasy player` on one of
   my starters now lists the bench players who could take his seat and
   project higher, with the swap's P(win) and the command.
3. Mike Evans read "Out, 0" from the in-game tag while news said
   day-to-day. A status zero with no practice report this week now says it
   takes Sleeper's tag at face value and may be Sunday's tag.
4. A head-to-head of two finished games printed "100% ... +8.9" (the final
   scores). All-final pairs now print the scores; a mixed pair names which
   player is already final.
5. On Monday `fantasy player` answered for week 3 while `fantasy waiver` had
   rolled to week 4. The roll (environment.decision_week) now serves both,
   and every question-tool answer carries the **Week:** line.
6. Chat read nflverse CSVs by hand for box scores and "points without TDs".
   fantasy/boxscore.py: `fantasy player` prints the game log (the position's
   box score columns, league-scoring points and points without touchdowns)
   and last season in per-game terms.
7. Most transcript entries said "(as sent below)". `nfl.py log` now counts
   placeholder or empty replies and puts the count at the top of the file.

Review: five findings, all fixed. The Out-tag caveat is a Monday/Tuesday
one (it printed all week without a practice report); the transcript check
stops at the next entry, not at a heading inside a reply; adds that improve
the lineup but have no eligible cut are named, not folded into "no gain";
game-log points say which league scoring keys they cannot count (yardage
bonuses and the like); bench options are tested with locks and without an
opponent.

## 2026-09-28 (126) -- a player's season value in `fantasy player` (nfl-v1.23)

The last gap from the 2026-09-28 session: for stash and hold questions chat
read full-season consensus totals from data/cache/core/consensus by hand.
The snapshot now carries the waiver command's own consensus (Sleeper, ESPN,
FantasyPros, rescaled onto one season basis; its 12-hour cache; failures
recorded like the waiver's) for every player in it, and `fantasy player`
prints a *Season value* line: points a game (total / 17, the waiver's rate),
the full-season total and each source's number, with the rescale caveat. A
consensus failure is a note and an empty table, never a failed snapshot; an
older snapshot file without the field still loads. CHAT.md: quote it, never
the cache.

Review: three findings, all fixed. The consensus is built before the gate,
as in the waiver command, so a failed source counts against "inputs not
stale" in both; the line names a source with no number for the player; the
rescale caveat prints once per answer, not once per player.

## 2026-09-29 (127) -- chat may use tables and report language; it may not paste the output (nfl-v1.24)

The user: "I don't mind seeing tables and report language, as long as it's
not a direct copy and paste of a generated artifact; chat should have the
freedom to show the necessary data, explain analysis, and form logical
arguments and recommendations." #118 had over-corrected: it banned report
vocabulary and fixed structure outright. The line is copying, not form.
CHAT.md now: lead with the call, then make the case -- show the data that
carries the argument (tables, side-by-side numbers, trends) and the terms of
the trade when they make the point, explained once if not obvious; length
and structure follow the question, headings allowed. The one forbidden shape
is the tool's output handed back: pasted report text, or a table dropped in
untouched and left to speak for itself. A command's table can be the
evidence when cut to what matters and interpreted. The hard lines are
unchanged (engine numbers only, close calls kept close, assumptions stated).

Review: the no-copy rule collided with the props engine contract, which
requires a full game guide or slate breakdown to reproduce its bet card and
slate summary in full. CHAT.md now names that exception: an artifact the
user asks for is reproduced as the contract requires, with the analysis
around it; a test pins it.

## 2026-09-30 (128) -- the full weekly stat line, and full data in every player answer (nfl-v1.25)

The user's 2026-09-30 session (Wan'Dale Robinson): chat trimmed the answer
to four teammates and three usage columns, following v1.24's "cut to the rows
and columns that matter"; the user asked twice for "the full stats" and then
set the standard: "I like to have the full data and a detailed analysis and
narrative that doesn't just restate the data." And chat had to pull air
yards, aDOT, YAC and first downs from nflverse outside the engine, because
no command printed them.
- fantasy/boxscore.stat_line: ONE table per player, a row per game and a
  season row -- the engine's usage (snap %, target / carry share, air-yard
  share, WOPR) beside the box score (receivers: targets, receptions, yards,
  air yards, aDOT, YAC, first downs, TDs; backs: carries, yards, YPC, rushing
  first downs, TDs, receiving; QBs: attempts, completions, yards, air yards,
  TDs, INTs, sacks, rushing) and league-scoring points with and without TDs.
  `fantasy player` prints it in place of the bare game log. The "not
  counted" note lists only offensive scoring keys (it was listing every
  kicker and defense key).
- CHAT.md: the full data every time -- the stat line and team context
  tables in full for any player answer, every player's in a comparison,
  never trimmed for length -- and then an analysis that interprets and
  never restates the tables. This replaces v1.24's trimming rule (#127),
  which read as "show less". The full prop guide exception is unchanged.
- Waivers name the scored players who add nothing (**Scored, no gain for
  your lineup**), so "not evaluated" and "no gain" are told apart; chat said
  Robinson "scored no gain" without knowing which.


Running backs, at the user's request the same day ("do the equivalent for
running backs, with the data appropriate for an RB"): the back's line is
snap %, carry share, target share, carries and targets inside the 10 (the
goal-line role, from the engine's usage, summed in the season row -- a
count, not a share), carries, yards, YPC, runs of 10+ yards, rushing first
downs, rushing EPA per carry (how well the carries went, not only how many),
rushing TDs, targets, receptions, receiving yards, yards after catch and
receiving TDs. Receivers gain inside-10 targets per week.

Review: five findings, all fixed. CHAT.md's team-context bullet still said
"show the table, or the rows that matter" -- it now points at the full-data
rule; the stat line showed only the last six games while the season row
summed all of them -- every game is a row now; "st_" was dropped from the
not-counted filter (st_fum_rec / st_ff can score an offensive player); the
"question tools answer in a few lines" wording is gone; a test pins a
mid-season trade and the rows adding up to the season row.


## 2026-09-30 (129) -- season-ending injuries, the cut rule's volume test, the keep list, roster room and byes (nfl-v1.26)

From the 09-30 05:50 session log (13 engine items; chat caught most of them by
hand, which is the job the engine should do).

- **Season-ending injuries.** A player on IR or Out whose injury detail
  (Sleeper's injury_body_part) names an ACL or an Achilles misses the rest of
  the season in waiver and trade (`waiver.season_ending`, SEASON_OUT). The
  four-week IR minimum ranked De'Von Achane ("Knee - ACL") the top season add
  in both leagues, back week 8. Questionable or PUP with the same detail is a
  player recovering from an old tear and keeps the old rule. The waiver report
  now names every injured add and what was assumed ("out for the season", or
  "back week N, the NFL minimum -- check the news").
- **The cut rule needs volume, and flags instead of refusing.** An established
  role is 60%+ snaps AND a target share of 15%+ (WR; 12% TE) or a carry share
  of 30%+ (RB), with neither a role change beyond noise downward nor a last
  game under 3/4 of the earlier ones. Snaps alone protected Xavier Worthy (83%
  snaps, 9% targets, falling 24 -> 16 -> 9); the user: the engine should not
  refuse just because of snaps. A bench player with the snaps but not the rest
  is eligible and the bench table says why. The share thresholds are
  PROVISIONAL, typed, not measured -- like the 60% they sit beside.
- **The keep list** (`fantasy: keep:` in leagues/<name>.yaml, names or ids):
  never proposed as a cut by waiver, never the overflow cut in trade. Emmett
  Johnson (both leagues) and Kaelon Black (Omnibeta), the user's handcuffs /
  trade chips, which every waiver run had offered as the drop.
- **Roster room** (`league.roster_room`): open active spots and empty IR slots
  from the platform's own slot assignment (Yahoo selected_position, Sleeper
  reserve), and the active players IR-eligible to move there. With room, an
  add is priced with no cut first (a tie goes to no cut); each row assumes it
  is the only add.
- **Byes**: the player tool's header, and a bye calendar at the end of the
  waiver and lineup reports (`environment.bye_weeks / bye_calendar`).
- Smaller: the season value line flags sources that disagree widely (top 2x
  the bottom AND 30+ points apart, PROVISIONAL -- Gordon: Sleeper 22, ESPN
  152); a scenario's `--out` name resolves on the `--player`'s team first
  (Jefferson beside Addison is Minnesota's); a lineup for a future week says
  its injury statuses are today's.

Not done, and why:
- **Now-or-never waiver timing** (Gordon and Allen gone after this week) and
  **how long a borrowed role lasts**: both need a probability the engine does
  not have (claim competition, a teammate's return date). The report already
  names the teammate a role was borrowed from; the gamble stays chat's
  labelled judgment.
- **Multi-player free-agent swaps** (`trade --give A,B --get C,D` with free
  agents): the waiver arithmetic is one-for-one; a two-for-two needs the
  season_gain loop over pairs. Worth doing when it recurs.
- **An in-game split command** (a player's usage before and after a teammate
  left mid-game) and **partial games in the scenario's observed split**: both
  need play-by-play exit times; the partial-game marker already tells chat a
  game is mixed.
- **Reconciling Sleeper with the props scenario model**: they are different
  models; the waiver gain uses the weekly projection (Sleeper blended with the
  market) and the scenario report says which it prints.

Review: nine findings, eight fixed. A schedule that cannot be read now says so ("bye calendar
unavailable", recorded FAILED in the manifest) instead of printing "no byes left"; a partial
last game (an in-game exit) no longer reads as a falling share; roster room ignores Yahoo NA slots
and Sleeper taxi players; the no-cut line names the keep list; waiver.byes_by_team derives from
environment.bye_weeks (one bye rule); the suite stubs the schedule read (conftest) and no longer
pins the user's keep-list names. Not fixed: an IR player rehabbing an OLD ACL is also read as out
for the season -- the injury feed carries no date to tell them apart (Achane's start date is
empty too); trade's assumption line now says to pass --back for him.

Tests: tests/test_log_fixes_0930.py (23).


## 2026-09-30 (130) -- Sleeper trending adds and drops: the waiver timing signal (nfl-v1.27)

The user, on #129's "now-or-never timing needs a probability the engine does
not have": "you don't need a probability engine for waivers, can't u see the
trending ones on Sleeper". Yes. Sleeper publishes trending adds and drops
across all its leagues over the last 24 hours (`/players/nfl/trending/add`,
`/drop`; the old auto-manager brief read it, the decision commands never
did). Ollie Gordon: 6.4M adds the day this shipped; Braelon Allen 2.8M;
Kenyon Sadiq 2.5M; Achane the top drop.

- `core.fetch.sleeper_trending` (an hour's cache, manifest-recorded);
  `fantasy/trending.py` loads both lists, ranks them, formats counts.
- Waiver: an *Adds 24h (Sleeper, all leagues)* column with the rank; a
  **Likely gone after this waiver period** line naming the scored adds in the
  top 25 -- "their gain above is what each is worth; this line is only
  whether you can wait"; up to 25 trending adds join the scored pool, so the
  player everyone is claiming is never "outside the pool"; *Drops 24h* on
  the bench table. Trending unavailable is said, never shown as no one
  trending.
- `fantasy player`: a *Sleeper trending* line (adds and drops, rank, "likely
  gone" for a top-25 add).
- CHAT.md: timing is the trending count, value is the gain; for a
  likely-gone add the call is "claim now against who he replaces, or accept
  he is gone".

A count, not a probability: it is NFL-wide, not this league, and the top-25
cut is Sleeper's own list length, typed, not measured. #129's deferral of
"now-or-never timing" is closed by this; role duration stays open.

Review: six findings, four fixed -- a stale copy (the hourly refresh failed
and core.fetch served the old file) is now said in the report and the player
line instead of passing as "the last 24 hours"; "likely gone" is not said of
a player already on a roster; CHAT.md says "unlikely", not "will not"; the
record's likely_gone is the same scored set as the report's. Not done: the
manager's own trending fetcher (manager/waiver_brief.py) still duplicates
core.fetch.sleeper_trending -- the Actions path, a separate release.


## 2026-10-01 (131) -- engine docs corrected: the opponent adjustment and the rushing entry (props-v1.27, nfl-v1.28)

Found while answering "is the model using the Steelers' defense this year?":
two engine documents described code that changed weeks ago. Docs only --
the price hash is identical (1df22e40...), so the record does not split.

- `methodology.md` section 4 said the opponent adjustment used PRIOR-season
  efficiency. The scorer builds it from the CURRENT season's play-by-play
  (weeks 1 to N-1) and never reads the priors' opponent table. Corrected,
  with what that means early in a season (three games keep about a third of
  a defense's difference from league).
- `model_registry.md` `rush_yds_v0` still said "Test: NONE", "QB rushing
  excluded" and "no opponent run-defense adjustment" -- superseded by rounds
  10 (the yardage harness), 12 (QB rushing priced; yards per carry adjusted
  for the defense, kept because dropping it worsened CRPS).

Left as is, recorded here: the comment above step 4b in `score_game.py`
still describes the round-5 "near-no-op k0_opp=1000" setting; the code below
it uses k0=150. Fixing a comment in a pricer script changes the price hash
and would split the record mid-validation, so it waits for the next real
pricing change.

Review: four findings, all fixed -- methodology sections 5 (the round-11 width
settings and the QB markets were missing) and 10 (still citing the pre-joint-sampler
calibration table as current) were stale too; the header now names the models it
covers and defers to the registry; the registry says why rushing stays PROTOTYPE
(no promotion package filed) and points the right way to rounds 10-12.


## 2026-10-01 (132) -- last season's defense as the opponent prior: measured, does not ship

The first of the "can do now" model improvements (the user picked it: "go").
Today each defense's efficiency multiplier is shrunk toward league average;
the alternative shrinks it toward a fraction C of last season's own shrunk
ratio, from the table build_priors.py already writes and the scorer never
read. Built behind `model.OPP_PRIOR_CARRY` (0 = today, byte for byte, unit-
tested) and run on the yardage harness at C = 0, 0.25, 0.5, 0.75, 1.0.

Decision rule fixed before the results: pick C on 2022-23, ship only if on
2024-25 it is no worse on catches, receiving and rushing yards, one gain has
an interval excluding zero, and the width/calibration checks still pass.

Result: no setting clears it. Every paired difference, tune and test seasons,
weeks 2-4 and 5-18, has a game-block interval that includes zero; the
largest point estimate is 0.16% of the score (early-season receiving yards,
tune) and early-season rushing on the test seasons leans worse. Table and
reading in `reports/opp_prior_carry.md`.

Not merged: the code stays on branch `props/prior-defense` (6c8db71). Merging
it at C = 0 would change no price but would change the price hash (a pricer-
script edit), splitting the prospective record the user is accumulating for
the sportsbook validation -- for a switch that is off. The registry gets a
round-14 entry with the next engine release that changes a price.

Side finding, recorded so nobody re-derives it: the C = 0 run reproduces the
committed reports/yardage_harness.md -- rushing yards does NOT pass today
(calibration 0.034 against 0.03) and QB passing yards does NOT (a clear gain
in 2025, not in 2024; its 0.181 bucket is 16 cases, Under at 80-90%, the one
round 13 flagged). Round 11's "all three pass" predates rounds 12-13, and
the card's "rushing yards ARE calibrated" rule line overstates rushing by
that much.

Review: three findings -- the QB passing per-season claim was wrong (fixed
above); the 0.181 gap equalling the 0.181 width looked like a mis-wired
column and is a real 16-case bucket (no change); the props rule line now
qualifies rushing and says passing yards do not pass the harness.


## 2026-10-01 (133) -- the backs' carry shares rescaled toward a realistic total (props-v1.28, nfl-v1.30)

The second "can do now" item, chosen from the harness's own defect list: the
running backs ran ~4% above their rushing projection on 2024-25 (5.5% early,
BIASED), and rushing yards missed calibration. #103 tried a full-strength
proportional rescale on 2025-09-25 and did not ship.

- Diagnosed on 2022-23 only: the miss tracks how far the priced carry shares
  miss a realistic total, and the #2 backs carry most of it.
- Hypothesis tested and WRONG: putting the correction on the #2 backs alone
  (new setting rush_norm_lead 0) scored worse than no rescale. The tuner chose
  half strength, proportional (rush_other_share 0.12, strength 0.5, lead 1.0).
- First verdict run: rushing clearly better, but QB rushing lost its PASS --
  the rescale removed the sampler's trimming of the QB in overshoot games (+2%
  on QBs who already ran hot in 2024-25). Fixed structurally: the QB keeps
  exactly the share the shipped sampler gives him. Re-tuned on 2022-23 (same
  pick). DISCLOSED: 2024-25 had been seen once for this family before the guard.
- Guarded verdict vs props-v1.27: rushing yards +0.243 CRPS on 2024-25
  (+0.092, +0.392), weeks 5-18 +0.309 (clear), weeks 2-4 noise; 2026 weeks 2-3
  (never tuned or diagnosed on) +0.219, same direction, within noise; QB
  rushing -0.001 (unchanged), other markets identical. Rushing still misses
  calibration (0.034 -> 0.032). QB rushing's calibration flag moved 0.029 ->
  0.039 on stream noise with identical projections -- a harness fragility
  (pass/fail at a threshold flipping on draw noise), recorded in
  reports/rush_lead.md, not fixed here.
- The user's call (two decisions, asked): fix the QB leak first; then ship,
  released Friday 2026-10-02 morning so Thursday's game stays on one engine and
  all of Sunday is priced by the new one. The pricing model changes, so the
  prospective record starts a new bucket from that release.

Two items from the defect list dropped on measurement, not opinion: early
receiver over-projection flips sign by season (2022-23 under, 2024-25 over --
league variation, not a model defect); early QB rushing running hot appears
only in 2024-25 (2022-23 weeks 2-4 at 0.973), so no tune-season evidence
exists to fit a fix to; checked again as 2026 weeks accumulate.

Tests: props/tests/test_rush_lead.py (rescale math, the QB's sampler share in
every combination, tied leads, validation, the shipped settings, and that the
scorer and the harness hand the rush simulator the same inputs).

Review: five findings, all fixed -- reports/yardage_harness.md re-rendered
from the guarded verdict run's saved results (the harness grades the shipped
settings, so the report of record now matches the model that prices); tied
lead backs share the lead weight (argmax took the first listed; no effect at
the shipped 1.0); #103's mode is commented as lacking the QB guard; the
report's live-check range corrected; a parity test pins both call sites.

Also in this release, owed since #106 ("fixed with the next engine change"):
`model.market_environment_fitted`'s docstring said negative = favoured; the fit
and every caller use positive = favoured. Its unused `implied_points` field had
the same sign flip ((total - spread)/2); now (total + spread)/2. No caller reads
it, so no price moves.


## 2026-10-01 (134) -- pass volume nudged toward the market (props-v1.28)

#106's lead, built: the market's fitted environment moves a team's PASS volume
only (targets blend 25% toward the fitted plays x pass rate; carries keep the
history). Tuned on 2022-23 at weights 0.25 / 0.5 / 0.75 / 1.0.

The pre-set rule (#106's: the smallest weight not measurably worse than the
best on the combined score, 0 counting) picked 0 -- the combined-score tie test
is the one #106's review found weights receiver rows ~7 to 1. At 0.25 each of
catches, receiving and QB passing yards was clearly better than no change on
its own. Asked, the user chose a per-market rule (the smallest weight where
every affected market is clearly better: 0.25), DISCLOSED as set after the
tune results, with 2024-25 read once: QB passing +0.298 (+0.085, +0.481),
catches +0.001 (+0.000, +0.002), receiving yards +0.012 (noise), rushing
untouched; 2026 weeks 2-3 positive on every market, none clearly.

## 2026-10-01 (135) -- fixed shrinkage constants for yards per target and catch rate (props-v1.28)

Found while testing the receiver yardage shape (#5 on the improvement list,
which itself measured fine: widths right at every depth). The per-season fit of
the shrinkage constants (build_priors.py: weeks 5-8 of one season, a 5-2560
grid) swings by 4x: yards per target 160 / 640 / 160, catch rate 320 then 40.
The 640 year had the worst error (least efficient receivers 18% under, most
efficient 10% over). Fixed at 80 (yards per target) and 40 (catch rate) --
the rule, set before the grid: among settings tied with the best on 2022-23,
the smallest change from today. The yearly fit was measurably worse than the
best. Held out (2024-25, read once): receiving yards +0.019 (+0.001, +0.036),
catches 0.000, QB passing +0.079 (noise; weeks 2-4 +0.36, clear); calibration
better on catches and receiving yards. Smaller than on the tune seasons
because 2024-25's fits happened to be sensible -- insurance against the bad-fit
year as much as a gain. The live 2026 fit is 160, so it halves today's pull.

The user's call: rounds 15, 16 and 17 ship together on Friday 2026-10-02 so the
prospective record splits once.

The combined release, checked on all four seasons with the shipped settings,
against props-v1.27 on 2024-25: catches +0.002, receiving yards +0.032, rushing
yards +0.243, QB passing +0.356 (all clear), QB rushing -0.001; 2026 weeks 2-3
positive on all five. The passing changes add up (no bad interaction). QB
passing now beats the naive baseline in both test seasons (it did not in
2024) and still misses one calibration band by a point.
reports/yardage_harness.md re-rendered from this run.

Review (rounds 16-17): five findings, all fixed -- the report's volume label
now says the throws are 25% from the market fit; methodology section 2 no
longer says the volume ignores game script; a game whose spread/total cannot
be fetched says so in its report instead of silently dropping the pass blend;
backtest --help states what the defaults now include (and how to reproduce a
pre-v1.28 run); --env market_pass defaults to the shipped 0.25, not 0.5.


## 2026-10-01 (136) -- target share's shrinkage fixed too (props-v1.28)

"Keep going": a residual sweep of the round-15-17 model, cut by segment, kept
only misses in the same direction in both tune seasons. Receivers with the
lowest target share so far ran 11-15% above projection (1,448 player-games) --
the per-season target-share fit was 20 and 40 for those seasons. Fixed at 80
(rule set before the grid: best on 2022-23, ties broken toward this season's
live 80). Tune: 80 best, 40, 160 and the fit measurably worse. Held out once:
catches +0.003, receiving yards +0.025 (both clear), QB passing noise. 2026
weeks 2-3 identical to the decimal (this season's fit is 80): no 2026 price
moves, so it rides Friday's release at no extra record split -- flagged to the
user for veto before the merge.

Also found by the sweep, not acted on: QB passing over-projected in weeks
13-18 (~8%, both seasons) and for away teams (~5%); WR2 catches ~5% high.

## 2026-10-01 (137) -- QB passing scaled by implied points: measured, not shipped

-> superseded by #197 (2026-10-06: reopened) and #199 (2026-10-06: round 38 ships the implied-points scale, exponent 0.2).

The sweep's biggest miss: QB passing 19% high for teams implied <= 18 points,
6-7% low at 25+ (receivers barely). DISCLOSED: 2024-25 was printed while
reading the shape. Tested (implied / 22) ** beta on the QB's yards: on
2022-23 beta 0.5 was +0.49 CRPS within noise (tied with off), 1.0 and 1.5
clearly worse, so the rule -- the smallest beta among ties, 0 counting -- keeps
it off. Likely reason: scaling the whole distribution double-counts what the
model already has on good and bad offenses; the matching design is a benching
/ blowout-exit risk that depends on implied points, to be judged on fresh 2026
games since 2024-25 has been seen. Code kept at tag archive/props-pass-implied
(a tag, so no CI run; the unmerged branch earlier tonight sent a failure email).

The release as shipped (rounds 15-18) against props-v1.27, held out 2024-25:
catches +0.005, receiving yards +0.057, rushing yards +0.243, QB passing +0.393
(all clear), QB rushing -0.001. reports/yardage_harness.md re-rendered from it.

Review (round 18): three findings, all fixed -- a fixed share constant now
carries its goal-line constant along (build_priors.py's ratio; this season's
80 -> 5 unchanged, and the yardage harness does not read goal-line shares, so
no reported number moves); the rule line says two QB passing bands miss by
under a point; the report's title names round 18.


## 2026-10-01 (138) -- touchdowns: the deep split of long receiving TDs, measured, not shipped

Asked for touchdown low-hanging fruit. A residual sweep of the shipped
anytime_td_v1 on 2022-23 (misses in the same direction in both seasons) found
backs priced 10-25% scoring 25-35% less than predicted; by channel, the cause
looked like long receiving TDs (targets beyond the 20): backs credited with ~2x
their actual, receivers ~30% short, because the channel prices every target
there alike. Tested the v1.3-style fix -- split those targets and TDs at
nflverse's own deep cut (15 air yards), no fitted parameter -- with the bar set
before: log loss better in both recent eras, one clearly, 2018-19 not worse.

Result: flat everywhere (2022-23 -0.0003, 2024-25 +0.0001, 2018-19 -0.0001, no
interval excludes zero). Position levels move toward actual in every era (RB
down, WR up) but the best backs overshoot low (45%+: 0.498 vs 0.541 on
2024-25), and the 10-25% back over-prediction mostly is not there in 2024-25
(0.167 vs 0.159) -- partly an artifact of the tune seasons. v1.3 shipped with a
similar profile on the "adds information" argument; this one was held to the
stricter pre-set bar and does not clear it. Code: tag archive/props-td-deep-split
(it also derives the backtest's pass channels from the channel set instead of a
hard-coded tuple -- worth keeping if the split is ever revisited).


## 2026-10-02 (139) -- QB rushing scaled by the passing exit draw: measured, not shipped

Asked how to get the three failing yardage markets to pass. QB rushing's misses
were Overs priced very high (80-90%: model 84.4%, won 80.5%; 90%+: 93.4% vs
88.5%), read as missing early exits: QB passing draws a starter share (last
season's grid of benchings, injuries, blowout pulls) and QB rushing did not.
Tested, no parameter: the starter's rushing scaled by the SAME per-simulation
share draw (model.QB_RUSH_EXIT). Rule set before the run: QB rushing not clearly
worse on 2024-25, its calibration check passing, 2026 not clearly worse.

Result on 2024-25: calibration WORSE (worst band 0.039 -> 0.045; the 90%+ Over
band fixed, -0.049 -> -0.021, but 80-90% Overs -0.045 and 70-80% Overs +0.036);
CRPS +0.029 (noise); level 0.953 -> 0.997. Tune seasons: level 1.051 -> 1.097
(worse; QBs there were already under-projected). The draw mostly shrank every QB
~4%. The 80-90% miss is likelier scramble variance in full games than exits --
the next try is the QB's own rushing width (eff_sd_qb / share_conc_qb, tuned in
round 11), not an exit draw. Code: tag archive/props-qb-rush-exit. No engine
change; props-v1.28 stands.


## 2026-10-02 (140) -- the three calibration misses: QB rushing width and efficiency drift, both measured, neither shipped

Continuing #139 ("how do we get the rest to pass").

**QB rushing width (round 21).** The extended grid (share_conc_qb 80/40/20/10 x
eff_sd_qb 0.15-0.6) on 2022-23 chose share_conc_qb 40 (width 0.200 from 0.214,
best CRPS; much wider settings clearly worse). Read once on 2024-25: the bands it
targeted pass (Over 90%+ -0.049 -> -0.013, Over 80-90% -0.039 -> -0.028) but
Over 60-70% breaks (+0.008 -> +0.045); worst band 0.045, CRPS +0.006 (noise).
Not shipped. Code: tag archive/props-qb-width.

**Efficiency drift (the "fix 2" idea).** Measured before building, on the shipped
model's own results: does a market's season-to-date actual/model ratio predict
the next week's? Rushing yards corr +0.10, QB passing +0.30, receiving yards
-0.26; scaling each week by the to-date ratio made the level error WORSE for
rushing (0.0068 -> 0.0071) and receiving (0.0047 -> 0.0054), flat for passing.
Season-level drift is real but not catchable in-season. Not built.

**What three failed attempts (#139, both above) say.** Every change moved the
misses between bands instead of removing them. Each band holds ~500-900
synthetic lines that reuse the same games several times, so a band's realised
rate carries roughly +/-1.5-2 points of sampling noise against a 3-point
tolerance, over 8 bands per market. The remaining misses (0.2-1.5 points past the
limit) sit inside that noise. The forecasts are accurate (all three beat baseline
A in both test seasons, are unbiased, and have the right width). A calibration
check that accounts for its own noise -- e.g. a band fails only when its
interval excludes the target -- would be a change to the bar, which is the
user's decision, not a model fix.


## 2026-10-03 (141) -- returning key teammates: in-season shares over co-active weeks, measured, not shipped

Found live on the week-4 board: Dalton Schultz (HOU) priced at 21% of targets
from 25 of 112 this season, much of it while Nico Collins sat (Collins 10 of
37), with Collins active again; both Schultz Overs were STRONG. Round 22
counted a player's in-season SHARE evidence only over the weeks every key
teammate (prior-season share >= threshold, in-season share when he has no
prior) active this week also played;
efficiency kept every week. Pre-registered grid and rules in
reports/returning_teammate.md, tuned on 2022-23 only.

Target side (thresholds 0.15, 0.20): worse in both tune seasons, 0.15 most
(catches -0.011 / -0.007, both intervals exclude zero; receiving yards -0.079 /
-0.055, the 2023 interval just includes zero). The share built
while a key teammate sits is real evidence about the player's role; discarding
it leans on the prior and costs accuracy, consistent with OUT_RULE keeping only
a quarter of an absent player's share with the priced set. Carry side (0.35,
0.50): flat; the pre-set pick (0.35) is negative in 2023. Nothing passed, so
2024-25 stays unread. Code: tag archive/props-returning-teammate.

Same session: the settled record (weeks 2-3, 1,180 yardage/catch calls, engines
before props-v1.28) won ~50% in every gap bucket while the model claimed 53-71%;
STRONG won 45.3% (n=296, -$19.55 per $100), LEAN 55.5%. The tiers are not
validated against prices; re-tiering on the market blend (p_blend, already on
the Tuesday scorecard) is the open proposal, the user's call.

## 2026-10-03 (142) -- the props board becomes a research sheet; the bet journal

The user chose betting as the tool's purpose and asked what the real problem
was. The settled record (weeks 2-3, 1,180 yardage/catch calls, engines before
props-v1.28): a logistic blend gives the model's number a weight of +0.02
(95% -0.47 to +0.50) beside the book's; the book alone predicted week 3 better
than the model (log loss 0.694 vs 0.723); STRONG calls won 45.3% (n=296) at
prices needing ~56%. The board ranked lines by model-book disagreement, which
ranks them by how likely the model is missing something. The model was
validated against a naive baseline, never against the market.

What changed (props-v1.29, nfl-v1.31; plan docs/plans/2026-10-03-props-research-board.md):
- **No bet labels anywhere the user reads.** STRONG/MODERATE/LEAN/WEAK, EV,
  Kelly, stakes, "take UNDER if", game-script theses, the must-win pick and the
  cross-game TD parlays leave the report, slate summary, `props ask` and chat
  (the user chose to remove the picks too). Their CSVs are still written and
  the shadow log keeps `tier`, so the scorecard keeps measuring the model
  against the book; labels return only when the record shows the model earning
  weight beside the book for the current engine version.
- **Research columns** (scripts/research.py, own generators; on pinned odds
  every p_model, p_novig, model_mean and tier is identical to v1.28): both
  prices, projection with its 10th-90th range, the Over by model and by book,
  **line implies** (targets or carries per game at which the line is a fair
  50/50, by bisection on his share with common random numbers), last game's
  snaps and share against his earlier weeks, and flags (teammate out, a key
  teammate back from missed weeks, new team, Questionable).
- **Receiving role-shift flag**, pre-registered and checked on 2022-25
  (reports/role_shift_check.md): snaps up 15+ points with targets lagging beat
  the model's next-week catches by +0.51 (2022-23) / +0.28 (2024-25, CI
  +0.09 to +0.48); snaps down with targets holding missed by -0.58 / -0.55.
  Rushing flags had too few rows and are not shown.
- **Bet journal** (props/journal.py, props/journal/<season>.jsonl): every bet
  with the verified change, the workload the line implies, how it fails, and
  the price; graded by the Tuesday settle run with settle's own rules, its own
  scorecard section (record vs break-even), never pooled with the model's
  record. A player absent from the week's stats goes to 'check' (did not play
  and played-for-zero look the same in nflverse's weekly file and the book pays
  them differently) and is settled with `journal resolve`.

Owed: the model's own blind spot the flag exposed (it reacts to snap changes
late) is a candidate engine change, measured the usual way before it ships.

## 2026-10-03 (143) -- target share reacts to last week's snap change (round 23, shipped at 0.5)

The research board's role-shift check (#142) showed the share blend reacting
to a role change late. Round 23 scales the blended target share by (last
week's snap share / his earlier weeks') ** 0.5, clipped to [0.6, 1.6], when
last week is the week before this one and he has two earlier weeks with the
team (model.SNAP_REACT, one function for scorer and harness). Pre-registered
in reports/snap_react.md; tuned on 2022-23 (0.25 / 0.5 / 1.0; 1.0 overshot),
read once on 2024-25: receptions +0.0089 (+0.0043, +0.0136), receiving yards
+0.0437 (-0.0051, +0.0921), QB passing -0.0745 (-0.1765, +0.0256), rushing
unchanged in the harness (separate streams). Live, the scorer shares one
random stream across target and rush draws, so a moved target share shifts
rushing probabilities by simulation noise (under 0.01 on DAL@HOU). Passes the ship rule; shipped with the research board
(props-v1.29). Disclosed: QB passing alone is worse in 2024 by season, and its
worst calibration band (14 rows) moved 0.055 -> 0.162 -- noise-sized, watched
on the settled record from week 4, the first week the rule acts in 2026.

## 2026-10-03 (144) -- the label gate: the record decides, in code

-> superseded by #151 (2026-10-03): the gate is decided only at the week 8 / 12 / 18 reviews, on weight AND top-tier profit.

The research board's "no bet labels until the record shows otherwise" was a
sentence with no code behind it, and its "through week 3" figures were
hard-coded. Now the Tuesday scorecard fits the model's weight beside the book
on settled yardage calls (blend.yardage_gate: the same logistic fit as the
scorecard's market blend, game-clustered 95% interval, not estimated below
300 calls), per pricing model and pooled, and writes it to
props/record/model_weight.json with a "Label gate" section on the scorecard.
The report's first line, method note and short summary quote the pooled
number (the engine reads the repo copy, or the published copy from chat,
cached six hours, and says so when it cannot read either). The gate is OPEN
only when the whole interval sits above zero; then the scorecard and the
report say so and bringing labels back is the user's call. At release:
pooled weeks 2-3, 1,180 calls, weight +0.029 (-0.452, +0.564) -- closed; no
single pricing model has 300 calls with an estimable weight above zero.

Review fix (same day): the gate opens on the CURRENT pricing model's own calls
(the one with the latest graded week), never on the pooled fit -- two engines
are not one sample. The pooled number is quoted as context only. The file is
rewritten even when nothing is graded, so a new season never quotes the last.

## 2026-10-03 (145) -- the record grades the snap-change rule's own calls

Round 23 (#143) overshot for receivers whose snaps jumped in 2024-25 (-0.38
catches, post-hoc slice). Every priced row now logs `snap_react` (the factor
on his target share, 1.0 = not moved) through the shadow log, the record and
the settled file, and the scorecard adds "The snap-change rule's calls":
receiving calls the rule raised, lowered or left alone -- hit rate, model,
book and mean miss. A raised group whose miss runs negative is the overshoot,
read on fresh 2026 calls from week 4.

## 2026-10-03 (146) -- other books beside Sleeper, opt-in

With one book there is no comparison against sharper prices. `score_game.py
--compare-books` adds DraftKings and FanDuel player lines (receptions,
receiving, rushing and passing yards) from The Odds API for that game, after
Sleeper's: about 4 credits, never below COMPARE_QUOTA_MIN (100) remaining,
never archived (the line record stays Sleeper's), and any failure (no key,
no event, no credits) is a sources-table note, never a lost run. The rows
carry their book's name in the research table and feed the existing "Where
the books disagree" section. Off by default; the captures do not use it.

## 2026-10-03 (147) -- Sleeper against DraftKings/FanDuel, one snapshot per game

The one edge that would not depend on the model: Sleeper Picks' fixed prices
on lines that may lag the sharper books. props/compare.py runs after every
capture and, once per game inside the capture window, logs DraftKings and
FanDuel player lines (free events call, then ~4 Odds API credits; never
below 100 left; the user chose one snapshot per game on the free plan; no
key or any failure is a printed reason, never a lost capture) to
props/record/compare/. The record now keeps Sleeper's Over and Under prices.
The scorecard's "Sleeper against DraftKings/FanDuel" section grades the side
the consensus favours, at Sleeper's own price, when Sleeper's line is off
the consensus (0.5 catch, 2.5 rushing/receiving yards, 5 passing yards) or
its no-vig price is 3+ points off at the same line. Reading rule, fixed
before any data (reports/sleeper_vs_books.md): an edge only after 200+ graded
discrepancies with a game-clustered 95% interval above zero. Speed-dependent
and paid items were ruled out by the user.

## 2026-10-03 (148) -- late-line value leads the bet journal

Closing-line value is the number that separates skill from luck in ~100-200
bets, but the record holds no closing snapshot: all 4,414 archived quotes are
decision captures (a close needs a run inside the last hour, and the
scheduled runs fire too late; speed-dependent work is ruled out). The model's
own calls cannot use a late line either -- a call IS the last captured line.
So the journal measures late-line value: each bet's line and price against
the last Sleeper quote the capture logged before kickoff for that player,
market and side (points moved your way; at the same line, the late price's
implied chance minus yours). It is stamped at grading and leads the journal
section, labelled as the last captured line, not the true close.

## 2026-10-03 (149) -- workload markets and the snap overshoot: three measured nulls

- Rushing attempts, round 24: widening carries (share_conc_carries 8,
  eff_sd_rush 0.1, chosen on 2022-23 with rushing yards held to its bar) fixed
  the width on 2024-25 (0.189) but calibration stayed 0.060 off and baseline A
  was not beaten every season. Not priced; rushing yards stay on the shipped
  settings (reports/rush_attempts.md).
- QB completions (the receivers' catches in the same game times the starter's
  share): ~5% high on 2024-25, calibration 0.058 off. Not priced; the harness
  keeps grading it (reports/qb_completions.md). Pass attempts not attempted.
- Round 25, a separate exponent for a snap increase: no value helped both tune
  seasons; dropped, 2024-25 unread (reports/snap_react.md).
Speed-dependent and paid work (inactives alerts, charting data) was ruled out
by the user.

## 2026-10-03 (150) -- the live bar reads intervals: PASS / FAIL / INSUFFICIENT DATA

- Every part of the bar (docs/plans/2026-09-24-yardage-harness.md) now reads
  a 95% interval from resampling whole games -- a game's players and its
  synthetic lines stay together -- and returns PASS (wholly inside the
  tolerance), FAIL (wholly outside) or INSUFFICIENT DATA (spanning it).
  Tolerances unchanged: bias 5% (relative, mean(actual - model)/mean(model),
  PIT mean 0.47-0.53 as a point check), width 0.20 +/- 0.03, every 60-90%
  reliability band within 0.03 of its mean predicted probability.
- "Beats baseline A each test season" becomes pooled gain above zero with no
  test season clearly worse (its interval wholly below zero).
- Every verdict states its unique games and player-games. Calibration lines
  carry their game; older saved results cannot pass.
- A market passes only when all four parts pass; a priced market that lands
  at INSUFFICIENT DATA is "not shown to be calibrated", never "rescued".
  Pre-registered in reports/calibration_bar_v2.md before the re-run.

## 2026-10-03 (151) -- the label gate: fixed reviews, and profit at the price

- The gate is decided only at the reviews after weeks 8, 12 and 18, on the
  calls through that week (frozen pre-kickoff decision rows); between reviews
  it holds. The running weight is context and cannot open it.
- A second condition: the selection rule -- the board's internal STRONG tier
  on yardage calls, at the price Sleeper showed when the call was logged --
  must show net per $100 with its whole 95% interval (games resampled) above
  zero, on at least 100 bets. A positive weight beside the book is not an
  edge after the hold; this is the number a bettor keeps.

## 2026-10-03 (152) -- journal bets carry an angle chosen at log time

- `journal add` requires --angle: injury (redistribution), role (change),
  return (teammate back) or other. Chosen when the bet is logged, never after
  the game, so the summary's by-angle table cannot be fitted to results. Rows
  logged before angles show as untagged.

## 2026-10-03 (153) -- the scenario layer: your workload assumptions, priced, never recorded

- Every research row shows the workload at which each side beats its own
  price ("Pays at this price if he gets": Over above X, Under at Y or fewer),
  from the same cached simulation as 'line implies'; both judge a whole line
  on wins / (wins + losses), so pushes count right. No price moves.
- `--assume` (scenario.py) takes the user's judgment as OPPORTUNITY: targets
  or carries per game, catch rate, yards per touch, team pass/rush volume.
  What one player gains his teammates give up in proportion (the depth
  receivers too, for targets); the team total holds; receptions and yards
  share one target draw; the QB's passing yards follow his receivers.
- The board is priced as usual; a separate scenario run (OUT/scenarios, which
  record_run never reads) prices the same lines again, and the report adds
  "Your scenario (experimental)" with the board's chance, the scenario's,
  each side's break-even and net per $100 IF the assumptions hold. Three
  scenarios per bet (conservative/base/aggressive) were not built: one
  assumption plus the break-even workload covers the same ground.
- Touchdowns are not adjusted: anytime_td_v1 has not been through a harness
  test, so TD stays evidence-only.

## 2026-10-03 (154) -- scenario bets carry their assumption in the journal

- `journal add` takes --assumption (the --assume rule), --over-board and
  --over-scenario (the two Over chances the scenario table shows; the bet's
  side is derived, a whole-line push ignored) and --pays-if (the break-even
  cell). A scenario chance without its assumption is refused; touchdowns
  take none.
- The summary adds "Your scenarios": what the board said, what your
  scenario said, the win rate and late-line value for those bets. If the
  adjustments add information, the win rate lands nearer the scenario's
  number than the board's -- about 100 graded bets to tell.

## 2026-10-04 (155) -- one slate board in total order; Out teammates only when they mattered

- score_week writes slate_board_*.md: every game's full research table in one
  file, by kickoff or --sort total (highest first), --overs-only for the Over
  side, --kickoff HH:MM for one window. The user asked for "highest scoring
  games" twice; it had been assembled by hand.
- A teammate ruled out is flagged only when he had a real role this season
  (half the passes, 10%+ of the targets or 15%+ of the carries in the weeks
  he played; last season's shares if he has not played). A depth receiver
  with two targets in two games was being named on every teammate's row.
- The slate summary's calibration note now quotes the interval bar (#150)
  instead of the pre-#150 "calibrated on outcomes".

## 2026-10-04 (156) -- "worth a look" marks, graded; last game's counts beside the shares

- A research line is marked (bold prop, "worth a look: SIDE (why)" in its
  flags) when a role story points one way -- more snaps or a key teammate
  out: Over; fewer snaps or a key teammate back: Under; a new team with no
  other story: either -- AND last game's actual workload is already past that
  side's break-even by 2 targets or 3 carries. Stories pulling both ways
  mark nothing. Fixed on counts only (no result existed): margin 1/2 marked
  36 lines of 219 on 2026 week 4, 2/3 marked 19. Not a bet label: every mark
  is logged on the shadow row (`look`) and graded on the scorecard at
  Sleeper's own price for that side.
- Last game shows share / count, earlier weeks share / per-game count
  ("targets 19% / 7 (25% / 8.0)"), at the user's request.

## 2026-10-04 (157) -- was last week a preview? The marks say so

- Every research row carries its team's note: "last week was a preview: same
  QB, same key absences", or "last week differs: QB change / X newly out / X
  back". A "worth a look" mark ends with it, because a mark rests on last
  week's workload and that transfers only when last week looked like today.
- A teammate is "back" only when he missed the game just played and plays
  today (Zay Flowers missed week 2 but played week 3: not back). An out
  teammate's flag says whether he also missed last week.
- SKILL.md carries the narration for bold lines (story, transfer, price,
  line, failure, then a ranking), from the 2026 week-4 read the user asked
  the skill to capture.

## 2026-10-04 (158) -- every game gets a preview narrative

- The slate board opens each game with a context line: the favourite, each
  team's implied points from the total and spread, and each side's "last week
  was a preview / differs" note.
- SKILL.md and CHAT.md ask for a short preview narrative per game before its
  bold lines: the script, each side's role changes, where the model and the
  book disagree and why (stale priors, the QB-passing low bias, game script),
  what to watch -- interpretation, not a recital of the table. The user asked
  for it on the 2026 week-4 slate.

## 2026-10-04 (159) -- Power Plays are logged as entries

- The user's Sleeper bets are Power Plays: every leg must hit; $5 on 5 legs
  pays $100 total (20x), confirmed from the app. A single-pick price
  overstates the hurdle: inside a 5-leg 20x entry each leg is about 1.82x
  (−122), 54.9% to break even if the legs are independent.
- `journal entry` logs one entry (stake, total payout, legs); each leg is
  a journal row at the per-leg price, graded one by one for the scorecard,
  and the summary's Entries table settles the entry all-or-nothing at its
  real payout. Entries logged after kickoff are flagged and are not clean
  pre-game decisions.

## 2026-10-04 (160) -- backfield takeovers: a "carries up / down" flag, earned

- Pre-registered in reports/rb_takeover_check.md after week 4 (Hubbard took 83% of
  Carolina's carries and ran for 122 while the model projected 14 carries). A back
  whose carry share moved 20+ points last week beat (takeover) or missed (demotion)
  the model's carry projection by about two carries the next week, in both 2022-23
  and 2024-25 with 2024-25 intervals clear of zero.
- Rushing rows carry the flag, and it points the "worth a look" mark (Over / Under)
  for rushing lines only. The model itself is not changed: moving carry share by the
  change is a separate tuning round under the usual protocol, because it moves prices.

## 2026-10-05 (161) -- a dropped Power Play leg settles at what Sleeper paid

- Sleeper's "Reboot" drops a leg whose player sat or left and pays the entry as
  one fewer pick (the user's week-4 Rice leg). The journal voids that leg
  (`entry-void ENTRY --player NAME`), shows the entry as "check" until the payout is recorded, and
  `entry-paid` settles the entry at the amount Sleeper actually paid. The reduced
  multiple is not guessed.

## 2026-10-05 (162) -- a player on reserve is out, and his share is handed on

- The player pool kept only ACT/INA players from the week's roster, so a regular
  moved to reserve/IR (or PUP, suspension, practice squad) vanished: no "out"
  flag, a wrong "last week was a preview" note, and -- the price-moving part --
  his share was handed to nobody. Travis Etienne (NO, 38-59% of snaps in weeks
  1-3, reserve in week 4) left Kamara at 10.7 projected carries and Kendre Miller
  at 6.8 while the book priced about 13 and 8.
- Fix: any eligible player still on the team's roster stays in the pool and is
  excluded unless he is ACT, exactly like an Out player, so the out rule (A2,
  reports/absence_tune.md) hands his share on. Week 4 NO: Kamara 11.8 carries,
  Miller 7.5. Prices move, so this is a new engine version.

## 2026-10-05 (163) -- questionable teammates are flagged and explored; the pays cell names the zone

- A questionable or doubtful player with a role (5%+ of targets, 10%+ of carries
  or 30%+ of snaps) puts "<name> (<pos>) questionable" on his teammates' rows,
  priced or not, and the report lists the unpriced ones ("Questionable, not
  priced here"). Noah Fant (NO TE2, 9.6% of team targets, below the 10% pricing
  rule) was invisible on week 4 while his status nudged Juwan Johnson's targets.
- SKILL.md: every narrative explores absences unprompted -- who absorbs the work,
  which lines move and which way, the inactives list decides it, a what-if
  quantifies it.
- The pays cell ends with where our projection lands (Over zone / no-bet zone /
  Under zone), and the skill explains how the zone comes from the two prices.

## 2026-10-05 (164) -- the book's catches, yards and longest-catch lines are read together

- Each receiver's section gets a "Catches and yards" line: the lines' own yards a
  catch (yards line / catches line, both from one book) against OUR yards a catch
  for him -- the blended estimate; his raw season figure is shown beside it but
  carries no verdict (15 catches give a standard error near 2.5 yards, wider than
  the 1-yard "about even" band, which is a display choice, not a measured edge);
  what both Overs need at the minimum; and Sleeper's longest-catch line -- one
  catch at that line as a share of the yards, and what the other catches must
  then average. The sentence also rides on the research CSV, so chat answers
  (core/props_ask) carry it on the yards row.
- Lines move in half points, so every Over is read at the whole number that wins
  it (3.5 catches = 4, 44.5 yards = 45; a whole-number line pushes on itself).
- The verdict uses the lines' ratio, not the minimum-clear figure: reading the
  catches line a full step up makes "both Overs at the minimum" look easy for
  nearly every player (the first draft read "rides on the catches" for 9 of 10
  on ATL@NO).
- Longest-catch lines are fetched from Sleeper for this read only: never priced,
  joined, logged or archived. Pricing them waits on a pre-registered check of the
  model's per-catch yards tail.
- Scenarios: a team's pass / rush / ypt must carry its sign. "NO: pass=42" was
  read as 42 more targets on 2026-10-05; it now refuses with "a CHANGE, not a
  total".

## 2026-10-05 (165) -- narratives stand without the table and end in if-then decisions

- The user reads the narrative on its own, after the table has scrolled away. Every
  line discussed now names the player, prop, side, line and the number that decides
  it; nothing points at the table.
- Each story ends in plain if-then decisions: a condition the reader can check
  (inactives, a confirmed starter, a line move) or a stated belief, the leg that
  fits and what it needs, and the losing branch. Legs needing opposite game scripts
  are named so they never share an entry. Conditional on the reader's view, never
  picks (SKILL.md fast path; CHAT.md).
- Grouped legs say, pair by pair, whether the groups mix, conflict or mix only under
  a stated script: listing Bijan's rushing Over and London's catches Over in separate
  groups read as "don't combine" though both came from Atlanta's week-3 lead.

## 2026-10-05 (166) -- the runner's version: carries, rushing yards and the longest run read together

- Each back's or receiver's rushing line gets a "Carries and yards" read: Sleeper's
  rushing-attempts line beside our projected carries, with the side the book favours
  (from its payout multipliers, when they differ by more than 0.05); the lines' yards a
  carry against ours, a half-yard band reading "about even" (picked, not measured --
  a carry gains about a third of a catch); his season figure (10+ carries) with its
  count and a warning that it is mostly noise this early; both Overs at the minimum;
  and the longest-run line's share of the yards.
- QBs are left out: their rushing line counts kneel-downs, which muddy a yards a carry.
- Taking the luck out: see #167 for the luck line. reports/robust_ypc_check.md records
  how caps and "drop the longest" compare as predictors of later yards a play, for
  reference only (the gauge describes, it does not predict); three games of yards a
  carry lost to the league average, so the runner's season figure carries a noise
  warning.
- The achievability gauge (user, 2026-10-05): the volume the yards line takes at his
  luck-free yards a play (#167; ours when his sample is small), against the volume we project --
  "comfortably more than it takes" / "about what it takes" (within 15%, a display band)
  / "fewer than it takes", with a warning under 3 catches or 6 carries. Volume times
  rate is an average game, pulled up by big games, so it is never phrased as "his usual
  game clears it". Report text only: no price moves.
- The unpriced Sleeper lines are now one list (research.extra_lines: longest catch,
  longest run, rushing attempts), replacing longest_lines. Still never priced, joined,
  logged or archived.
- Prompted by Bijan Robinson, week 4: the book's 19.5 carries line favoured the Under
  while the lines asked 4.6 a carry, so his rushing-yards Over was a bet on 20 carries.

## 2026-10-05 (167) -- the luck line is each player's own 95th-percentile play

-> superseded by #169 (2026-10-05: the 99th) and #207 (2026-10-07: the 90th for every kind).

- User's design for the achievability gauge, settled over several messages: a play
  past the player's OWN 95th percentile for that prop -- his catches for receiving
  yards, his runs for rushing yards -- counts as a lucky breakaway and is counted at
  that line. His plays from last season (resources/priors_2025_play_yards.csv, built
  by scripts/build_play_yards.py) and this season are pooled, because three games
  are far too few for a percentile.
- "Too few" = under 20 plays of that kind (at 20 the 95th percentile still sits
  between his two longest; below it the line would just be his longest play). Then
  his longest play this season is left out instead.
- Earlier versions in the same session (league-wide caps at the 95th, then 99th
  percentile; own 99th) were superseded: own 99th sat at a player's longest one or
  two plays and trimmed almost nothing.
- Every read prints the line it used ("every run past 14 yards, his own 95th
  percentile over his last 10 games and 195 runs, counted as 14"). Report text only:
  no price moves.
- The window (user, later the same day): the luck line AND the luck-free rate both read
  the player's last 10 games -- this season's, topped up with last season's final games
  (the resource now stores each player's last 10 games of 2025, game by game). The rate
  needs 8 catches / 10 carries in the window, else our figure. The gauge also quotes the
  book's own catches or carries line, within half a unit reading as about the same.

## 2026-10-05 (168) -- a single-game read is a full story in a fixed order

- User: the game (matchup, weather, home/away, Vegas lines, injuries), then each
  player's volume and share last season and this season, the teammates who move it, our
  and the book's expected volume, the lines with the luck-free check, then the
  if-thens. Headed and easy to read. A slate keeps the short per-game preview.

## 2026-10-05 (169) -- the game story shows fantasy points allowed by position; the luck line moves to the 99th

-> superseded by #207 (2026-10-07) for the luck line (now the 90th); the fantasy-points-allowed part stands.

- The game header gets a "Fantasy points allowed" line: PPR points per game each
  defence has allowed to RBs, WRs and TEs this season (1 a catch, 0.1 a yard, 6 a
  touchdown; kneel-downs, fumbles and two-point plays out), its rank of 32 and the league
  average (research.points_allowed). Context for the narrative only: position matchups
  were tested as too noisy to move the model, and three games is a small sample.
- The user moved the per-player luck line back to the 99th percentile of his last 10
  games, for catches and runs (supersedes the 95th in #167): at the 95th a back's
  ordinary 15-25-yard runs, which came in 6 of Bijan Robinson's last 10 games, counted
  as luck.
- Later the same evening the user settled on the 97.5th percentile (both catches and
  runs) after trying the 95th and 99th. Narration names the better line, catches OR
  yards, for every read, with the reason; the two are never used interchangeably.

## 2026-10-05 (170) -- the quarterback gets the same luck-free check, on completions

- Each starting QB's passing-yards line gets a "Completions and yards" read: Sleeper's
  completions line (with the side it favours) and attempts line beside our projected
  completions -- his receivers' catches in this simulation plus the depth bucket's, times
  the starter's usual share, the mean of what simulate_qb_completions draws; the lines'
  yards per completion against ours; his luck-free yards per completion over his last 10
  games (each completion past his own 97.5th percentile counted at it; under 20
  completions, our figure); the completions the yards line takes at that rate, against
  ours and the book's; and the longest-completion line's share of the yards.
- The resource now also stores each passer's completions (kind "pass"). Report text and
  chat answers only: no price moves.

## 2026-10-05 (171) -- narratives list the legs that don't mix, not a mix matrix

- User: replace "which groups mix" with "which groups don't mix". The close of every
  narrative lists only conflicting pairs, each with its reason, plus pairs that mix only
  under a stated script, then one line saying everything else mixes.

## 2026-10-05 (172) -- team volume is checked against the season and the script; the book's coin-flip volume

- The report gets a "Team volume" section: every game this season per team (score, share
  of plays ahead / behind by 8+, pass attempts without sacks, sacks, designed carries,
  scrambles, QB), our projected passes (targets at the team's own targets-per-attempt
  rate) and runs (scrambles included, as the model counts) against the range of those
  games, and a script check (user: "it should take into account if they were losing or
  winning"): how teams under this kind of line (favourite / underdog by 3.5-7 or 7+,
  close) spent their plays this season, times this team's own pass share in each state,
  blended toward the league's with 60 plays of weight (picked, not fitted -- Dallas had 17
  plays ahead by 8+). Applying the "ahead" rate to every snap gave 25 passes / 36 runs for
  a 9.5-point favourite, outside every game it played; the measured mix (18% ahead, 78%
  close) gives 36 / 26.
- Carries, catches and completions reads quote the book's coin-flip volume: the no-vig
  Over chance (1 / multiplier, or American breakeven, scaled to sum to 1) turned into a
  volume with our simulation's game-to-game spread for that player.
- Report text only: no price moves.

## 2026-10-05 (173) -- rushing + receiving yards: read now, priced only after a calibration check

-> superseded by #187 (2026-10-06): rushing + receiving yards are priced.

- User, after a Power Play lost on Kamara's rushing yards while the Saints' passing legs
  hit: bring in rushing + receiving yards, the leg that survives either script for a back.
- Step 1 (this change): Sleeper's combined line is fetched with its payouts; the report
  reads the no-vig coin flip, the touches the line takes at his luck-free yards a carry and a
  catch (each over his last 10 games), against our touches and the book's carries + catches
  lines, and the share of his yards from catches.
- Not yet: our model's own chance on the combined line. The simulation draws a team's
  runs and passes independently, so a back's carries and targets don't trade off with the
  game script; summing his rushing and receiving draws may misstate the spread. Step 2 is a
  calibration check of the combined sum on 2022-25, rule set before it runs; if it fails,
  tying a team's runs and passes to the script is a model change that goes through the
  validation loop.

## 2026-10-05 (174) -- round 26: shares leaning harder on this season -- measured, not shipped

- User: shares are a team decision, so this season should count more after a few weeks.
  Pre-registered (reports/round26_share_weight.md): target share k0 80/40/20/10 and carry
  share 40/20/10/5, selected on 2022-23 weeks 5-18 with weeks 2-4 no worse, shipped only if
  2024-25 (read once) beats the shipped values on weeks 5-18, is no worse on weeks 2-4,
  and no calibration verdict worsens.
- Target share: the shipped 80 won; every step toward "this season only" was worse.
- Carry share: 20 was the eligible winner on 2022-23 and won weeks 5-18 on 2024-25 by
  0.010, but lost weeks 2-4 by 0.072 and cost QB rushing in both windows. Not shipped.
- Next (round 26b, proposed): team volume's blend (4 games, never backtested) and the
  yearly-fit carry share and yards per carry, plus a week-dependent weight (trust this
  season's split more only from week 5) -- the shape the carry result points to.
- Tooling: backtest.py --k0 replaces model.K0_FIXED rather than adding to it; to fix.

## 2026-10-06 (175) -- the user's volume thesis as a range; a role what-if; no-replacement flag

- Outside reviewer, agreed as Tier 1: the engine checks lines under the user's volume
  thesis, so a thesis should be a range and a line should say how much of it it needs.
- Range what-if: `--assume "PLAYER: carries=10/12/15"` (team changes too) prices the board
  at the low, expected and high ends and gives each side a verdict that names the end it
  needs ("pays across your range" / "at your expected, not at your low" / "only at your
  high" / "does not pay in your range"). A teammate's line runs the other way, so the
  verdict never says "best" or "worst". Unsigned 0 is accepted as a team change.
- Role what-if: `--role "PLAYER=RB1"` adds a player the depth chart has not promoted at
  that slot (role-average prior blended with his own games). Nobody else moves. A full run
  with research, written to OUT/role (record_run reads only the top folder).
- No priced replacement: an Out starter whose team now prices fewer players at his
  position than it has slots is named in the report with the role what-if to try.
- Wording: "pays at this price if you expect" (expected volume), not "if he gets"
  (realized). The overview says the luck-free gauge is realized-volume arithmetic, biased
  low and treating the line as an average.
- Fix: before this week's roster is published, last week's game-day inactive (INA) reads
  as active; the injury report decides (Baker Mayfield was priced out of week 5).

## 2026-10-06 (176) -- market volume fit: three seasons pooled does not beat one -- null

- Outside reviewer: the market->volume fit is one season (544 team-games). Pre-registered
  (reports/market_fit_pool.md, tag archive/market-refit-prereg): pooled S-3..S-1 vs
  S-1 alone, mean squared error of each team-game's market throws, selected on 2022-24,
  2025 read once only if pooled was selected.
- 2022-24: one 60.75, pooled 60.94 (+0.19, 95% CI -0.29 to +0.67). Not selected;
  2025 unread; the one-season fit stays. Older seasons bring league pass-rate drift.
- The tool and the factored fit are archived at tag archive/market-refit-code.

## 2026-10-06 (177) -- round 27: yards per carry keeps k = 80 -- null

- Outside reviewer: k = 80 carries implies too wide a talent spread; published estimates
  suggest 200-600. Pre-registered (reports/round27_ypc_k.md, tag archive/round27-prereg):
  grid 80 / 200 / 400 / 600, selected on 2022-24 rushing-yards CRPS weeks 2-18 with QB
  rushing no worse, 2025 read once only if a new k was selected.
- 2022-24: 80 best (15.791), then 200 (15.866), 400 (15.934), 600 (15.972); QB rushing the
  same order. 80 wins in every season and both windows. Selected 80; 2025 unread; nothing
  changes. A back's yards per carry carries his line and scheme, which persist.

## 2026-10-06 (178) -- the offensive line flag: five regulars, how many out

- User, from the outside reviewer's list (Tier 1): count how many of each team's five
  regular linemen are out. Regulars = the five T/G/C/OL with the most offensive snaps this
  season (nflverse snap counts); out = Out/Doubtful, a not-playing roster status, or off
  the team's roster; questionable listed. Ids by pfr id, else a same-team name match (the
  2026 roster file lacks about a quarter of pfr ids); an unmatched lineman is "status
  unknown", never out. Says so when this week's injury report is not out yet.
- Context only: no price changes, so no test is needed. Queued for Tier 3, after
  conditional calibration and the implied team total test: do missing starters predict
  the model's misses (expected null for one starter; two or more is rare and thin).

## 2026-10-06 (179) -- the automatic what-if range: carries=auto / targets=auto

- User: a range should default from recent games, his last 10. Built as opt-in per
  player: low / high = our projection +/- one standard error of his share over his last
  10 games (this season's, topped up with last season's final games, from the new
  resources/priors_2025_share_games.csv) times the team's projected volume. This season
  only after a team change or a backfield takeover; 3+ games or the report says to give
  numbers.
- Not his game-to-game min / max: the simulation already prices those swings, so using
  them as the range would count them twice and every line would read "only at your high".

## 2026-10-06 (180) -- the label gate's three reviews share one 5%

- Outside reviewer (Tier 3): the gate looks at the record three times (after weeks 8,
  12 and 18); at 95% each, the chance of opening on luck is close to three times 5%.
  Each review's two intervals (the model's weight beside the book, and the top-tier
  calls' net per $100) are now at 1 - 0.05 / 3 = 98.3% (blend.GATE_LEVEL); the running
  weight stays at 95% and remains context only.
- Stricter only: no review has happened yet in 2026 (first after week 8), so no past
  gate decision changes. Test: the review intervals nest around the 95% one on the same
  calls (props/tests/test_label_gate.py).

## 2026-10-06 (181) -- the book's quarterback against ours

- Found by the backup-QB implied-total diagnostic (reports/backup_qb_implied_total.md on
  props/tier3): the backtest graded the depth chart's starter, and in 27% of backup
  starts (2022-25) that was an active primary who did not start. The live board picks
  its starter the same way, so a stale depth chart prices the wrong quarterback.
- The report now flags a team whose Sleeper lines name a different quarterback (passing
  attempts / completions / longest completion) and none for our starter, with the role
  what-if that prices the book's man. Thursday's TB at DAL fires it: Sleeper posts Jalon
  Daniels, the depth chart starts Baker Mayfield.
- The backtest fix (grade only the QB who started) ships with the Tier 2 work.

## 2026-10-06 (182) -- tier 2: each stage graded alone; the width retune does not ship; the harness audited

- Pre-registered (reports/tier2_conditional_calibration.md, tag archive/tier2-prereg).
  Part A (2022-24): with the actual volume plugged in, catches given targets are too
  narrow (22.4% outside p10-p90), receiving yards too wide (18.6%), backs' rushing yards
  far too wide (11.3%) while their carries are too narrow (27.2%), targets too wide
  (18.0%). For backs the two stages offset, as the outside reviewer suspected.
- Part B: each flagged stage's knob picked on its own diagnostic (targets 60, carries 10,
  catch_conc 50, eff_sd_rush 0.15); on 2025, read once, five touched markets were worse
  (QB passing -0.131, interval just excluding zero). Null: shipped widths stay. The
  running-game subset is a candidate for a separate registration on unread data.
- Harness audit first (reports/harness_audit_2026-10-06.md): model-is-truth, leakage
  (weeks 3 and 9, four seasons), same-model-two-seeds and an inert-option check all pass;
  #135-#136 replicate on fresh seeds. A smoke-run bug in the new tool (stage 1 bucketed
  by the actual volume) was caught before any result.
- backtest.py now grades the starting-QB markets only when the depth chart's starter
  actually started (#181): it had graded a QB who did not start in 31 of 472 team-games
  in 2024 and 7 of 468 in 2025. Past QB-market comparisons carried the same rows in both
  arms; their absolute calibration numbers did not. `--grade-depth-chart-qb` reproduces
  the old population.

## 2026-10-06 (183) -- injuries from Sleeper's feed when the report is silent; the next QB starts

- User: "how can you not tell Mayfield is injured and not playing?" -- and the user never
  types commands. Before the official report (Monday for a Thursday game), the board read
  last week's roster only; #175's INA fix then priced Mayfield as playing, though Sleeper's
  player feed (already downloaded every run) said "Out, thumb".
- Where this week's official report has no entry, Sleeper's injury_status fills in
  (IR / PUP / suspended read as Out; Questionable as Questionable), labelled in the report.
  The official report wins wherever it has an entry.
- When the depth chart's QB1 is out, the next quarterback who is rostered and not out is
  priced as the starter (Sleeper's depth order first, then the depth chart's); the report
  says so in its first lines. Only one QB plays, so unlike the other positions his job
  goes to one man. A --role for that team's QB still wins.
- SKILL.md: the user never types a command; chat turns plain words into the flags and runs
  role what-ifs itself when the report flags a missing replacement or a different QB.
- TB at DAL: Jalon Daniels priced as TB's starter automatically, Mayfield out (Sleeper).

## 2026-10-06 (184) -- rounds 28b and 29: two running-game candidates wait for 2026 weeks 2-8

-> superseded by #185 (2026-10-06: read once on 2026 weeks 2-4, no midseason wait) and #204 (2026-10-06: round 39, market carries 50%, ships).

- Round 29 (reports/round29_market_runs.md): the backs' carries move toward the market's
  fitted carries with the starting QB's held; selected w = 0.5 on 2022-25 (rushing yards
  +0.093, rushing attempts +0.012, QB rushing +0.001). From the implied-total test (b =
  +0.60 for backs' rushing in both periods; mostly carries).
- Round 28 (running-game widths) failed its own guard on QB rushing (-0.003) and is null;
  28b, registered after that guard and before its own (disclosed), moves only the backs'
  knobs (carries 10, eff_sd_rush 0.075) and passes (rushing +0.028, attempts +0.013, QB
  rushing +0.003).
- Neither ships yet: both are read once on 2026 weeks 2-8 after week 8 is graded, each on
  its own test, then jointly. The code ships at the shipped values (weight 0, shipped
  widths): no price moves now.

## 2026-10-06 (185) -- the market-carries rushing number beside the board; no midseason waits

- User: nothing waits for midseason. The rounds 28b / 29 test was amended (before any read)
  to 2026 weeks 2-4 and read once: null for both by the rule (rushing attempts worse on the
  point estimate in every arm; rushing yards better in both; 188 back-games, intervals too
  wide to confirm or refute).
- User's choice: show round 29 beside the board. Every backs' rushing line now also prices
  the Over with the carries 50% from the market's fitted carries (model.SHADOW_MARKET_RUSH_
  WEIGHT, the QB's carries held, its own random stream: no board number moves); the report
  shows both, the record logs p_over_board / p_over_mkt_carries / mkt_carries, and the
  scorecard grades them (Brier, game-clustered interval) as weeks settle.

## 2026-10-06 (186) -- guards: markets the user bets stay strict; the others block only when clearly worse

- User's choice, from the next round on (never applied to a result already read): a
  candidate is blocked by receptions, receiving yards, rushing yards or QB passing yards
  getting worse on the point estimate (the markets the user bets); QB rushing, rushing
  attempts and QB completions block it only when their 95% interval is wholly on the worse
  side. They stay in every report as diagnostics: the QB's carries come out of the same
  team pool as the backs', so a QB-rushing shift flags a misallocation.

## 2026-10-06 (187) -- rushing + receiving yards priced

- #173 step 2 (reports/rush_rec_calibration.md, tag archive/rushrec-prereg): the sum of a
  back's rushing and receiving draws, graded on 2022-25 with the corrected harness, fails
  no part of the bar -- width 0.223 (0.205-0.240), bias +1.7% (PASS), no band fails. A
  back's rushing and receiving residuals correlate at +0.044, so independent draws hold.
- The user bets the combined line when it is the better leg: it is now a priced market
  (player_rush_reception_yds, from Sleeper's rushing_and_receiving_yards), QBs excluded,
  settled on rushing + receiving yards, part of the label gate's yardage calls, and on the
  strict guard list with receptions, receiving, rushing and passing yards.
- Found in the same run: QB passing yards FAIL on width under the corrected grading (14.4%
  of games outside the 80% range: too wide). Queued.

## 2026-10-06 (188) -- QB rushing off the board; the scoreboard adopted

- User (and the outside reviewer): QB rushing is not bet, so it leaves the board and the
  guards. The starting QB's carries stay in the simulation for now -- they come out of the
  same team pool as the backs' -- until the backs' pool is rebuilt as designed runs minus
  the QB's own rate (queued, a volume change).
- The scoreboard (reports/scoreboard.md, tag archive/scoreboard-rules): the engine is
  judged on its two links -- conversion (the Over chance at a stand-in line with the actual
  volume plugged in, log loss and Brier, bettable players) and spread (real vs simulated
  game-to-game spread in stable-role stretches, by volume band) -- with a 1.0-point minimum
  effect, guards in like units, team-season clustering for team-level changes, PIT tenths
  and subgroups, and a comparisons ledger. The book comparison stays with the label gate.
  Stand-in lines sit where Sleeper's 2026 lines sit (catches 97% within one; yards median
  gap 5, ours about 3-4 lower).

## 2026-10-06 (189) -- round 30: the backs' yards-per-carry swing halved (0.30 -> 0.15); rounds 31 null

- First rounds judged on the scoreboard (reports/scoreboard.md). Round 30 (conversion,
  reports/round30_conversion.md): eff_sd_rush 0.15 improves the rushing-yards conversion
  log loss on 2022-25 at the 99% bar (+0.0074; the running-game family's multiple-look
  level), moves Over chances 3.1 points, passes the guards, and is not negative on 2026
  weeks 2-4 (+0.016). Ships. catch_conc 50 is not detectable; the receiving-yards shape
  stays (narrower scored worse at the lines).
- Round 31 (target spread, reports/round31_target_spread.md): share_conc_targets 120 brings
  the model's target spread to the real upper bound in every band and passes its 2022-25
  guard, but the 2026 weeks 2-4 read leans negative (receptions -0.002, receiving -0.001,
  intervals across zero). Null. The finding stands: the target spread is too wide.
- A review catch before any selection read: stand-in lines now come from pre-game inputs
  no setting moves (each setting's own median moved with the knobs under test).

## 2026-10-06 (190) -- the engine's markets: receptions, receiving, non-QB rushing, rushing + receiving, passing

- User: the focus is receptions, receiving yards, non-QB rushing yards, rushing + receiving
  yards and passing yards. QB rushing (#188) and anytime touchdowns are deferred: off the
  skill and off what the user reads (the report's player tables and TD pairs; the slate
  board already left TDs out). Anytime TDs are still priced, logged and graded -- "it's fine
  to keep the logging" -- so the record keeps measuring them; `--markets td` shows them on
  request. The TD model is untouched.

## 2026-10-06 (191) -- the outside repo review: measurement and scenario fixes before any more tuning

- An outside review (it read and ran the code at 6f7cd76) and a second opinion on it agree:
  no tuning rounds until the scenario and grading paths are fixed. Round 34 waits.
- Fixed, each with a known-answer test: CI imported SciPy at module load and failed the lean
  capture install; scenario targets are set in the sampler's effective shares and asserted
  against the request (raw 0.70 / 0.60 with 'A: targets=8' gave 4.45, two fixed players in
  an overfull budget gave 0 -- reachable only through the function: the live scorer already
  caps each team's shares at 100%); combined yards are scored with a zero side; comparisons
  use one frozen cohort with equal outcomes and lines; guards are complete or blocked; the
  calibration wording follows the corrected evidence (QB passing too wide); exact
  receptions chances in the conditional score, stamped so a sampled run is never compared
  with an exact one; CI counts a moved price hash or any engine script / data file as a
  model change.
- **--k0 changed meaning:** 'rate=value' now replaces only the named rates OVER
  model.K0_FIXED; it used to replace K0_FIXED entirely. The old behaviour is '--k0 fit'
  (the per-season fit alone, an ablation). Round 26's archived commands used the old
  meaning; rerunning them today computes something else.
- The scoreboard amendment records the 15-85% decision zone the code already used and the
  stand-in rounding the code always did (the half-point nearest the expected value).
- User, the same day: each player's matchup line gives the PPR points a game his opponent
  allows to his position with its rank ("the 10th most"; the bottom half reads "Nth
  fewest"), and the game header carries each offence's and defence's EPA per play (all,
  dropbacks, runs) and points per drive with ranks -- nflverse play-by-play, nflfastR's
  pass / rush flags. Context only; no price reads them.

## 2026-10-06 (192) -- the second outside review: snap join by ID, active-week priors, the carry handoff (round 35)

- Checked against the code first; confirmed: snap counts were joined by name (Gainwell,
  Bam Knight had no snaps), prior-season shares divided by team volume only in touch weeks
  (part-timers inflated), games counted playoffs and byes, a blank roof read as outdoors.
  All fixed (model.snap_names_from_roster, build_priors.active_week_denominators,
  score_game.resolve_roof). The yards-per-carry weight test the review could not find is
  round 27 (#177, on PR #125).
- The priors fix ships on its pre-registered guard (reports/priors_active_weeks.md; the
  guard moved from line log loss to paired CRPS before any read, because stand-in lines
  move with projections): every bet market within 0.15%, bias improves on receptions and
  receiving yards. resources/priors_2025_players.csv rebuilt.
- Round 35 (reports/round35_out_rule.md): the CARRY handoff now hands on the absent
  player's share this season, and to each teammate only the part of the absence not yet in
  his share (+10.4 x1e-4 on 2022-24, detectable; 2025 +4.3; every held-out season
  positive). Targets keep the shipped rule (positive, not detectable).
- Next, from the same review: the new-team cap on efficiency rates (one test) and the
  starter-share draw on QB passing (one round; the user bets passing as often as others).

## 2026-10-06 (193) -- the matchup brief: tables first, read second

- User: his "TB at DAL" brief is the model -- clear tables and a reader-friendly narrative that
  interprets the data instead of repeating it, written in chat (markdown), never a PDF.
- Every game report now opens with a **Matchup brief**: the market; team outlook (our
  expected passes and runs against the season, close-game pass rate); unit against unit
  (EPA per play and success on dropbacks and runs for each offence against the defence it
  faces, garbage time removed at win probability 10-90%, neutral pace); personnel (QB with
  start number, O-line regulars, designated skill players, defensive injuries); fantasy points
  allowed by position; weather and roof; and **where this baseline may miss** -- the model's
  known blind spots that apply to this game (a QB change, an expected lead the carries do not
  follow, new roles, questionable players, passing width, rushing tails, line absences, wind,
  an unposted roof). Context only; nothing in it is a price input.
- The research table flags a thin margin at our projection (under 10% past a side's
  break-even volume) or that neither side pays; SKILL.md writes the brief's prose rules:
  a thesis first, then table-and-read sections, facts / estimates / judgment apart, the
  game flow and what would change it, every player call tied to share, line and price.

## 2026-10-06 (194) -- the brief in plain words; units scored and tiered

- User: his TB at DAL brief is the bar ("superior in every way in prose, table clarity, not
  repeating the obvious, no jargon"), and "for EPA the numbers mean nothing for me ... blend
  EPA and success into a score and tier it".
- Unit against unit now shows one **score** per unit: EPA per play and success rate, each
  standardised across the league and blended two parts EPA to one part success (the user:
  weight EPA more, so big-play units are not pulled down by a lower success rate), on a
  50 +/- 10 scale (50 = league
  average, 10 = one standard deviation), higher better for offences and defences alike; and
  a **tier** S, A, B, C, D, F: equal bands counted down from the league's best team, the band width the
  smallest round step that keeps the league within six tiers, with a ladder table showing
  each tier's range. Garbage time removed (win probability 10-90%). Raw EPA is no longer quoted.
- Tables carry one number per cell with the rank key in the caption; the positional table
  reads "21.9 (13th)"; SKILL.md holds the style rules (plain words, every brief table shown,
  basis and limit for each inference, a caveat once, no restated numbers).


## 2026-10-06 (195) -- rounds 34, 36, 37: target spread 40 -> 60 ships; the share draw and the new-team rates stay

- **Round 34 ships** share_conc_targets 60 (the target shares hold steadier game to game):
  receptions own-volume log loss +0.00114 on 2022-24 (detectable), confirmed on 2025, every
  leave-one-season-out fold positive, guards pass; the target spread moves toward real and
  receptions / receiving yards widths stay inside the bar. The catch-rate swing stayed off.
- **Round 36 null**: shrinking the starter-share draw on QB passing fixes the width check but
  worsens the chance at the line at every step -- the excess width is in the tails.
- **Round 37 null**: capping only the shares for new-team players changes nothing detectable;
  the cap stays on every rate.

## 2026-10-06 (196) -- expert review of rounds 34 and 36: tie-break fixed, QB passing Over measured 6 points low

- grid_select.knob_distance put "off" next to the smallest value (catch_conc off beside 25,
  the most swing); off now sits beyond the largest. Round 34 rerun: same pick (60, off); the
  pooled out-of-fold gain is +0.00071 (-0.00025, +0.00164).
- Round 34's summary corrected: receptions width moved away from 20% (19.1 -> 21.2%); the
  pooled out-of-fold and 2025 intervals include zero; 2025 was not a clean confirmation
  (round 31 selected on it). The ship stands on the direct spread measurement.
- The catch-rate swing on the conversion score at 60: no setting detectable (best +0.00045,
  -0.00039 to +0.00132); stays off. Leans positive: a candidate round.
- Round 36: the shrink moved the middle as well as the spread (86% of starts keep 99%+ of
  the yards). The QB passing Over at the stand-in line hit 52.7% against a model 47.0% on
  2022-25 (+5.7, 95% +3.3 to +8.0; three of four seasons clear zero). Round 38 to fix it;
  the report states the bias beside passing prices meanwhile.

## 2026-10-06 (197) -- expert audit of #99-#143: the shipped changes hold; two validation claims and two nulls reopened

The expert re-ran the four-season backtest (baseline reproduces ours: receptions own-volume
0.6858 vs 0.6855) and 16 ablations. Reproduced here on the round-36 frames where noted.

- **Hold up:** #133 carry-share rescale (rushing 2.0% better, both halves), #134 pass volume
  25% toward the market (passing 0.85%), #135/#136 fixed weights (beat the yearly fit and tie or
  beat each neighbour), #143 snap-change rule (receptions 0.37%). The opponent adjustment helps
  rushing by 0.44% and nothing measurable for receiving or passing; the league drift correction
  has no measurable effect. Both stay (CLAUDE.md: measure before cutting); their descriptions
  should stop claiming more.
- **#105 corrected** ("right on average and the right width"): the passing Over at the stand-in
  line hit 52.7% vs the engine's 47.0% (+5.7, every season positive; +6.1 with actual targets).
- **#137 reopened** (implied-points scale called null): reproduced -- by implied points the
  passing Over hit 38.8% (<=18), 49.6%, 53.6%, 56.6%, 65.5% (27+) against an engine near 47%
  in every row, in both 2022-23 and 2024-25. #137 tried exponents 0.5-1.5 only; 2022-23 fits
  about 0.23. Now in round 38's grid (0-0.4).
- **#106 reopened** (Vegas-line environment, judged on 2022-23 only): on 2024-25 it improves
  rushing 0.48% (interval excludes zero); backs on teams implied 27+ ran Over 58.7% vs 48.5%.
  Weaker than passing (mostly a 2024-25 pattern). Queued as round 39.
- **#99 corrected** ("the yardage markets pass", pooled whole-chain): at the stand-in lines the
  Over hit more often than the engine said -- receiving yards +3.6 (95% +2.4 to +4.7),
  receptions +1.9 (+0.8 to +3.0), rushing +1.8 (-0.1 to +3.6); with actual volume plugged in
  receptions and rushing are fine, receiving yards +1.3. Queued as round 40.
- **Why they slipped:** pooled averages hid environment-dependent bias; CRPS with ties going
  to off cannot see a calibration bias this size; a null stopped before its held-out seasons
  were read. Going forward: every round reports the Over rate against the engine by implied
  points beside its pooled score.
- **Meanwhile, live:** each player card prints its team's measured row ("Measured calibration")
  beside the price -- a record, not an adjustment. 2024-25 has now had extra looks; fixes are
  confirmed on fresh 2026 weeks.
- Re-measured at round 34's setting (share_conc_targets 60, the live setting once #133 merges):
  receiving yards +2.9, receptions +1.4 (the expert's figures), rushing +1.8, combined +0.6;
  passing unchanged. The cards print these round-34 rows.

## 2026-10-06 (198) -- second expert audit (the early rounds): five pieces hold; injury logic untested, role shapes and tight-end bias

- **Hold up on 2022-25:** the two-stage blend (the largest contributor: receptions 2.1%,
  receiving yards 2.0%, passing 0.9%, both halves); the team-volume weight of 4 games (better
  than 2, tied with 8 and 16 -- the one piece "never backtested"); the early-season blend
  (weeks 2-4 unbiased, 14-16% better than the naive baseline on receiving); carry-share spread
  20 (tied with 10, better than 40); yards-per-carry weight 80 (tied with 20 and 40; 200 and
  400 worse -- the expert withdrew the earlier 200-600 suggestion).
- **The backtest never runs the injury logic** (it prices whoever was active; no handoff, no
  Questionable). The expert's raw measure, same-position teammates' targets actual / projected:
  no key teammate out 0.98; first game out 1.08 (1.03-1.12); continuing absence 1.04
  (1.00-1.07). The live rule adds roughly 10-15% in both cases: about right the first game,
  roughly double in a continuing absence (approximate; the live handoff was not computed game
  by game). Queued: a handoff test by absence age.
- **One yards-per-catch shape for every role** -- reproduced here (round 34's setting, actual
  targets in, outside the 80% range): tight-end yards 14.4% (too wide), wide receivers 17.5%,
  backs 24.8% (too narrow).
- **Role bias** -- reproduced: tight ends' Over at the stand-in line hit 49.0% vs 44.1% on
  catches (+4.9, 95% +2.4 to +7.4) and 54.0% vs 47.4% on yards (+6.6, +4.1 to +9.3); their
  targets ran 5% above projection on the bettable rows (the expert: 3%, 0.4-5.4%). Lead backs'
  receiving targets ran 4% and yards 6% below projection (the expert's figures).
- **Not checkable from the backtest:** who gets priced (depth roles, share thresholds, the
  depth bucket), the new-team snap-ratio scaling, live-vs-fitted rushing weights (low
  sensitivity), the touchdown model.
- **Live meanwhile:** receiving cards print the role's measured row beside the implied-points
  row. **Queue after round 38:** role-specific catch shape and the tight-end level (largest
  remaining bias on the betting path), then the injury handoff by absence age, then rushing by
  game environment (#106 reopened), then the receiving-yards level (#99). Each with a written
  rule and fresh 2026 weeks: these reruns are extra looks at 2022-25.
## 2026-10-06 (199) -- round 38 ships: QB passing scaled by implied points (power 0.2) and level x1.04; the width guard overridden by the user

- Pick by the registered rule (30-setting grid, 2022-24): pass_implied_exp 0.2, pass_scale 1.04,
  no narrowing. Own-volume log loss +0.0099 (+0.0040, +0.0156); calibration by implied points
  6.3 -> 1.8 points (2022-24), 11.2 -> 6.7 (2026 weeks 2-4); conversion better; paired CRPS
  better; 2026 weeks 2-4 +0.026 (+0.003, +0.048); every leave-one-season-out fold positive.
- The pre-registered width guard failed (11.9% outside the 80% range vs 13.8% shipped, further
  from 17-23%): removing the bias brings outcomes inside the range. **The user chose to ship
  over it.** Recorded as an override, not a pass.
- Live: resources/width_params.json; a run without a spread/total turns the scale off and says
  so. The cards' passing calibration rows are re-measured at the new setting (27+: Over 65.5%
  vs engine 56.8%, from 47.1%).
- Round 39 (backs' carries 50% toward the market = round 29): stays in shadow by the user's
  choice; the record grades it. Round 42 (target handoff by absence age): null, the shipped
  handoff is about right in continuing absences (0.99).

## 2026-10-06 (200) -- round 41: tight ends' target share x1.06 ships; the role yards shapes stay

-> superseded by #203 (2026-10-06): round 41 withdrawn on the seed check; te_share_mult back to 1.

- Three registered stages on each role's own rows (reports/round41_receiving_roles.md). The
  tight-end yards shape (1.5) leaned better but was not detectable and went negative on 2026;
  the backs' shape kept 1. **Tight ends' share x1.06 ships**: their receptions own-volume log
  loss +0.0063 (+0.0016, +0.0112) on 2022-24, 2026 weeks 2-4 not negative, every held-out
  season picks 1.06; every market's guard within -0.2%; tight ends' Over-minus-engine gap
  5.4 -> 1.9 (catches) and 7.4 -> 4.7 (yards).
- Live: applied to the tight end's projected share (once; the simulation runs without it).
  The cards' receiving calibration rows are re-measured.
- Still open: tight-end yards too wide and backs' receiving yards too narrow with actual targets
  in (the shapes did not clear the bar); receiving yards' Over 2.6 points above the engine
  overall (round 40, next).

## 2026-10-06 (201) -- round 40 null: the receiving-yards level stays; the queue from the audits is done

- Receivers' yards a catch x1.02-1.06 (with passing's level re-picked): the conversion score
  leans better at 1.04 but the tie rule's pick (1.02) moves the Over by under a point -- kept;
  passing's 1.04 stays best. Receiving yards' Over still runs about 3 points above the engine
  (24-27 implied points +6.0): volume and environment, not the yards a catch.
- The audit queue (rounds 38-42): 38 ships (user override of the width guard), 41 ships
  (tight ends' share x1.06), 39 stays in shadow (user), 40 and 42 null. Open: the receiving
  environment lean, tight-end and back yards widths, the tight-end touchdown chance moving
  with the share (untested; hidden from the reads).

## 2026-10-06 (202) -- third expert review: seed noise outweighs small gains; the engine has not beaten the market at real lines

- **Seed noise** (the expert: nine runs of the unchanged model; reproduced here on the round 38
  and 41 settings): two runs of the same model differ by up to ~0.15% CRPS and ~0.0015-0.0018 in
  own-volume log loss, and the Over chance for the same player-game by 1.7-1.8 points -- so the
  "moves the Over by 1 point" bar is passed by noise alone. Round 34's log-loss gain does not
  replicate on three other seeds (2022-24 -0.00007 / +0.00040 / +0.00077; 2025 negative on all
  three), though receiving-yards CRPS improves on all four and the direct spread measurement
  supports it. Market carries 50% (round 29 / 39) replicates on every seed (+0.51% to +0.63%
  rushing CRPS, 2022-23 clear on its own).
- **Standing rule from here:** a candidate is judged on the average of four seeds
  (`--audit-seed-offset 0-3`), selection and confirmation alike; a gain under about 0.3% must
  hold on every seed; the minimum Over move must clear the seed noise (3.6 points, twice 1.8)
  rather than 1 point. The audit's own differences under ~0.15% are unconfirmed.
- **The live record at Sleeper's real lines** (weeks 2-4, 1,536 graded lines; reproduced): the
  engine's Over chance had no useful relationship to outcomes -- log loss 0.717 against the
  market's 0.692 (a coin flip is 0.693); passing Overs hit 57% against an engine 42%, rushing 40%
  against 47%, tight-end receiving 45.7% against 46.3% (the backtest's tight-end lean is not seen
  live). The cards now print this record first and tell chat to read the market's chance as the
  probability and the engine for workload and role. Stand-in-line calibration ("a model 85%
  wins about 84-85%") is not evidence about real lines.
- **Also from the review:** the passing lean by implied points holds among regular starters
  (0.87 to 1.09, not a backup effect); the verdict labels cannot be passed at this sample size (a
  perfect synthetic model reads INSUFFICIENT DATA on 7 of 8 markets) -- the label gate needs a
  redesign (the user's decision); team-volume dispersion swings 25-53 between seasons and live
  uses one season's value (unmeasured, queued). Leak test exact; synthetic-truth audit passes.

## 2026-10-06 (203) -- seed check: round 38 replicates; round 41 withdrawn

- Round 38 (QB passing by implied points), re-run under three more seeds: gain on 2022-24
  +0.0094 to +0.0099 on every seed (every interval above zero), 2026 positive on every seed,
  the Over moving 4.6 points against 1.8 points of seed noise. **It stands.**
- Round 41 (tight ends' share x1.06): 2022-24 +0.0032 to +0.0063 (one seed not clear); 2026
  weeks 2-4 negative on the seed average (-0.0015) and on two of four seeds; the live record
  shows no tight-end lean. **Withdrawn: te_share_mult back to 1** (knob kept, off; the cards'
  receiving rows back to the round-34 measurement).

## 2026-10-06 (204) -- round 34 kept under the spread rule; round 39 (market carries 50%) ships; the week-8 reversal rule

- **The user's calls**, after the third expert review: keep round 34's target spread 60 and ship
  round 39's market carries. The policy on retroactive rules is applied to both alike: each is
  judged on the evidence its own kind of change is judged on, across the seeds now available.
- **Round 34:** a volume-spread change is judged on the spread check, the own-volume score a
  guard at -0.5% (the scoreboard's standing rule). On that rule 60 passes on every seed (targets
  too spread out in every band, 2022-25; the worst seed's own-volume change -0.00007). Recorded
  as judged under the spread rule, not an override; the receptions log-loss gain it was first
  reported on does not replicate (DECISIONS #202).
- **Round 39 ships MARKET_RUSH_WEIGHT 0.5** (backs' carries half from the market's fitted
  carries, the starting QB's held): rushing-yards CRPS better on four seeds of four (+0.38% to
  +0.63%), both halves clear on three. The live rushing level (Overs 40% vs engine 47%) is a level,
  mostly week 2 (29% on 62 lines; weeks 3-4 44% and 43% vs 48% and 45%), and silent on the
  favourite-underdog direction this change acts on. Scorer-harness parity test added.
- **Reversal rule (written now, before weeks 5-8 are played):** at the week-8 review, revert
  either change if its target market is clearly worse on weeks 5-8 at Sleeper's real lines,
  judged on four seeds. Target markets: round 34 -- receptions and receiving yards; round 39 --
  backs' rushing yards. "Clearly worse": the change's log loss at real lines minus the
  without-change version's, averaged over four seeds, has a 95% game-clustered interval wholly
  above zero (worse). The without-change prices are logged from now on beside the board:
  p_over_spread40 (receptions, receiving yards at target spread 40) and p_over_hist_carries
  (backs' rushing from history carries); the four-seed versions come from replaying the archived
  snapshots (--odds-snapshot) with the seed offset -- that replay tool is owed before the review.

## 2026-10-07 (205) -- fourth expert review (the simulation itself): samplers correct; one random stream per team

- The expert checked every sampler against exact formulas at 2,000,000 draws (team and player
  targets, catches, yards, carries, kneel-downs, QB passing): all correct. Noise in one Over
  chance: 0.34 points on the live board (20,000 draws), 0.56 in the break-even search (8,000),
  1.54 in the backtest (1,000) -- the source of #202's seed noise.
- **Fixed: one random stream per team and stage in the live scorer.** The shared stream gave the
  team simulated second fresh draws whenever the first team changed. Reproduced: a Dallas (away)
  what-if listed 6 Houston lines as moved in the scenario report; after the fix, 0. A CI test
  pins it (props/tests_ci). Every live number shifts once by simulation noise (~0.3 points).
- Backtest draws are now settable (NFL_BACKTEST_DRAWS, default 1,000 so earlier runs reproduce);
  ship decisions keep #202's four-seed rule, and 10,000 draws is the alternative.
- Comments corrected: teammates' targets correlate about +0.06 (the shared total offsets the
  split's competition), not negatively; the backtest CRPS is the plug-in form (~0.05% bias at
  1,000 draws, equal across arms). SKILL.md: never compare a QB's passing line with his
  receivers' summed lines (round 38 scales the QB alone).
- Not changed: passes and runs, and the two teams, are drawn independently -- no effect on a
  single prop; it would matter for same-game combinations, which are not priced.

## 2026-10-07 (206) -- the volume chance on every card; volume and efficiency measured

- **The user's framework:** the engine predicts volume from snap share and game script; the user
  judges the efficiency. "The engine just needs to predict when volume is more than X." Each card
  now prints, per yards and receptions market, the volume the line needs at each efficiency
  assumption (last 10 games with long plays capped -- naming its games by season -- this season
  uncapped, the engine's rate), the engine's chance of that volume, the efficiency the line needs
  at the engine's volume and how many of his games this season beat it. Informational: the
  research CSV is byte-identical before and after.
- **The efficiency is per catch, per completion, per carry (the user's call, measured):** first
  half-season against second, 2018-24, 691 receiver-seasons -- yards a catch 0.57, catch rate
  0.48, yards a target 0.31 (it carries both noises); QBs, 177 seasons -- yards an attempt 0.43,
  a completion 0.40, completion rate 0.46. So the engine supplies catches (targets x his catch
  rate, with the catch luck) and completions (simulate_qb_completions on its own stream, 104),
  and the user judges yards a catch / a completion / a carry. A back's rushing + receiving uses
  both rates on the engine's carries and catches. Receptions keep targets and a catch rate.
  QBs get a luck-capped row (their capped yards a completion, last 10 games).
- **Volume measured first (backtest 2022-25):** targets calibrated (19.6-20.5% outside the 80%
  range, average miss 2.26 vs naive 2.37); catches calibrated (20.8%), but for receivers projected
  5+ only 7.5% land above the engine's 90th percentile; carries too narrow (24.8-27.1%; high totals
  4-5 points low); a back's targets plus carries 22.9%; QB completions 16.9% (7.8% above the 90th);
  team throws 15.2%, slightly wide, average miss 5.82 vs the team's own average 6.12 (1,662
  team-games). Each table carries the note for its volume.
- **Not changed:** the carries width. A wider carries spread is a model change and goes through
  the pre-registered round process, not this informational PR.

## 2026-10-07 (207) -- the luck cap moves to the 90th percentile for every kind

- **The user's call, after seeing 95/97.5 and then 90 on the fixture:** the 90th for catches, runs
  and completions. The cap is the luckless Over check (user: "only for overs anyways"), so a strict
  one is the point. The 10-05 reason for the 97.5th on runs (ordinary runs trimmed) was put to the
  user with the numbers below and set aside.
- **Measured first:** typical caps (2023-24, each player's last 10 games) -- backs 17 / 13 / 9
  yards at 97.5 / 95 / 90 (1.3 runs trimmed a game at 90), receivers 33 / 28 / 22 (0.5 a game),
  QBs 35 / 29 / 22 a completion (1.9 a game). Pull-down at 90 (2018-24): 0.7 yards a carry, 1.0 a
  catch, 1.1 a completion. Half-to-half steadiness at 97.5 / 95 / 90: runs 0.45 / 0.47 / 0.50,
  catches 0.67 / 0.67 / 0.66, completions 0.39 / 0.40 / 0.41.
- **On the fixture:** most receivers need the same catches; deep threats and QBs move most
  (Collins 16.1 -> 14.3 a catch, 5 -> 6 catches; Dak 11.4 -> 10.6 a completion, 24 -> 26
  completions, 44% -> 33%; Javonte 4.1 -> 3.6 a carry, 15 -> 17 carries, 51% -> 36%).
- **It moves no price:** only the luck-free column and the line-fit sentences change; every
  other output is identical apart from run timestamps.
- **The minimum plays for a percentile drops from 20 to 10** (review finding): at the 90th, the
  under-20 fallback (drop only his longest) was far milder than the cap's top-10% trim, a jump at
  the boundary; from 10 plays the 90th caps about his longest, so the rules meet. Rates already
  need 8 catches / 10 carries / 20 completions, so the fallback now covers only 8-9 catches. The
  card's wording drops "unusually long" and "lucky breakaway": it says plays past his 90th
  percentile are capped.

## 2026-10-07 (208) -- the player card is one table

- **The user:** the card was "kind of confusing, lots of tables and numbers everywhere". The
  same few numbers appeared in five places (prop table, workload check, capped-play line,
  volume-chance tables, line-fit sentence) and the live record and backtest calibration were
  repeated on every card. The user approved a one-table mock-up.
- **Now:** one prop table per player with a column per market -- the market's chance first (the
  probability), the engine's chance, the price, the forecast, what the Over needs, the engine's
  volume, the volume chance at each efficiency (luck-capped, this season, the engine's), the
  market's own volume line, the efficiency the line needs at the engine's volume and his games
  that beat it. Under it: role evidence (a QB's workload table), the baseline, and notes naming
  each rate's games. Other books' lines get a small table. The live record and backtest
  calibration print once above the cards.
- **Dropped from the card** (not data the user bets on): the price-based workload check (Sleeper
  Power Plays pay flat multipliers, so a leg's price is not his break-even), the capped-play line
  and the line-fit sentence (the table carries both). The line-fit reads stay in the research
  CSV. workload_table, capped_line and calibration_line are deleted (replaced, not kept beside).
- **No price moves:** every research and record output is identical on the fixture.

## 2026-10-07 (209) -- every report explains how its card numbers are made and how to read them

- **The user, on the one-table card:** "It's a lot of data, as long as there's sufficiently
  detailed explanation on how the data was produced and how to interpret the data." The data
  stays; the explanation is what was thin (a one-paragraph legend, and a plain-English section at
  the end of the report that still described the gap as the point of the report).
- **Now:** "How to read the player cards" prints once before the cards: a row-by-row table (how it
  is produced, how to read it) and a short "Using it" paragraph. The plain-English steps describe
  the market inputs (throws a quarter and backs' carries half toward the spread and total; TDs
  anchored to implied points) and read the book's number as the probability. SKILL.md: chat copies
  the guide before the first card and says how the matchup tables were built; no number goes out
  without its source explained.

## 2026-10-08 (210) -- docs truth pass: every doc, docstring, rule text and report sentence says what is true now

No behaviour changed: text only (docs, comments, docstrings, report and rule strings), one test
renamed, one registry entry added as data. What was corrected, each checked against the code,
config or a report first:

- **QB passing** (score_game.py's report lines, core/props_ask.py's PASS_YDS_RULE, SKILL.md,
  model_registry.md, core/registry.py): "right on average and the right width" (#105) replaced by
  round 38's scale and its measured width (11.9% outside the 80% range, still too wide; #199).
- **The no-labels rule** (props_ask UNVALIDATED): labels return only at the week 8 / 12 / 18
  reviews on weight AND top-tier profit (#151); the live record (#202) leads; "ARE calibrated"
  replaced by the corrected backtest evidence.
- **QB rushing** off the board (#188/#190) where docs still called it priced or "not modelled yet";
  **anytime TDs** priced, logged and graded but hidden (#190), reconciled in SKILL.md.
- **Closing capture and persistence**: the scheduled capture records open / decision / close; chat
  is read-only and writes no archive (SKILL.md, line_archive.md, data_source_matrix.md,
  execution_protocol.md, the scorer's kickoff line). Sleeper is the primary price source.
- **Team volume**: throws 25% and the backs' carries 50% toward the market (#134, #204), not
  "history by default" (SKILL.md, engine_overview.md, methodology.md, model_registry.md).
- **Width settings**: target concentration 60 (#195), eff_sd_rush 0.15 (#189), the passing scale
  (#199), K0 yards per target 80 in methodology's table; a "Current settings" block heads the
  model registry, with forward pointers on rounds 11, 13, 19 and the round-5-10 notes; its
  duplicated Round-7/8/9/10 copy (113 lines, byte-identical) removed and the colliding Round-10
  heading renamed. reports/yardage_harness.md carries a banner pointing at
  reports/current_settings_check_2026-10-06.md for width.
- **The card** (#206-#208): SKILL.md's per-player line-fit reads and gauge now say they live in
  research_*.csv; the card's efficiency rows replace them; the second "premium prop guide" layout
  points at team_matchup_guide.md and the cards. The luck fallback drops the longest play in the
  10-game window, not "this season".
- **Retired or stale**: the must-win pick (#142) in CHAT.md's routing and score_week.py's
  docstring; "weeks 2-3 STRONG 45%" replaced by the live record; the fantasy ledger fills only
  from explicit --record runs, which nothing schedules (#109); CLAUDE.md scopes the draft
  validation loop to the draft engine and adds props/tests_ci to the test command (README too);
  props-ci.yml's comments; props/README.md's layout, settle window and backtest scope;
  README.md's title, layout and the Keefamania draft date; data/external/README.md's real
  overrides.csv header; model_projection retires at 2027 draft prep.
- **Archive**: the Yahoo API access request, the two expert prompts, docs/superpowers/ and the
  2026-08-25 auto-manager plan moved to docs/archive/ (README there); banners name the
  consolidation plan as the successor; docs/draft-day-runbook.md is marked historical.
- **Forward pointers** under #99, #100, #105, #106, #137, #144, #167, #169, #173, #184 and #200.

Found and NOT fixed (behaviour, out of scope): the scorer stamps every line-archive row
`decision` and record_run only fills a missing type, so props/record/lines/ reads `decision` on
every row while the predictions rows carry open / decision / close (line_archive.md now says so).

## 2026-10-08 (211) -- dead code removed: unused engine helpers, finished one-off scripts, the market-carries record fields

- **Why:** the sweep found code nothing calls, constants nothing reads, files nothing reads and
  comments that say the opposite of what ships. Each item was grepped across the whole repo
  (tests, workflows, .bat, nfl.py, CHAT.md, skill/) before it went; anything still used stayed.
- **Engine (props/engine/scripts):** model.SHADOW_MARKET_RUSH_WEIGHT, model.team_environment, the
  Questionable-regime helpers and weights (unused since bce0771), score_game.DEFERRED_MARKETS,
  td_v1.game_probabilities, td_joint.STRUCTURES, research.points_allowed_line (tests only) and
  research._need_cell. score_week: slate_pick_order (test only), TLEGS, and the must-win pick with
  its slate_survival_*.csv (no picks are shown, #142, and nothing read the file; the nfl.py
  --survival flag still answers that the pick is retired). build_priors uses model.norm_name
  (its copy was identical). Comments: market carries 0.5 ships (#204), round 41 withdrawn with
  the knob kept off (#203), teammates' targets correlate about +0.06 (#205).
  width_params.json tuned_on names each setting's selection seasons (a documentation key: it
  moves the resource hash, not a price).
- **One-off scripts deleted** (reports that cite them name the last commit): absence_check.py
  87f67a4, td_compare.py c183f82, td_diagnostics.py 18c36f4, props/tools backfill_engine_stamp.py
  72e05e9, pick_market_env.py 5d78354, rb_takeover_check.py 97a3173, rr_dependence.py 68ac50f;
  scripts/keefamania_trades.py 574c69b (the scrape path; the Yahoo API replaced it).
  absence_check.py left FETCH_ALLOWED.
- **Record:** p_over_mkt_carries and mkt_carries leave record_run and settle (score_game stopped
  writing them at #204; 0 of 2,800 settled and 0 of 5,041 prediction rows held a value) and
  scorecard's market-carries section goes with them. The reversal shadows (p_over_hist_carries,
  p_over_spread40) and p_over_board stay.
- **Draft/fantasy:** two unused names (staged._steps_2_to_4, tracker.FALLBACK_FLOORS); config.yaml
  says pool_lookback and bench_row_wins_dedupe are inert and session_log is permanent; the
  projections docstrings say model is the default (Omnibeta live) and Keefamania selects
  external. draftkit/, scripts/ and tests/ import core.ids / core.scoring directly; the
  draftkit.ids and seasondata.score_projection shims stayed until manager/ moved off them -- it did
  in #212, and both shims were deleted in the same sweep (draftkit/ids.py gone; tests import core.*).
- **Release:** data/external/fantasypros_history/ shipped to chat because fnmatch's * crosses "/"
  in the data/external/*.csv glob; it moved to data/raw_history/fantasypros_history/, which no
  release or harness rule matches.
- **Evidence, no price moved:** the DAL@HOU fixture (props/tests/fixtures/report_dal_hou, week 4,
  --no-scenarios) run before and after: all ten CSVs (bet_card, betting_card, confidence,
  fantasy_points, joint_td, ladder, player_params, research, shadow_log, td_board) identical
  column by column except snapshot_utc (bet card) and logged_at_utc (joint TD, shadow log); the
  report identical line by line except the two lines that carry the price snapshot time and the
  kickoff clock. The same two-run comparison on the unchanged code shows the same columns
  differing. Tests: 2038 passed, 8 skipped.

## 2026-10-08 (212) -- the in-season auto-manager's cron stack is retired (the user's call)

- **Why:** it had no schedule since 2026-09-25 (#109), ran only when dispatched by hand, and
  duplicated the fantasy commands (`nfl fantasy lineup / waiver / trade / scenario`) for lineups,
  waivers and trades. Two engines answering the same question is what the consolidation plan
  forbids ("no parallel engines").
- **Deleted (the cron wiring):** `.github/workflows/weekly.yml` and `gate.yml`;
  `scripts/gate_guard.py`; `scripts/VEGAS REFRESH.bat` (its snapshot in `state/vegas/` was read
  only by the cron's lineup and scout); the `python -m manager gate / cron / --module /
  vegas-refresh` entrypoints; and the manager modules only that path used: `jobs`, `gate`,
  `triggers`, `clock`, `deliver`, `phone`, `injuries`, `scout`, `lineup_opt`, `vegas`, `games`,
  `trade_watch`. `notify.yml` now watches `props` only.
- **The trade radar is retired too (the user's call: no trade search is needed;
  `nfl fantasy trade` scores a named trade):** `trade_radar` and what only it needed --
  `marginal` (price / accepts / verdict, the injury discount), `market` (FantasyCalc), `ecr` (the
  rank panel) with `fantasypros.overall`, `waiver_brief` (the free-agent pool), `faab`, `usage`,
  `age_decay` -- plus `fantasypros.crosswalk`, `yahoo.load` / `injury_overlay` and the
  browser-scrape snapshot fallback (only the radar, `scripts/keefamania_trades.py` and tests used
  them), `Store.first_time` (the radar's dedup; the Store's delivery and bid-history methods went
  with the cron), the unread `inseason.age_decay` knob, and the fetch allowlist entries for
  `manager/usage.py` and `manager/waiver_brief.py`. `scripts/keefamania_trades.py` goes in the
  same sweep (the dead-code PR).
- **Grep-verified:** nothing in `fantasy/`, `core/`, `draftkit/`, `nfl.py`, `CHAT.md`, `skill/`,
  `props/` or `scripts/` imports any deleted module (`draftkit.market` is a different module, and
  `briefs.playoff_odds` keeps its caller inside briefs). 23 test files went whole; the cron and
  radar tests inside 8 more were cut, keeping their draftkit, consensus and Sleeper tests.
- **Kept, because the fantasy commands import them:** `yahoo_api`, `yahoo_sync`, `yahoo_context`,
  `yahoo` (now only `api_entries`, `yahoo_id_map`, `_flat`, `YAHOO_STATUS`; `fantasy/league.py`
  reads the synced copy through `read_cached` on a host without credentials, so `python -m
  manager yahoo-sync` -- the one entrypoint left -- and `scripts/YAHOO SYNC.bat` stay), `context`,
  `consensus` and `fantasypros` (registered: provisional / live), `store` (kv only), `ledger` and
  `provenance` (`fantasy lineup --record` emits ledger rows). The ledger's grading functions stay
  as harness code although the Tuesday job that called them is gone; the consensus registry note
  now says grading is by hand.
- **Shims:** the kept modules import `core.ids` and `core.scoring` directly instead of the
  `draftkit.ids` / `seasondata.score_projection` shims (pure re-exports, so identical behaviour).
- **State:** `state/week_plan.json`, `state/gate_hours.json`, `state/messages.json`,
  `state/seen.json` (and their `state/keefamania/` copies) and `state/vegas/` were written only by
  the cron and the radar; they are removed in a state-only commit on its own branch,
  sweep/retire-manager-state (hygiene.yml fails a PR that mixes state with code). `kv.json`, the
  ledgers and the Yahoo sync stay.
- **Undo:** git history. The last commit with the cron stack and the radar is b2341d3; restoring
  the files listed above from it (and re-enabling the workflows) brings them back as they ran.

## 2026-10-08 (213) -- repo hygiene: per-run outputs stop being tracked

- **The repo sweep (the user's approval, 2026-10-08):** files that every run rewrites showed as
  modified in every checkout and read as current to an agent. Now ignored and untracked (kept
  locally): data/processed/season/ (transactions.jsonl, rewritten by draftkit/seasondata.py),
  reports/adp_movers.md, survival_calibration.md, survival_fit.md / .json (scripts/fit_survival.py
  outputs), and the week-1 briefs waiver_brief.md, lineup_brief.md, early_check.md (draftkit
  briefs, last written 2026-09-11). exports/ (files made for the user) and scratch_* are ignored.
- reports/survival_fit_study_2026-09-05.md / .json are now tracked: draftkit/tracker.py cites them.
- Nothing reads any untracked file as an input (grep of draftkit/, scripts/, props/, tests/).

## 2026-10-08 (214) -- the market-implied volume on every card

- **The user (2026-10-07), on finding the market's expectation from its price:** yes to a row that
  shows it. Not by Poisson (it assumes the spread equals the mean; targets are overdispersed and
  yards are not counts): the engine's own break-even search is aimed at the market's no-vig Over
  chance instead -- his share moved, his catch rate and yards a target (or a carry) held at the
  engine's -- and the workload where the engine's chance equals the market's is the
  market-implied volume. Receivers: targets (and catches at his catch rate); backs' rushing:
  carries. Not computed for passing or rushing + receiving (no share search there).
- **Anchored to the main run:** the search uses fewer draws, so at the engine's own volume its
  chance can differ from the main run's by about a point; the target moves by that difference,
  so the row sits above the engine's volume exactly when the market's chance does (25 of 25 rows
  on the DAL@HOU fixture; before the anchor, 24 of 25).
- **Read it as:** the volume the price implies IF his efficiency is the engine's. One price
  cannot separate more volume from better efficiency; the card guide says so.
- **No price moves:** the research CSV gains market_volume, market_edge and market_catches; every
  other output is identical on the fixture.

## 2026-10-08 (215) -- the expert review of the TNF read: root causes, then fixes

- **The review:** 33 points on the TB at DAL read (v3). Each was verified against the data the
  engine read and classified by root cause before any fix (the user's rule: diagnose first).
- **Code (9):** section 4 called a practice-only injury report "published" and read only game
  statuses, so defenders who missed practice (Winfield, Morrison, Dennis, Overshown, Durant)
  showed as "no designations" -- the PRICES were right (injuries_with_fallback fills Sleeper's
  status for practice misses), only the display was wrong; the small-sample capped label; two
  completion projections; labels without sources (ESPN depth chart, most-used linemen); the
  combined row's lumped count; an unmeasured "main line unaffected" claim.
- **Weak rules (10):** "read the market's chance as THE probability"; "a big gap usually means the
  market knows"; "one game in ten lands below the range" (measured coverage differs by market);
  volume rows read as needs; "luckless"; pooled biases nudging single players; no rule to compare
  legs on market chance or to tie validation to a version; closing conditions that ask the writer
  to compute combinations the table does not show.
- **Process (14):** the read's 14 player narratives were hand-written and shipped with no step
  re-deriving each claim (arithmetic: 20 x 8.5 = 170 for a 181 line; 3 x 9 = 27 for 29.5;
  teammate usage generalised; snaps "unchanged" at 82 -> 86%), and nothing reviewed an analysis
  the user bets on -- the user's approval stood in for the check.
- **Fixes, by cause:** code -- report_state / defense_cell / injury_note (practice-only stated,
  every defender who missed practice listed with the prices' own status and its source), Out
  defenders in section 7, the small-sample label, one completions number, the combined split,
  the rushing-width row rewritten; rules -- "best available estimate", the measured range
  coverage, average-production thresholds, capping as a sensitivity check, the causes of a gap,
  legs compared on market chance, biases never applied to one player, validation names its
  version; process -- CLAUDE.md: an analysis the user bets on gets a verification pass by a
  separate agent before delivery; SKILL.md / CHAT.md: every volume x efficiency is shown worked
  and checked, usage claims come from the player's own rows, injuries follow section 4.
- **No price moves.**

## 2026-10-08 (216) -- section 7's defensive starters read the depth chart's own spots

- **Found** testing the skill on TNF (nfl-v1.58): section 7 named only Winfield of the five
  Out defenders. Morrison (TB RCB, rank 1) and Overshown (DAL LILB, rank 1) are starters and were
  dropped; Dennis, Nelson and Durant are rank 2 and rightly left out.
- **Root cause (code):** the starters filter matched the depth chart's `pos_abb` against the injury
  report's positions (DEF_POS: CB, LB, DE...). The depth chart names spots by side (RCB, LILB, LDE,
  NB...), so only FS / SS / MLB / NT ever matched. **Process:** #215's test built its depth chart
  with the report's codes, never the feed's real ones, so it could not see the mismatch.
- **Fix:** `research.def_starters` reads a defender from the feed's own group (`pos_grp` 'Base 3-4
  D' / 'Base 4-3 D'), so a renamed spot still counts (the 15 spot codes of the 2026 feed are the
  fallback), and from the last chart before kickoff, as the offence does. `research.defense_out`
  joins starters to the prices' status by gsis_id alone (the report's position is no longer a
  second filter). Tests use the real codes, an unknown code, the cutoff, and section 7's row.
- **No price moves:** the DAL@HOU fixture's CSVs are byte-identical; the report gains the row.

## 2026-10-08 (217) -- one run, one set of reads, three versions: the QA/QC and agent versions

- **The request (user):** a game read in three versions. An external PDF for readers who want the
  rationale and the supporting data. A QA/QC version for chat, the same story with the backend
  detail for troubleshooting. An MD for another LLM agent that explains the engine end to end:
  repository, data connections, tests, results, and how the read reaches the external reader.
  User's calls: external reads are CONDITIONAL ("if X, this leg fits and needs Y"), keeping #142;
  all versions render from one run plus one structured reads file, behind a mechanical check. The
  PDF waits for the user's format guide.
- **The run as data:** score_game writes `run_<slug>.json` (write_run_export): every card's inputs
  (volume_cells now carries the numeric `rate` behind each row and `need_rate`), section 4's
  players (research.injury_rows, by injury_cell's rule), section 7's gaps, the sources table, the
  model states. Informational: the fixture's CSVs and report are byte-identical.
- **The check (publish.check), from the expert review's process causes (#215):**
  - the leg is on the board at its side and line;
  - every volume x efficiency is recomputed against floor(line) + 1;
  - every rate is a card row, or the read labels it hypothetical;
  - every cite matches the run's number at the precision written;
  - every number in the prose traces to a cite, a need, the line or the game frame;
  - injuries match section 4, and an injured player the prose names must carry an entry;
  - pick language and "the probability" are refused.

  One failure renders nothing. Judgment (whether a condition is plausible) is not checked; the QA
  version leaves it to the reviewer.
- **The versions:** `<slug>_qa.md` holds the read, each leg's support and role tables, the
  backend (rate windows, calibration notes, flags), every check, section 4 and section 7, the
  sources and the model states. `<slug>_agent.md` holds the system map and schemas
  (resources/agent_guide.md), this run's sources, data_source_matrix.md and engine_overview.md
  embedded verbatim, the model states, and the release's CI read from GitHub. The suites ran on
  the merging pull request's head, so the API is read there as well as on the tag's commit; if
  it cannot be read, the file says DATA MISSING. The file ends with the field map, the reads,
  their checks and how to reproduce the run.
- **Chat:** `nfl.py props publish AWAY@HOME --reads FILE` (CHAT.md, "Publishing a read").
- **Tested** on TNF (TB@DAL): a correct read passes 21 of 21 checks. A copy with five planted
  errors fails on all five: 18 x 3.7 = 66.6 claimed to reach 67, "best play", an untraced
  "12 targets", Mingo called Out, and a rate not on the card. The checker also refused my own
  "the script both legs lean on" ("lean" is on the betting list; kept strict, rephrased).
## 2026-10-08 (218) -- the user's report format guide for the QA/QC version and the external PDF

- **The guide (user):** a matchup brief in five sections, then Passing, Receiving, and Rushing and
  combined yards. Every card answers what the line requires, how that compares with the
  market's and the engine's workload, and whether the matchup supports it. Reviewed against the
  run's data before adoption.
- **The user's four decisions:**
  - It applies to the PDF and the QA version, and chat's in-conversation read stays on the team
    guide.
  - Each player appears once, in his main market's section.
  - The scenario table is backed by a margin model, built and tested first.
  - The verdict words are defined mechanically, and "stronger language" is dropped.
- **Review changes adopted:**
  - The yards column's catch chance is labelled as only the catches, with the engine's Over
    beside it.
  - The reliability note keeps the live record (computed from research.LIVE_RECORD: 0.717 vs
    0.692 over 1,536 lines).
  - The assumptions are drawn from section 7, and its full table stays in the QA version.
  - The comparative claims become citable data.
- **The margin model (margin_buckets_v0):** pre-registered in
  docs/plans/2026-10-08-report-format-design.md, fit 2018-21 and tested on 2022-25 closing
  spreads (scripts/fit_margin_model.py, reports/margin_buckets_v0.md).
  - The empirical model beat the baseline's log loss (0.911 vs 0.939) but missed calibration:
    2022-25 games finished closer than 2018-21, so within one score was under-called by 4-7
    points.
  - The normal model failed both tests.
  - Nothing ships; the table prints "not estimated". It was not re-tuned against the test
    seasons. A v1 needs its own pre-registration, for example a fit on recent seasons only.
- **Data added to run_<slug>.json (informational; the fixture's CSVs are byte-identical):**
  - ESPN's DraftKings moneylines and opening lines, and the margin-free win chance;
  - the market fit's workload alone;
  - unit ranks;
  - points allowed with their parts;
  - the team-volume check;
  - the Questionable if-out moves;
  - the header, the weather line and the live record.
- **Reads v2 and the checker:**
  - The team brief's narrations may quote any number its tables show.
  - Personnel statuses are checked against section 4 and the QB change.
  - The opening must be three sentences, with two or three assumptions.
  - A verdict word in the prose must be the one the card computes.
  - Every v1 check stays.
- **The verdict words, by definition,** at the trimmed rate (this season's for receptions):
  - *requires better gains:* only the engine's rate clears at its workload;
  - *requires more work than the engine expects:* no rate clears;
  - *requires a rebound:* the need is above last game's targets or carries;
  - *attainable:* none of the above.
- **Renders:** publish_render.py. The QA version follows the guide with the backend and checks
  under each section. The agent version adds the margin record and the live record. The
  external PDF waits for a PDF library decision.
- **Tested on TNF (TB@DAL):** a v2 read of Prescott, Lamb and Williams passes 33 of 33. The
  checker refused "leans" twice in my own drafts, and they were rephrased.

## 2026-10-08 (219) -- the external PDF

- **What:** `publish_pdf.py` typesets `publish_render.render_external`. That is the guide's
  structure from the same run and reads as the QA version, without the backend, the checks, the
  model names, the decision numbers or the release internals. The PDF holds exactly the checked
  Markdown's words and numbers; the module only lays them out.
- **Library:** reportlab 4.2.5 (the user approved the install), in requirements.txt. Fonts: the
  Bitstream Vera family bundled with reportlab, embedded, so the page is the same on any machine.
  Vera has no arrow, so `->` is written out ("10.7 targets (8.0 catches)", "...: 67%").
- **Where it runs:** `publish` writes `<slug>.pdf` beside the QA and agent versions. Without
  reportlab it prints `PDF skipped` and still writes the other two. The PDF tests live in tests/
  (the root suite installs requirements.txt), because props/tests runs before every capture and
  must not depend on reportlab.
## 2026-10-08 (220) -- the full report: market-priced scenarios, the line against the middle, rushing vs combined, every player

- **The user's asks** (TNF review), each diagnosed first:
  - **Missing scenario likelihoods.** The cause was the failed margin model (#218): its fit
    window held 2021, the loosest season in the decade, so it under-called close games (a weak
    modelling rule, not code).
  - **The market's chance always ~50%.** On Sleeper, 84% of TNF's 31 lines priced 45-55%.
    Sleeper moves the line, not the price, so the market's view is the line itself (a property of
    the source).
  - **Combined yards never discussed.** The guide asked for that comparison and only receptions
    vs yards was built (a render gap).
  - **Only three players.** My test sample covered three; the report showed only players with a
    written read (a coverage gap).
- **Scenarios from market prices** (the user's pick over a model v1):
  `research.alt_spread_scenarios` reads DraftKings' alternate spreads together with its main line.
  The main line is absent from the alternates: on TNF, DAL -8.5 sat only under `spreads`, and the
  first pull found no pair. The favourite is DAL -8.5 against TB +8.5, the underdog TB -8.5
  against DAL +8.5, margin removed; within one score is the rest.
  - TNF: DAL by 9+ 52%, within one score 39%, TB by 9+ 9%. Consistent with the moneyline's 80%
    Dallas win.
  - Cost: `--scenario-prices`, two credits. `nfl.py props game` asks for it; the scheduled
    captures never do, and it is skipped under COMPARE_QUOTA_MIN.
  - Market data, not a model: nothing to register. margin_buckets_v0 stays failed; its status is
    the fallback note.
- **The line against the middle:** Table A gains the engine's middle and its gap to the line. The
  closing paragraph says where the market sets the line and how it is priced, instead of "the
  market favors neither side".
- **Rushing vs combined** on every back's card:
  - both lines, the engine's middles and chances;
  - the combined line minus the sum of its parts' lines, against the same gap in the engine's
    middles (yards come in bursts, so a sum's middle runs higher). TNF Williams: +6.5 vs +4.3.
  - his receiving role, last game against before;
  - the rule: combined fits when its line is no higher than its parts justify, his receiving role
    is showing, and the script is uncertain. The engine draws rushing and receiving
    independently, so the script hedge is judgment, not in the numbers.
- **Every priced player:** a written read's full card, or a data card (tables and computed
  verdicts, marked "no written read"). The QA version counts coverage; CHAT.md asks for reads on
  every player the user is likely to consider.
## 2026-10-08 (221) -- the customer version's layout and editorial style

- **The user's rules** (props/engine/resources/customer_style.md):
  - the guide's layout;
  - generous whitespace;
  - compact tables with explanations beneath;
  - 2-4 sentence paragraphs;
  - bold only the decisive takeaway;
  - purposeful, concrete football prose;
  - technical terms explained once;
  - conditional, direct recommendations;
  - narration in the order requires -> engine expects -> matchup -> choose;
  - an edit pass before delivery.
- **Render** (customer version only; the QA version keeps its detail):
  - one shared "How to read the player cards" note replaces the per-card footnotes;
  - compact table labels and short verdict labels;
  - the combined column moves from Table B into the rushing-vs-combined table, which gains the
    verdict;
  - the card closes in the user's order, then the branches;
  - bold only on the requirement, the chosen market and its failure condition, with the failure
    condition attached to the chosen leg (it had landed on the alternative);
  - branch arithmetic that multiplies out as shown;
  - plain market, unit and weather notes, and the guide's "Updated:" header line;
  - wider spacing in the PDF.
- **Checks:** no prose field over four sentences; vague matchup phrases ("favorable matchup",
  "smash spot") refused; at most one bold phrase per paragraph.
- **Found in the edit pass:** my own explanations repeated the generated close and the matchup
  sentence, and the section narrations restated their tables. They were rewritten to state
  conclusions.
- **Also found:** odds_client's response cache sat inside the engine folder, so a run that reached
  The Odds API changed the hash of the engine that ran. `cache` is now excluded from the hash (a
  latent bug: it would have cost the record its release tag whenever a capture fell back to The
  Odds API).
## 2026-10-08 (222) -- the customer card exactly as the guide lays it out, and Parlay Fit

- **The user:** "your player props section is still not exactly like the guide; it has way too much
  data". The guide was also updated (Parlay Fit, horizontal rules, Table A/B captions, missing
  inputs).
- **Diagnosis:**
  - **Code: I had added what the guide forbids** ("keep the supplied column structure; do not add
    extra columns or summary tables"):
    - an engine-middle column in Table A;
    - a Table B with a column per market and three extra rows (book line, market-implied workload,
      verdict);
    - a receptions-vs-yards table;
    - a rushing-vs-combined table on every back.
  - **Process:** I built from an earlier guide revision and did not re-check against the updated
    one.
- **The card now:**
  - "Name · team · position";
  - engine workload and basis (generated from usage when no read was written);
  - Table A in four columns;
  - Table B in three columns for the read's market;
  - the short Table B footnote with the samples;
  - the book's volume line and market-implied workload in one sentence;
  - the guide's closing read: market -> engine -> trimmed requirement -> matchup, with the
    catches-vs-yards or rushing-vs-combined comparison as a sentence;
  - two if-then bullets with the price.

  The production-path table appears only on a combined-yards leg; "Unavailable" marks a missing
  gain reference.
- **Document:**
  - horizontal rules between team sections, before the player sections and between cards;
  - definitions, reliability and missing inputs in one Notes section at the end;
  - a Parlay Fit section after the cards.
- **Parlay Fit (reads.parlay, required):**
  - the opening;
  - the proposed ticket;
  - up to five pairs, each with a relationship, a reason and guidance;
  - one practical closing sentence;
  - "Parlay value not assessed" (no joint probability is claimed).

  The checker refuses a relationship the legs contradict:
  - a direct conflict needs the same player and stat with no result where both win;
  - shared exposure is one player;
  - opportunity competition is teammates;
  - production tension is a quarterback and a teammate's receiving.
- The QA version keeps its detail and adds Parlay Fit with its checks.

## 2026-10-09 (223) -- round 43 null: the league-anchored blend beats the player's own last 10 games

- **The question (user, 2026-10-08, after Irving's receiving-yards Over lost six times):** why
  does the engine pull a player's efficiency toward the league average? Replace it with his own
  last 10 games, long plays capped at his own 90th percentile (the luck cap).
- **Round 43 (reports/round43_own_rates.md, pre-registered):** catch rate, yards per target and
  yards per carry each tested alone against shipped, conversion log loss, four seeds, 2022-24,
  confirmed on 2026 weeks 2-4. The stand-in lines read the shipped rates in every arm;
  `--own-rates off` reproduces main column for column.
- **Amended before any registered read:** a 2021 smoke run (rates only) showed the capped
  average runs low for everyone (receivers -13%), so the capped yards take a long-play add-back
  by position from last season; the minimum Over move is 1.8 points on four-seed averages and
  1.0 on exactly scored receptions (#202's 3.6 is single-seed noise). Both came out of the
  smoke run and the code review (7 findings: 5 fixed; core.fetch skipped because the engine is a
  standalone release, config placement deferred to a ship).
- **Result:** catch rate -3.7% and yards per target -3.2% on their markets, worse on every seed,
  every position and on 2026; yards per carry +1.0% on every seed but not detectable and
  negative held out and on 2026. Nothing ships. The own rates match the blend's level; they are
  noisier.
- **Irving:** the own rates would have priced his receiving Over higher (his 2025 was strong);
  the slot average pulled him down. The miss is last season outweighing this one -- a recency
  weight is the next candidate round, beside showing each player's record on the exact call.
- `backtest.py --own-rates` stays as the reproduction switch (off by default, as round 37's).

## 2026-10-09 (224) -- the record joins players by ID; a played zero is graded; truncated downloads refused

- **The weak spot (user):** prediction rows and line-archive quotes carried names only, so settle
  graded every call by team + name, with two looser fallbacks (initial + surname within a team, a
  name across all teams). The engine also matched each book line to its player by name, though
  Sleeper names the player by its own id.
- **Measured before fixing:** all 2,718 graded rows had joined on team + full name; none used a
  loose key, so no call had been graded on the wrong player. The stats file holds 20 keys shared
  by two players on the loose keys (two B. Robinsons in Atlanta, two Byron Murphys league-wide).
- **Found on the way, and it did move the record:** 11 player-weeks (34 calls) were players who
  took offensive snaps and recorded nothing (Jeudy 36 snaps, Bourne 42). With no stat row they were
  voided; the book grades them at 0. Graded, the Overs go 48.7% -> 47.4% and the Unders 51.9% ->
  52.5%: the record flattered the engine's Overs by about 1.2 points. Settle's `dnp` status was
  unreachable (every miss read `unjoined`).
- **And:** core.fetch accepted a body shorter than its Content-Length (a 751 KB weekly-roster file
  for 3.4 MB replaced the good copy). The engine's own downloader (urlretrieve) already refused
  short bodies.
- **The fix:** Sleeper lines carry `sleeper_id` and `gsis_id` (Sleeper's player file leaves gsis
  empty for most players, so nflverse's weekly rosters map one to the other); a line joins to our
  player by gsis first, by name without one, and an exact name naming a different player of ours
  is a failed match. Prediction rows keep `gsis_id`, `sleeper_id`, `join_how`. Settle joins by
  gsis (older rows via that week's roster); the loose keys are gone; no stat row + an offensive
  snap = graded at 0, no snap = `dnp`, no snap counts yet = `pending` (never overwriting a grade),
  no id = `unjoined`. **Assumption, unverified:** "played" is an offensive snap; a special-teams-
  only game is voided, which may differ from Sleeper's rule.
- **Checked end to end** on CHI @ GB (week 5, Sleeper): every line matched by gsis, every quote and
  row carries both ids, all 13 ids agree with the stats file. Code review: 7 findings, all fixed.
- The settled record is regraded by the next scheduled settle (weeks 2-5), not by hand.

## 2026-10-09 (225) -- market first: the card restates the line as workload; a Power Play leg's break-evens; your view relative to the line

- **The change (user, 2026-10-09):** the engine stops competing with the book and translates the
  line. Its own Over chance had been the headline, and at real lines it loses to the market (#202),
  so the gap it reported was not information. The question for the user becomes: does he get more
  or less work than the line assumes, by enough, and why.
- **The card, top to bottom:** the workload the line assumes (the market-implied volume, at the
  engine's efficiency, #214); the workload a Power Play leg needs on each side, at the hurdle
  payout ** (-1 / picks) from resources/power_play.json (4 picks at 10x: 56.2%; 5 at 20x: 54.9%),
  with how far apart the two sides sit; the market's chance; then the engine's volume, forecast and
  efficiency rows; the engine's own chance LAST, labelled a reference. The research table, the
  slate preview and the scenario table judge sides against the hurdle, not a single pick's price
  (a Power Play leg's price is not its break-even, #208).
- **The efficiency grid (user, the same day: "yards per carry is in the equation"):** under each
  card's table, what a leg needs at his luck-capped rate, his rate this season and the engine's.
  Carries and targets are the opinion to form; efficiency moves only for a reason. The default is
  not switched to his recent rate: round 43 measured the engine's blended rate as the better
  predictor for receiving and the recent rate no better for carries. The engine-rate row reuses the
  main search's numbers. Built only where someone reads the cards (scheduled captures skip it).
- **Your view relative to the line:** `--assume "<Player>: carries=+2/+4/+6"` (targets the same)
  is that many more or fewer than his line assumes; a range is averaged 1 : 4 : 1 and judged against
  the hurdle. A relative view keeps the engine's efficiency error out of the comparison.
- **Tried and dropped the same day:** a fixed "too close to call" cut (break-evens within 1.25
  units of the line). On the DAL-HOU fixture it flagged nearly every line -- the 56% Over sits
  about one unit above the line's workload for almost everyone (Lamb +1.0 targets, Javonte
  Williams +1.3 carries), because the engine's ranges are too narrow and so make one unit look
  decisive. The card shows the span instead; the width round comes next. The grid also shows the
  simulation tops a lead back out near 19 carries (the share rescale), a width-round item.
- **Prices do not change.** The Power Play searches and the grid run only where someone reads the cards: a scheduled capture (--no-scenarios) skips both and keeps its old cost. Code review: 7 findings, all fixed (four documents still promised the dropped close-call mark; a relative view could read another book's line; a grid failure could cost the report; the scenario's Under counted pushes).
  The customer PDF keeps the user's guide layout (#222) until the user decides whether it changes.

## 2026-10-09 (226) -- step 1 of the measurement list: your volume reads graded against the line's; archived quotes keep their real snapshot type; averages say so

- **Your volume view in the journal (expert list item 7):** the market-first method (#225) pays only
  if the user's read of a player's workload beats the line's. A bet on catches, receiving yards or
  rushing yards can now carry the view (`--view "+2/+4/+6" --line-assumes 15.3`, or a leg's
  `view=` / `assumes=`), resolved to low / likely / high in targets or carries; the Tuesday grade
  records the actual volume, and the scorecard adds "Your volume reads against the line": whose
  number landed nearer, the average miss of each, whether the view pointed the right way (the actual
  landing ON the line is not the right way), and how often the actual fell inside the range. A few
  dozen reads say little; it is the measure that matters, not a verdict yet.
- **Archived quotes keep the capture's real type (item 8; code bug, found while building it):** the
  scorer stamped `decision` on every archived quote, the record reader only filled a missing type,
  and the archive key carries the type and the line but not the time -- so a Thursday open quote at
  the same line as Sunday's was REPLACED by it, and opens and closes could not be told apart. The
  record reader now owns the type: the capture's own, judged per quote -- the guard calls a whole
  run 'close' when only its soonest kickoff is inside the hour, so a quote whose own kickoff is
  further out than the guard's close window is a 'decision' (from the quote's kickoff and retrieval
  time). It works with any pinned engine; the scorer is unchanged. Code review moved it here from a
  first version that also stamped the type in the scorer: two owners, and the run-level 'close'
  landing on later games. Prediction rows keep the run-level label (calls.last_per already handles
  it); moving them to per-row is the listed follow-up. Quotes archived before
  this stay as they are: the replaced opens are not recoverable.
- **Averages say "average" (item 2's labelling half):** the engine's volume is a mean shown beside a
  median forecast, and line / mean volume is the rate at which the AVERAGE game reaches the line --
  less than a 50% Over for yards, which big games pull up. The rows now read "Engine's volume
  (average)", "Engine's forecast: middle game", "At the engine's average volume, an average game
  needs", and the gauge sentences "an average game of 90 yards takes about ... carries;
  we project ... on average". The chances beside them were already right; only the words change.
- **The methods line printed dispersion fits nothing reads (item 14):** the per-player receptions and
  carries dispersion formulas in the report's model notes are not used by the live sampler (team
  draws split by share concentration replaced them; the receptions fit survives only in the
  backtest's legacy draw). The line now prints the team volume r and the share concentrations the
  sampler does read; methodology.md marks both fits.

## 2026-10-09 (227) -- the carries miss is in the split, not game script; round 44 registered (an early-exit chance); a shape rule for the scoreboard

- **The question (user):** before another width round, find which stage of the backs' carries draw
  is too narrow and whether the score drives it. experiments/game_script_carries.py (code-reviewed
  twice before its output was read) grades the two stages alone on the shipped engine's saved
  harness runs (2022-24, 2026 weeks 2-4): team carries are calibrated (17.5% outside the 80%
  range) and swing with the score, which the team width already holds; a back's carries given the
  team's actual total are too narrow (26.7% outside, scratches excluded), on both sides about
  equally, not driven by the score (correlation 0.04), and the extreme low end is 3x too thin for
  RB1s (games with 40% or less of the expected carries: 5.0% happened, 1.7% allowed). The two
  stages recombined reproduce the harness's carries PIT (26.8% vs 26.9%).
- **Round 44, registered before any run (reports/round44_carry_exits.md):** a mean-preserving
  early-exit chance per back per game (share x Uniform(0, 0.4), the lost share to his teammates),
  gridded with a slightly wider split; selection 2022-25, confirmation 2026 weeks 2-5, four seeds.
- **Scoreboard amendment, made before the read (user's choice of three):** a change to the shape
  of a volume draw is judged on the own-volume score at the stand-in lines and the PIT tail it
  targets, with the spread check as a guard. The spread check measures variance in stable roles,
  reads 1.01-1.06 for carries, and would reject any added spread by construction; it stays the
  judge for plain concentration changes. Part of the split's miss is the projected share being
  wrong in that game (role drift), which this round does not touch.

## 2026-10-09 (228) -- round 44 null: an early-exit chance fixes the carries tail but not the price at the line

- **Result (reports/round44_carry_exits.md, four seeds, 2022-25):** the best setting (a 3% exit
  chance, split 20) beat shipped by 0.03% on the rushing-yards own-volume log loss, inside the
  registered tie, so shipped is kept. The shape moved as designed (carries below p10: 12.1% ->
  10.8%), but the Over chance at lines near the middle barely depends on a rare deep cut. A wider
  split (15) alone scored worse. 2026 weeks 2-5 stay unread for the running-game family.
- **For the user's bets:** the engine allows RB1 collapses (40% or less of the expected work) a
  third as often as they happen, which matters most for Overs that need the full workload; at
  the stand-in lines the best setting moves the chance by 0.8 points on average, a gain indistinguishable from zero. The rest of the split's miss is the projected share
  being wrong in a given game (role drift), which this round did not touch and has not been measured.
- **The option stays in the sampler, off** (carry_exit_rate 0, call for call the shipped draw),
  like the round-41 knob, unless the user prefers it removed.

## 2026-10-09 (229) -- legs are ranked by the evidence against the line, never by the engine's own chance

- **The miss (user, after the Bucks TNF loss):** "the supposedly strongest leg was the only one that
  fails." Irving's receiving Over was ranked strongest on the engine's own chance, which has run high
  at real lines (#202) and which the market-first card (#225) already puts last as a reference.
- **The rule (CHAT.md, props/engine/SKILL.md fast path):** how well a read holds up is how far the
  role evidence puts his workload past the Power Play workload, whether his earlier role clears it
  too, and how far apart the card's two sides sit. A line whose sides are about one pass or carry
  apart cannot top a ranking; the engine's own Over chance and its gap to the market never order legs.
- No price changes.

## 2026-10-09 (230) -- each card shows the engine's graded calls on the player in that market

- **Why (the user's earlier ask; the Irving case):** the engine priced Irving's receiving Over at
  64-70% six times and lost all six, and nothing on the card said so. The card's last row now shows
  his settled calls in that market this season: how often the Over hit, and the Over chance the
  engine and the market gave on average ("Over 0 of 6 (weeks 2-5); engine said 67%, market 52%").
- **How:** the settled record (the repo copy inside the repo, the published copy in chat, cached six
  hours), Sleeper's calls before this week, one a game (the latest when two engine versions called
  the same week -- caught by a hand check: Lamb's week 3 counted twice). Joined by player ID; rows
  settled before IDs were recorded (#224) join through the season's roster by name and team, never
  name alone. Captures skip it; an unreadable record shows no row. No price changes.

## 2026-10-10 (231) -- chat fetches the release file by file when the tarball host refuses

- **The failure (user, 2026-10-10):** Keefamania "failed to load" in chat. The bootstrap read the
  lock (nfl-v1.69) from raw.githubusercontent.com, but codeload.github.com answered HTTP 403 for
  the tarball, so chat ran the release bundled in the installed skill: nfl-v1.20 (built 09-28),
  which predates the team-key fix (2026-10-07) and found the user's team by its old name, "Air
  Raid Gabriel". The repo's config was already right; the failure was which copy ran.
- **Causes:** process -- the installed skill's fallback was two weeks old (it is rebuilt only when
  the user runs skill/build.py); code -- the bootstrap had one fetch route, through a host that
  the 2026-09-17 plan already named as outside chat's documented allowlist.
- **The fix:** when the tarball host refuses, the bootstrap fetches every file the lock names from
  raw.githubusercontent.com (the host the lock already comes from), retries truncated reads,
  refuses any path outside the release (drive paths included), and verifies the tree against the
  lock as before; FETCH_ROUTE says so. Only both routes failing runs the bundled copy. Live-tested:
  nfl-v1.69 fetched file by file, hash matching the lock. Takes effect when the user rebuilds and
  reinstalls the skill, which also refreshes the bundled fallback to the current release.
- **The last reinstall (user: "I thought we never had to update the skill, only the repo"):** that
  is the design, and it held for everything but the loader itself, which runs before any download.
  So the loader now updates itself: nfl.lock.json pins its two files (harness, written by
  write-lock, checked by check-lock); a session whose loader differs fetches the pinned files from
  main, holds each to its digest, and runs that copy (no loop; any failure keeps the current one).
  build.py refuses to build a loader the lock does not pin. After this one reinstall, loader changes
  reach chat through the repo like everything else; only the bundled fallback still ages.

## 2026-10-10 (232) -- a parlay-leg calculator in props/calc/, a user-approved exception to "no parallel engines"

- **What (user):** a small calculator for Sleeper parlay legs. From a posted line and its two
  prices it gives the workload (carries, passes thrown to him, completions) a player needs for the
  leg to win often enough, the workload the book's no-vig price implies, and how often he has had
  that much work. It makes no forecast, gives no chance of its own and labels no bet.
- **Why an exception:** the engine's card already shows a Power Play workload (#225); the user wants
  a model small enough to read end to end (eight settings at most, in one yaml file). It lives in
  `props/calc/`, imports nothing from `props/engine/` (a test enforces it), and leaves the engine,
  its workflow and its record untouched. It is judged by its own pre-registered tests (conversion,
  spread, round trip, game-story rows), tuned on 2018-23, with 2024-25 read once at the end.
- **Matchup block (user, same day):** each card gets a display-only MATCHUP block (spread, total and
  implied points; key injuries with with/without splits; the opposing defense's rate and volume
  allowed to his position, with rank; EPA and success-rate tiers, garbage time out), computed in
  `props/calc/` from play-by-play, rosters, injuries and schedules. It changes no calculated number
  and adds no setting; a test builds every card with and without it and requires identical numbers.
- **The user's answers (same day):** all sixteen open questions settled, as recommended except: the
  "good day" row is dropped (its example had no rule) for the rate needed at his usual workload;
  every fixed constant is listed in the yaml under "fixed (not tuned)" and none may change after a
  test result is read (a test pins them); the league-average game-story rows are labelled
  league-wide on the card; the gap is needed minus trailing 4-game average, beside a separate
  "book expects" row. Data through `core.fetch`; 2016-17 play-by-play feeds the 2018 pools only.
- **Status:** design settled; code starts on the user's go.

## 2026-10-10 (233) -- props/calc tuned on 2018-23; 2024-25 read once: no bet type passes all its tests

- **Tuned (pre-registered grids, props/calc/harness.py, 2018-23 only):** carry_r 16->8, day_sd
  0.15->0.05, target_r 8->10, completion_r 10->25, k_ypc 150->200, k_catch 60->10 (grid edge),
  k_ypr 50 (flat), k_ypcomp 150->800 (grid edge).
- **Held-out read, once, 2026-10-10 20:00-20:12 UTC** (record and every case and line in
  props/calc/heldout/; re-derived by a separate agent from those files, no mismatches): spread,
  round trip and the conversion 80% range pass for every bet type except passing's spread (76.9%).
  The conversion bands fail everywhere: rushing on two bands under 200 games (the rest within
  2.3), receptions 3.2-4.9 points off in three bands, receiving yards 3.7 off in one band and one
  band under 200, passing 4.5 off and five bands under 200. Game story: carries pass, pass
  attempts fail (league-wide decline of about 2 a game).
- **Per the user's rule:** no setting, adjustment or pass mark changed after a result; the cards
  keep "Check first: workload bar untested." until the user chooses the failure wording.
  Details: docs/plans/2026-10-10-parlay-leg-calculator.md, "Tuning" and "Held-out read".

## 2026-10-10 (234) -- the calculator is the primary NFL prop tool; the engine goes dormant

- **What (user):** `props/calc/` answers prop legs and Power Play entries in rushing yards,
  receptions, receiving yards and passing yards, in chat and in Claude Code sessions. This
  replaces #232's "recorded exception to no parallel engines": the calculator is now the
  primary tool, not an exception beside the engine.
- **The engine is dormant, not retired.** `props/engine/` stays in the repo, unedited, and is not
  the default answer to any prop question. It is used only when the user asks for it by name,
  or for what the calculator does not cover: anytime touchdowns, rushing + receiving yards, and
  the fantasy teammate-out scenario (`fantasy scenario` runs the engine). Each of those routes
  labels its numbers as engine output, untested against real lines.
- **The scheduled capture keeps running, unchanged** (the user's option (iii)): `props.yml`'s
  capture step IS an engine run -- the engine writes the Sleeper quotes it priced into
  `props/record/lines` -- and that record is what the journal's late lines and the calculator's
  saved-quote lookup read. So the engine keeps running on schedule ONLY to write the record's
  lines; no workflow change, no `journal.py` change. The calculator's own capture replaces it
  at the engine's retirement, not now.
- **Chat:** CHAT.md routes those four bet types to the calculator (`python -m props.calc capture`,
  then `leg` or `entry --dry-run`); chat stays read-only and gives the user the logging command
  for a Claude Code session. The release adds `props/calc/`, `props/journal.py` and
  `props/persist.py` (nfl-v1.70); the calculator's own captures, name-miss log and held-out
  data files stay out of the release, so a chat capture never fails the next bootstrap's
  verify. The user rebuilds and re-uploads the skill: an installed harness older than #231 (the
  oldest was built at nfl-v1.0) unpacks by its own rules and would skip the new files; a harness
  from #231 on updates itself from main's pin and unpacks the lock's files, so for it the rebuild
  only refreshes the bundled fallback to nfl-v1.70.
- **Order, so the fallback window is one step and runs the new release:** (0) main was merged into
  this branch and `write-lock --tag nfl-v1.70` re-run (it pins the harness, #231); if main moves
  again before the merge, repeat (0) and rebuild. (1) Build the skill from this branch (build.py
  vendors the branch's release, since the tag does not exist yet) and upload it. Until the merge
  it still runs nfl-v1.69: the bootstrap reads main's lock, and because the branch's
  `skill/release.py` differs from main's pin, it fetches and runs main's pinned loader. (2) Merge.
  (3) At once, on main, `python skill/release.py cut-tag` and push the tag. Between (2) and (3)
  the tag does not exist, so both fetch routes fail and chat runs the bundled copy
  (RELEASE_SOURCE=VENDORED_FALLBACK), which is nfl-v1.70 itself; after (3) it fetches nfl-v1.70.
- **Evidence and limits:** the calculator's held-out read (#233) passed spread, round trip and the
  80% range for every bet type but passing's spread, and failed the conversion band test
  everywhere; each card says so in the user's words. No real-game record yet.

## 2026-10-11 (235) -- the LV@NE chat test: downloads retried, capture's counts agree, a game read is the calculator's (status --game)

The chat test of nfl-research on LV at NE (2026-10-10, session review nfl_session_2026-10-10_2308)
listed eight findings. Each was checked against main (5bc6c1d) before any change; by cause:

- **A1, installed skill out of date (process, the user's):** the installed loader (tarball only,
  no self-update) got HTTP 403 from codeload and ran the bundled nfl-v1.20; its SKILL.md and
  scripts came from different builds. The new loader (#156) worked in the same session when chat
  ran it by hand (file by file, nfl-v1.70 verified). Fix: the user rebuilds and reinstalls. No code.
- **A2, a 502 crashed the calculator (code):** core.fetch._download had no retry, and with no
  older copy a failed download surfaced as a raw traceback. Reproduced during this check (a
  truncated weekly-roster download). Now: up to two retries (1 s, 3 s) on 5xx, 429, dropped or
  refused connections, timeouts and cut-off bodies, never on a 404; the truncated-body check
  stays; a failure with no usable copy raises core.fetch.FetchError (an OSError), and the
  calculator prints one line, "Download failed: ...", and exits 1.
- **A5, two rules on a game read (code, #157):** CHAT.md required the engine's matchup guide for
  every game read while the routing table runs the engine only when named. The user's choice: a
  game read is the calculator's -- `nfl.py status --game AWAY@HOME` (new: the game's spread,
  total and both teams' injury report from nflverse's copy of the official report) then
  calculator cards; the guide only when the engine is named. Pinned by tests/test_chat_game_read.py.
- **A8, capture counts (code):** "lines" were sides / 2 while "new" and "updated" counted sides
  ("Saved 368 lines (736 new, 0 updated)"). Now "Saved 368 lines (736 sides: 736 new, 0 updated)".
- **A4, no injury line on cards:** not a defect; the frozen spec lists it as not built (later
  ideas). Left there (calculator features stay stopped). A game read now carries the injuries
  through status --game instead.
- **Engine (dormant; verified and listed, nothing changed):** A3 two-point tries counted as
  targets and carries -- score_game.py:785-786 (and model.py / build_priors.py) build passes and
  rushes with no two_point_attempt filter; only the teammate-out rule drops them. A6 the header's
  defense line (research.defense_line -> team_efficiency) averages EPA over every play while
  section 3's tiers filter to 10-90% win probability, and the header does not say so. A7 Thornton
  "Out, full practice" and Canada "Out, limited" are how nflverse's report publishes them (not a
  join error); Glaze "status unknown" is a name-only fallback ("Delmar Glaze" in the snap counts,
  "DJ Glaze" on the roster, no PFR id) -- he is active; Bowers' empty last-game cell is
  usage_change needing three games with the team (he has two): by design.
- **Left as is (user):** "Last games: 1, 2, 3, 4 (targets)" (correct data); calculator runs absent
  from the chat session log; chat runs pandas 3.0.5 / numpy 2.5.3 / polars 2.0.0 while CI pins
  pandas 1.5.3 / numpy 1.26.4 / polars 1.43.2 (requirements.txt, props/requirements.txt) -- chat
  runs majors CI never tests.

## 2026-10-11 (236) -- every chat step timed; a game is one calculator run

The PHI@JAX chat session (nfl_session_2026-10-11_0046) took 5-10 minutes for one game, and its
log could not say where: it held 2 of about 60 commands. Measured here: every `python -m
props.calc leg` process re-read three seasons of play-by-play, rosters and snaps (about 27 s
cold, of which about 17 s was parsing the CSVs), and chat ran 56 of them. The user chose all
four speed-ups and timings for every step.

- **Timings.** The bootstrap stamps when setup started and how long it took (`SETUP_SECONDS=`).
  A loader from nfl-v1.73 on that hands over to a newer pinned one passes its start along, so
  the figure covers both; the installed nfl-v1.71 loader predates this, so until the skill is
  next rebuilt the figure covers only the handed-over copy. The calculator runs inside nfl.py (`nfl.py calc <same arguments>`), so the
  session log records each run with its start (milliseconds) and length. `nfl.py log` adds a
  Timings table: setup, every step, its seconds and the wait before it (chat reading, deciding
  and writing); the reply after the last step is not timed.
- **One load per game.** `calc game AWAY@HOME` lists the game's posted lines from the saved
  Sleeper quotes before kickoff (calc's captures by id; the engine's name-only rows take an id
  from the two teams' roster when exactly one player has that name, so "C. McCaffrey" and
  "Christian McCaffrey" are one entry), builds every card from one data load, and prints a
  summary table -- each side's workload bar as its card prints it, beside the recent average
  (settings `usual_games`) -- then the cards only for `--player` names (Sleeper's short form
  matches) or `--all`, both sides unless `--side`. A card is built exactly as `leg` builds it.
  PHI@JAX live: 30 lines, the summary in 33 s cold; all 58 cards in 47 s warm. Card text is
  unchanged.
- **Parsed files kept for the session.** props/calc/data.py keeps each parsed CSV as a pickle
  beside the download, keyed on its size, modification time, the columns and the pandas
  version; a refreshed download or a new pandas is re-read, an unreadable cache is re-read, and
  a cache that cannot be written costs only the saving. Warm cards: about 1.4 s of loading.
- **Parallel runs were not needed.** With the parsed data kept, a second process loads in
  about 1.4 s, so legs from several games are one `calc game ... --player` per game, run one
  after another. `entry --dry-run` builds every leg from one load too, but it is all or nothing
  (one leg short and it prints no cards), so it is for an entry already settled on.
- **CHAT.md.** Calculator runs go through `python nfl.py calc`; a game read is one `status
  --game` (no plain `status` as well) then one `calc game`; and, from the user (2026-10-10), an
  entry needs at least one leg from a second team -- Sleeper refuses an all-one-team entry, so
  chat never suggests one.
- **Review (/code-review, high), ten findings, all fixed:** a named player whose card failed was
  called "no posted line"; an under-side failure lost the whole output; a blank roster team
  crashed the game list; Sleeper's short names did not match --player; error text broke the
  summary table; a Windows cache unlink could raise; the "Last-4" header ignored `usual_games`;
  one unreadable quote file stopped the whole game; `nfl.py calc --help` showed nfl's help; and
  duplicate except branches were merged.

## 2026-10-11 (237) -- the entry summary says when every leg is on one team

The user (2026-10-10): a Sleeper entry needs at least one leg from a second team. CHAT.md
already tells chat never to suggest an all-one-team entry (#236); at the user's OK the
calculator's entry summary (props/calc/summary.py render) now says so too, right after the
payout and before the numbers: "SECOND TEAM NEEDED: every leg is on DAL. Sleeper takes an entry
only with at least one leg from another team." A warning, not a refusal: a dry run still prints
every card, and logging an entry the user has already placed is never blocked. A change to the
frozen card spec made on the user's answer, as the spec allows.
## 2026-10-11 (238) -- the chat card, units on every rate, and entries assembled by view

The user (2026-10-11): the 40-column card made the numbers that decide a bet look as important as
the caveats; the rate lines had lost their units ("4.2" beside "catches per 10"); and a request
for a Power Play with no legs got a refusal preamble.

- **One set of numbers, two layouts.** props/calc/card.py computes a card's numbers once
  (`_parts`); the text card (`render`) and a new chat card (`render_md`) print only those, so
  they cannot disagree (a test checks every number on the chat card is on the text card). The
  chat card is the user's layout: bold player and bet, the price, "Reliability:" with the bet
  type's test wording exactly, "Average workload needed" (bold), a two-column workload table
  (needed / recent average / difference), the last games and the season count, a two-column
  rate table (needed / assumed / this season / opponent allowed), the matchup, "What needs to
  be true" and the Sleeper quote's time. Normal markdown, each line its own paragraph (no
  trailing-space breaks), one divider between cards.
- **What needs to be true** (`card.condition`) states the same asks as the text card's closing
  question, as a condition: "He needs about 1.5 more carries than his recent average, or 0.5
  more yards a carry than the assumed rate at his recent workload."
- **Units.** Every rate line names its unit on both cards ("His recent rate (5 games): 4.2 yards
  a carry", "This season: 3.9 yards a carry", "Tampa Bay allows: 4.4 yards a carry to RBs");
  catches read "catches per 10 targets" and passing "yards a completion". One unit per market.
- **`--format md`** on `leg`, `game` and `entry`. An entry in chat prints a comparison table
  first (what each leg needs, biggest ask first), then the chat cards, then the fit check, the
  price check and the cost; the same numbers as the text summary (a test compares them).
- **CHAT.md.** Chat shows the chat card as printed and adds only a two-sentence "Matchup read".
  The best-bets row no longer refuses: "build me a Power Play" assembles up to three 4-leg
  entries, one per view (from the injury report, a missing teammate, the spread), each with a
  leg from both teams, no opposing pair in its fit check, never both sides of one line; each is
  a `--dry-run --format md --stake 10` entry shown as printed, labelled by its view, never
  "best" or with a chance, and every number is checked against its card before sending.
- **Reviews (/code-review, high):** the card stage, 7 findings, all fixed (trailing-space line
  breaks, merged note bullets, the Under rate wording, the average on out-of-range cards, a dead
  branch, two identical unit columns, a duplicated grade line); the plumbing stage, 5 findings,
  all fixed (warnings, Not logged reasons and the dry-run preview kept apart in markdown, an
  exact number test, a repeated call); the CHAT.md stage, 5 findings, all fixed (the --all run is read, not pasted;
  a dry run that prints Not logged swaps the leg; names exactly as the card prints them; full cards only;
  --format md in the routing rows).
## 2026-10-11 (239) -- the card names its longer-run rate and never says a rate meets the bar that another printed rate misses

Two fixes under the frozen spec's rule (b), a card that contradicts itself (the user, 2026-10-11).
LaPorta Over 52.5 receiving yards closed "Recent workload and rate both meet the bar" with needed
7.9 beside "His recent rate (16 games): 8.4" and "This season: 7.1": the rate met the bar only at
the 16-game rate, and "recent" read as recent form.

- **Label.** The rate the bar assumes is "His longer-run rate (N games)" on both cards, with ", K
  from last season" (or "from earlier seasons" when some are older) when more than half of those
  games are from before this season. The closing's "At his recent rate" and the chat condition's
  "than the assumed rate" now name the longer-run rate.
- **Split closing** (`card.rate_split`). When the longer-run rate and this season's rate, as
  printed, fall on opposite sides of the needed rate, and the season sample is at or above the
  existing minimum, the closing names the split instead of claiming the rate is there: "Workload
  is there. Rate clears at his longer-run 8.4 yards a target, not at this season's 7.1." (Tucker:
  "About 1 more target. Rate clears at this season's 10.1 yards a target, not at his longer-run
  7.4."; mirrored for Unders, which clear at or below the needed rate.) Meeting the needed rate
  counts as clearing it. The opponent's rate stays out of the closing.
- **One source.** `card._parts` computes the label and the split once; the text card and the chat
  card print the same strings. The workload half of a split closing comes from one function
  (`_split_work`) worded per layout ("Workload is there." on the text card, "His recent workload
  is there." in chat), from the same ask.
- No change to the calculation, the bar or the settings.

## 2026-10-11 (240) -- the screen: the smallest ask at the price for a kickoff window, ranked from the card's facts

The user's most common question ("the strongest overs and unders for the 1pm PT games, factoring
in the cards, tiers and matchup") had no calculator answer. `calc screen --window "Sun 1pm PT"`
(or `--game AWAY@HOME`) builds both sides of every saved Sleeper line in the window from one data
load (one build per line: card.compute already solves both sides).

- **Listed:** only legs whose recent workload already meets the bar (the card's own test: the bar
  as shown minus the last-4 average as shown, to the nearest half). His longer-run rate against
  the needed rate is the same fact -- the bar is the workload at that rate -- so it shares the
  workload column and is not counted (the first design counted it twice).
- **Marks**, each ✓ / ✗ / – with its sample: consistency (at or past the bar in more than half his
  season games, mirrored for Unders; – under 4 games), season rate against the needed rate (– below
  the card's minimum sample), the opponent's allowed rate against it (– when the card shows none),
  grades (offense against defense; an Under wants the defense higher; equal disagrees).
- **Order:** fewest ✗, then most ✓, then cushion as a percent of the bar -- a sort, no weights, no
  new settings (the user added "most ✓" so a row with no evidence cannot tie four agreeing marks).
- **Flags:** his official injury status (Questionable, Doubtful, Out), short history, starting QB
  not confirmed, tight line (the two bars within one workload unit); one line per team listing
  players ruled Out. The official report (nflverse) is the only source; it is not live and does not
  hold inactives named 90 minutes before kickoff.
- **Output:** the caveats every run (only legs at the bar, role changes not on it, untested), the
  Overs and Unders tables (top 8), then the cards for the top 3 a side. Card spec unchanged.
- **Record, the user's question 5: is a past week reproducible?** Not exactly, but close enough
  that no recording step is needed. Every model input (his games, rates, the opponent's rate,
  grades, rosters) is cut at the priced week and checked against kickoff times. What differs from
  a live run: the quote -- the line history keeps the newest saved quote before kickoff and a
  later capture at the same line replaces the earlier one (persist's LINE_KEY has no time), so a
  replay sees the last quote before kickoff (the workflow saves one at least every 15 minutes
  inside six hours), not necessarily the one a live screen saw; display-only lines (the final
  injury report, the closing spread); nflverse revisions (stat corrections, not snapshotted); and
  the code and settings in the tree (the screen prints the release so a replay can be pinned to
  its tag). A past week's header says how it was rebuilt; `--grade` grades the listed legs with
  the journal's own grader in a throwaway journal and prints the hit rate by rank against the
  legs' average break-even. Making replays exact would mean keeping every capture (a time-stamped
  line history), a change to the line store the engine shares -- not the smallest change.
- **Live:** Sun 1pm PT (3 games, 2026-10-11) in 82 s here; week 4 Sun 10am PT (8 games) graded in
  224 s. A 4-game window from a cold chat container: about 3-5 minutes (the session log's
  Timings table will measure it).

## 2026-10-11 (241) -- the QB line and the game markers follow the current starter

The user (2026-10-11): starting QBs for CHI, SEA, BAL and ATL were flagged "not confirmed". Checked
on week 5: SEA (Lock, 3 straight starts) and ATL (Penix, 2) were flagged only because the rule
compared with the opening-day starter, which flags a team for the rest of the season after any
change (weak rule); BAL's flag hid a fact -- Lamar Jackson is Out on the official report (weak
rule); CHI was right (opener Caleb Williams Questionable, Keenum the last starter). The same anchor
marked every game of a settled new starter "another quarterback started".

- **Current starter** = whoever started his team's most recent PLAYED game (a final score; nflverse
  lists a quarterback for unplayed games, which is never read -- the user declined it as a source).
- **QB line:** "<Name> ruled Out." when the official report lists him Out; "Starting QB not
  confirmed." when it lists him Doubtful or Questionable, or he did not practise with no status,
  or an earlier starter this season is on the report and not ruled Out (he may take the job back:
  Chicago); otherwise nothing, including before the week's report is out.
- **Markers:** a game is marked when someone other than the current starter started it.
- **Screen:** the flag reads "QB not confirmed" or "<Name> (QB) ruled Out".
- **CHAT.md:** "strongest" means the screen's rank order -- #1 first, ranks kept, never regrouped or
  re-sorted (the user, 2026-10-11).
- Known gap, as before: a starter hurt during the last game and placed on IR (IR is not on the
  weekly report) is not caught until someone else has started a game.
- Week 5 after the change: CHI not confirmed; BAL "Lamar Jackson ruled Out."; SEA, ATL, DET, SF no line.
## 2026-10-11 (242) -- the matchup gets its own table in chat, and each screen card carries its checks

The user (2026-10-11, after the BAL at ATL screen in chat): "Where's the matchup information like the
spread and the offense defense tiers?" and "under each player's card it should also have the X and
check marks". Checked: the calculator printed the matchup on every card, as one run-on line
("Matchup: BAL pass offense S+ vs ATL pass defense A-. Atlanta favored by 3. Total 43.5."); the
session transcript held only a summary of the reply, so whether chat dropped it cannot be told
(process miss: CHAT.md requires the verbatim reply). Either way one line was easy to lose.

- **Chat card:** a **Matchup** table -- his team's offense grade, the opponent's defense grade, the
  spread and total, the quarterback line -- from the same facts as the text card's MATCHUP block
  (`card.spread_sentence` is the one source for the spread wording; the text card is unchanged).
- **Screen:** the header lists each game with its spread and total; each top card is followed by its
  **Screen checks** table (workload, longer-run rate, the four marks with samples, cushion, flags).
- **CHAT.md:** keep each card's Matchup table and Screen checks table exactly as printed; the Matchup
  read goes under the table and never replaces it.
- **Release unknown** (chat's screen header): the release is read from the bootstrap's stamp first,
  as nfl.py does; a release does not carry nfl.lock.json.
- Left as is, listed: the grades come from the season's games, so a team whose starting QB is out
  (Baltimore without Lamar Jackson) keeps the grade his games earned; the screen flags the QB.
## 2026-10-11 (243) -- one game header, grades with a QB out, the screen ordered by cushion

From the user's 2026-10-11 evening session (nfl_session_2026-10-12_0037):

- **One matchup header per game** ("you don't have to repeat the same match up info every card";
  "where's the BAL run offense on the matchup table?"). A screen and a game read print, once per
  game: the spread and total, all four unit pairings (both teams' run and pass offense against the
  other's defense, whatever legs are listed), each team's quarterback line, and the players Out,
  Doubtful or Questionable. Their chat cards drop the per-card Matchup table (`render_md(matchup=
  False)`, build_card's `md_game`); a single leg's card keeps it. Reverses #242's per-card table for
  screens and game reads.
- **Grades with the starter out** ("is Ravens really S+"): Lamar Jackson threw 103 of Baltimore's
  112 passes in weeks 1-4. When a team's current starter is ruled Out, its legs' Grades mark is "–
  graded with <name>, who is Out" (pass and run, a QB's runs count in the run grade), and the game
  header says the same beside those grades.
- **Order: cushion first** (the user's choice, untested): the screen lists legs at the bar, biggest
  cushion (percent of the bar) first; ✓ and ✗ are shown, not counted, and only break ties. The
  caveat that a low line gets a big percent from one extra target is printed with the order. The
  orders are to be measured on replayed weeks before this is kept (method to agree with the user).
- **Ruled Out, not ranked** (the user, 2026-10-11): a player the official report lists Out is left off
  the tables (Sleeper voids his leg) and named under "Not listed, ruled Out"; Doubtful and
  Questionable stay as flagged rows.
- **Transcript summaries flagged:** `nfl.py log` counts a reply in brackets, or one under 600
  characters after a screen, game or entry run, as not verbatim (and reads "###" entry headings).

## 2026-10-12 (244) -- pre-registered: which order should the screen use (written before anything ran)

The user approved a measurement of the screen's sort order (2026-10-11) on these terms, recorded here
before the script exists in the repo. The script is experiments/screen_order_2026.py; it is reviewed
(code-review, high) before it runs, run once, reported, and nothing changes until the user decides.

- **Legs.** Every 2026 game with a saved Sleeper quote. One fixed quote per leg: the latest saved quote
  at least 60 minutes before kickoff (both line files copied with only those rows; the calculator's
  own lookup picks the newest). Each line is built as the screen builds it (every input cut at the
  week); a side counts when the screen would list it (recent workload meets the bar, the player not
  ruled Out on the official report).
- **Coverage, checked before writing this** (player-markets with any Sleeper quote before kickoff /
  with one at least 60 minutes before): week 1 none saved (the line record starts in week 2); week 2
  449 / 240 (53%); week 3 504 / 450 (89%); week 4 529 / 302 (57%); week 5 454 / 433 (95%). The rule is
  not supported for week 1 at all and only about half of weeks 2 and 4 -- a later capture at the same
  line replaces the earlier row's time (persist's LINE_KEY has no time), and some weeks were captured
  late. Legs without a qualifying quote are left out and the coverage is reported with the result.
  Week 5's stats hold 26 of 32 teams so far (the night games are not in); ungraded legs are dropped.
- **Results.** The journal's own grader (same stats, name join, push rule) in a throwaway journal. A
  void, a push or a player not in the week's stats (did not play) is dropped, not counted.
- **Orders, top 3 per side per game:** A cushion % (live); B fewest ✗, then most ✓, then cushion (the
  order before #243); C cushion in his own game-to-game spread (workload cushion / standard deviation
  of his workload in the games the longer-run rate uses); D consistency first (share of season games
  at or past the bar), then cushion. Baseline: every leg at the bar, unordered.
- **Measure.** Edge = hit rate minus the average break-even of the same legs (1 / Sleeper multiplier).
  Ranges: 95% percentile intervals from 2000 bootstrap resamples of games (legs of one game move
  together), seed 20261011. Every order is reported against the baseline and against break-even first.
- **Decision rule.** Cushion stays unless another order's edge on the total (weeks 2-5, Overs and Unders
  pooled) beats cushion's by at least 5 percentage points AND the bootstrap range of that paired
  difference is entirely above zero; if more than one does, the largest. The margin: about 450
  graded legs per order put each order's edge within roughly 4-5 points, so a smaller gap could not be
  told from chance. The result may change the sort order only: no new setting, weight or combined
  score. If no order clears the margin, cushion stays and the test reruns only when at least three
  more weeks of legs exist.
- **Slices, and no others:** weeks 1-2 (week 2 only), weeks 3-5, total; Overs and Unders separately.
- **Headline:** one line -- did cushion's top 3 per side beat their average break-even: "yes" when the
  whole range is above zero, "no" when it is entirely below, otherwise "not shown", with the range.
- **Result (run 2026-10-12, commit 07e49a3; accepted by the user).** Did the top 3 per side (cushion
  order) beat their average break-even? **No: -8.7 points (range -15.4 to -2.2), 311 graded legs.**

  | Weeks 2-5 total | Overs edge (range) | Unders edge (range) |
  |---|---|---|
  | baseline (every leg at the bar) | -6.1 (-13.0 to +1.1); hit 50.0% vs 56.1% | -3.5 (-8.9 to +1.6); hit 52.9% vs 56.4% |
  | A cushion % | -11.4 (-21.2 to -1.7) | -6.4 (-15.3 to +2.3) |
  | B fewest ✗, most ✓, cushion | -9.5 (-19.0 to -0.2) | -9.5 (-18.4 to -1.1) |
  | C cushion in his spread | -10.6 (-20.1 to -1.4) | -4.8 (-13.3 to +3.5) |
  | D consistency first | -11.3 (-19.8 to -2.8) | -8.5 (-17.5 to +0.6) |

  Decision: no order beat cushion by 5 points with its range above zero; pooled, the best was C at
  about +1.2. **Cushion stays.** Rerun at week 8 or later, same script, same rule, no new orders.
  Caveats: no week-1 quotes (the "weeks 1-2" slice is week 2, where A and B picked the same legs --
  every mark was "–" after one game); marks were mostly blank in weeks 3-4 too (283 of 312 and 133 of
  203 sides), so B against A rests mostly on week 5; weeks 2 and 4 cover about half their lines
  (53% / 57%); week 5's stats held 26 of 32 teams; 88 of 964 sides dropped (void, push, did not play,
  ungraded). The unordered baseline was ahead of cushion on the total (+5.3 Overs, +2.9 Unders; both
  ranges cross zero). Full tables: experiments/out/screen_order_2026.md (rebuilt by the script).

## 2026-10-12 (245) -- the screen states its test result; chat calls no row strong; a three-week freeze

The user accepted #244 and set what follows from it:

- **Screen header** (props/calc/screen.py `TESTED`): "Tested on 2026 weeks 2-5: legs on this list hit about 50% on Overs and 53% on Unders (876 graded legs), against about 56% needed. The top-ranked rows (311 graded legs) did no better. This is a way to read the slate, not a list of likely winners." -- the
  user's wording with the leg counts made true: the hit rates are from the 876 graded legs at the bar,
  the 311 are cushion's top-ranked rows. The order line says cushion was kept after the test.
- **CHAT.md rule 8:** "Strongest means this order" and "the strongest by this ranking is fine" are
  gone. A request for the strongest or best overs and unders runs the screen and leads with the test
  line; rows keep their order and ranks, but no row is called strong, likely or good.
- **CHAT.md rule 7:** a leg may still be chosen because it expresses the stated view; "his recent
  workload and rate meet the bar" is not a reason on its own, and a leg used only as filler says
  legs like it hit about 50% in the test. Every assembled entry carries the test line.
- **Journal summary:** the late-line move is the median, not the mean -- the PrizePicks guaranteed pick
  (0.5 against a 226.5 line) had swung the mean.
- **Freeze, 2026-10-12 to 2026-11-02 (three weeks).** Changes to props/calc and to the calculator
  sections of CHAT.md are limited to a crash, a wrong number, or a card stating something false.
  Anything else goes to "Later ideas" in docs/plans/2026-10-10-parlay-leg-calculator.md. The screen-
  order test reruns at week 8 or later (#244) -- running the existing script is not a change. Week 8's
  stats land around 2026-10-28; the script expires 2026-11-10 (the experiments guardrail), so the
  rerun falls between those dates, or the PR that reruns it later moves the date.

## 2026-10-12 (246) -- post-game fixes inside the freeze: the grader ships, captures survive a release change, starters from the play-by-play

Four chat sessions' post-game reviews found crashes, wrong facts and false statements -- all inside
the #245 freeze. One PR, no design change.

- **The grader in chat.** `screen --grade` crashed: props/journal.py imports props/settle.py, which
  was not in the release (nor settle's own imports, props/calls.py and props/engine_version.py, nor
  props/guard.py, which the journal reads the week with). All four are in skill/release.py's
  INCLUDE_FILES and the harness rules test. tests/test_skill_release.py now checks that every local
  module a released file imports -- at any depth, function-level imports included -- is itself
  released. These files reach a harness built from #231 on (it unpacks what the lock names); an
  installed skill older than that unpacks by its own rules and still skips them until rebuilt.
- **Captures survive a release change.** calc's own line captures lived inside the release folder,
  so a capture made under nfl-v1.76 was invisible after the session moved to nfl-v1.80, and
  `screen --week N --grade` printed "no leg has his recent workload at the bar" and "nothing to
  grade". In a chat release (the bootstrap writes `<tag>.stamp.json` beside `<root>/<tag>/`), they
  now live outside it, in `<root>/calc-lines` (props/calc/lines.py `CALC_LINES`; NFL_CALC_LINES
  overrides; a checkout keeps props/calc/lines). Captures already left inside earlier release
  folders beside it are read too (never written), so a week captured under v1.80 still grades on
  v1.81. When no line is saved for the requested games,
  the screen says so and exits non-zero.
- **Grading a game whose results are not out.** The journal grader now requires the player's TEAM to
  have rows in the week's stats, not just the week: a Monday game's players are no longer "absent"
  because Sunday's games are posted. Their legs stay open, and the screen's results say "not posted
  yet". A traceback reported right after a game could not be reproduced with the week's stats
  missing (every leg prints open); the crash above (settle missing from the release) is the likely
  cause and is fixed.
- **Snaps and no stats grade as a loss.** A player missing from his posted game's stats was marked
  "check: did he play?". Now his team's snap counts decide, as the book does: offensive snaps -- graded
  at 0 (an Over loses; Hooper, 10 snaps and no target) -- no snap, a void; his team's snaps not posted,
  open. Only when the snap file cannot be read, or the row's team code is one the stats never use
  (a hand-typed LAR), does a known name still go to "check". The #244 rerun
  (week 8) grades with this rule, so such legs now count as losses where #244's week-5 run dropped
  them as "did not play"; the rerun's report states the count.
- **Who started at quarterback.** nflverse's schedule fills home_qb_* / away_qb_* before a game and
  does not always correct them: 2026 week 2 lists Tua Tagovailoa for Atlanta (Doubtful; Cooper Rush
  and Jack Strand threw every pass), and 8 more 2025 games and 5 more 2026 games disagree with the
  play-by-play. The calculator now replaces those columns when it loads (props/calc/data.py
  `starters_on_schedule`): the starter is the quarterback on each team's first dropback of the game
  (`first_passers`; not the most dropbacks, which would name a backup as the starter when the starter
  was hurt early; only passers listed at QB, so a receiver's trick-play pass is not a start), named
  from the weekly rosters; an unplayed game has none, and the current starter is the latest game
  whose plays are posted (a final score posted before its plays leaves that game without one). This also closes the
  route by which "Starting QB not confirmed" was printed for Penix: the wrong week-2 starter made Tua
  an "earlier starter", and Tua was on Atlanta's report in weeks 1-3; v1.80 code with today's files
  does not print it for Atlanta in weeks 3-6, and with the fix Tua is no longer an earlier starter.
- **Injury feed: not a join error, reported only.** `status --game` reads nflverse's official
  injury report: DJ Moore's last week-5 entry there is Questionable (limited practice), and Sleeper's
  players file also says Questionable; a game-day ruling (inactive) is not in the official report.
  Aaron Donald is on Los Angeles's 2026 weekly rosters (active) and on Sleeper's Rams roster, so the
  report row is the source's, not a mis-join. Showing game-day rulings would mean a second source
  (Sleeper's injury status), which is a design change: described, not built.
- **Later ideas:** one pre-registered question for the week-8 rerun (QB or teammate changes inside a
  leg's last 4 games), its definition fixed before the data exists.

## 2026-10-13 (247) -- the screen orders by the cushion in his swing; a lineup check on the last-4 average (the freeze lifted for these two)

The user lifted the #245 freeze for these two changes, "to avoid making dumb bets" after the week-5
Mumpfield leg; the freeze otherwise stands to 2026-11-02.

- **The cushion is the gap over his swing (A).** The percent of the bar was wrong: one target of room on a
  2.5 bar printed +40% (Mumpfield) while two targets on an 8 bar printed +28% (Shakir). The cushion is now
  #244's candidate C as tested: the workload gap (his last-4 average minus the bar, in units, as the card
  shows them) over his game-to-game swing, the standard deviation of his workload in the games his
  longer-run rate uses (up to 16). Settled by the user: the swing is floored at 1 unit; under 4 such games
  the cushion is n/a and the row sorts after every row with one. Ties as before (fewest ✗, most ✓). The
  row and the card's Screen checks print the unit gap and the swing cushion ("+1 target, 0.3 of his
  swing"); the percent is gone from the row, the Screen checks, ORDER, CHAT.md rule 8 and the screen's
  docstring (the parlay-leg design note never carried it). Nothing is retuned or re-fit: the bar, the
  rates and settings.yaml's values are unchanged. The test line still describes what was tested -- the
  percent order (#244: top 3 a side -8.7 points against break-even) -- and says so; the live order is now
  C, which #244 measured once on the same legs (top 3 a side: Overs -10.6, Unders -4.8; no better).
- **A lineup check on the last-4 average (B), the user's second version (same day, before the merge).**
  The first version marked a game by his own snap share (under half or over double his other games in
  the window) as a proxy for a missing teammate; it missed the case it was built for (Mumpfield's 69% and
  73% weeks with Puka Nacua out stayed under double his ~40%) and falsely marked Brian Robinson's growth
  into a bigger role. It is replaced by a direct check:
  (1) The low-snap star stays as it was before: under half his average in his other games THAT season;
  a footnote only -- it does not remove a game from the second average. The "over double" rule is gone.
  (2) A last-4 game is marked when a main teammate's status in it differs from today's: he took no
  offensive snap in it and is active today, or he played in it and is Out or on injured reserve today.
  Main teammates: the team's top 3 by targets this season among its WR and TE (for a WR or TE), its lead
  carrier (for a back), and the starting QB -- the QB footnote's current starter: a game another QB
  started is marked while the starter is active, and the games the starter played are marked when he is
  Out or on IR today. Active today = not Out on the priced week's official report and not RES on his
  latest roster listing; Questionable counts as active and is a flag on the screen row.
  (3) The card names the cause: "2 of his last 4 came with Puka Nacua out. Nacua is active."; the reverse
  "3 of his last 4 came with Breece Hall playing. Hall is Out."; for the QB, "... came with Lamar Jackson
  at QB. Jackson is Out." (4) Unchanged: both averages on the card (the second "without the N games with
  a lineup change"), the both-averages gate and "Not listed, lineup changed", short history under 3
  remaining games, the cushion from the second average, and the week-8 pre-registration (the design
  note's Later ideas). (5) settings.yaml's fewer_snaps_share comment now says the star is display only
  (its value, 0.5, is unchanged).

## 2026-10-13 (248) -- the screen and the cards say when the injury report is not published yet

The user, after #247: the lineup check reads "Out today" from the priced week's official report, so
before a team's report is out nobody counts as Out and a Tuesday read can look like a Sunday one. The
screen's game header now says, per team, "Injury report not yet published: nobody counts as Out today."
(it said "the week's injury report is not out yet."), and each card's lineup lines carry the same
sentence when his team has no row on the week's report yet ("Injury report not read" when the file
cannot be read). nflverse's report lists only injured players, so a team whose published report names
nobody also reads as not published. No other change.


## 2026-10-26 (249) -- the four-part leg read on the cards (the freeze lifted for it)

The user lifted the #245 freeze ("lift the freeze") for the four-part read they specified: every leg card
answers, in order, (1) where the line is and where the book puts 50/50, (2) how he has done this season in
volume and efficiency, what special circumstances touched those games, and what the games look like
without them, (3) the matchup -- implied totals, who is favored, run and pass units on both sides -- and
(4) what the line expects against his history, whether the matchup supports it, and the risks.

- **Part 1, the line.** Both sides' prices, the book's split at the posted line with the margin
  removed, where the book's 50/50 sits -- the median game at the workload the prices imply, so uneven
  prices (Pickens' catches 4.5 at -172/+104, 56/44) put it above or below the posted line -- (odds.no_vig;
  labelled as the book's numbers, not a chance of ours), the workload that split implies under the
  calculator's model (labelled our math), and both sides' bars. This reverses the 2026-10-10 rule that
  kept "Line implies (our math)" and percentages off the default card: the user now asks for the book's
  50/50 on every card.
- **Part 2, this season.** The user: "if we have more than 4 games worth of data this season, just use
  it." With more than 4 games this season (settings.yaml season_read_min_games: 5) the card prints every
  game this season -- week, opponent, workload, stat, rate, snap share, and what was special about it --
  with averages, the averages without the special games, and how often he beat the line and reached the
  bar. With 4 or fewer it prints his last 4 games (back into last season) and says so. Special games:
  left early (far fewer snaps AND listed Out, Doubtful or Questionable, or on injured reserve, for his
  team's next game -- the boards' rule; a low-snap game with no listing is a role change and stays in);
  a lineup change (the #247 check, per game with its reason; for a back's catches and receiving yards it
  also counts the team's top 3 receivers); another quarterback started.
- **Scope kept narrow, on purpose.** This is display: the bar, the pricing model's rate window, the
  last-4 average and its asks, the screen's gate, cushion and order are unchanged -- the screen-order
  rerun (#244) is pre-registered on them. Changing the model to season-only rates would need its own
  measured test.
- **Fix, a quarterback's own card:** backup_qb no longer marks the games a quarterback started himself
  (a starter returning from injury had his own starts marked because another quarterback started the most
  recent game). This one fix also reaches the screen: on such a quarterback's own passing card his own
  starts no longer count as lineup changes in the last-4 check. A wrong number, so it is fixed now; it
  touches only quarterback cards whose player did not start his team's most recent game.
- **Part 3, matchup.** The chat card's matchup table prints both run and pass units for both teams, the
  implied team totals (total and spread), and each team's points a game this season.
- **Part 4, book vs history.** Facts only: the workload at the book's split against his season and
  without-special-games averages, and his beat-the-line count; then "What needs to be true". The risks
  are written by chat from a required checklist in CHAT.md (teammate returning or out, the share going
  elsewhere, a quarterback change, game script, sample size, the market's test result).
- **Found on the first live run (DAL at PHI, 2026-10-26):** every card now opens with the player's own
  listing on the week's official report ("Check first: X is ruled Out ... (Sleeper voids an Out player's
  leg)" / "is listed Questionable"); the screen already left Out players off its lists, but a game read
  and a single leg said nothing (DeVonta Smith, Out, had cards). The game-script sentence follows its
  direction (a favorite "throws less", an underdog "runs less").
- **One card per player in a game read** (the user, 2026-10-26: "we don't need duplicate cards for
  receiving yards, receptions, overs, unders"). props/calc/player_card.py prints every line of his and
  both sides in one card: part 1 one column per line (prices, the book's split, where its 50/50 sits,
  the workload the prices imply, both needs, his workload, over/under counts, test result), part 2 one
  season table with every stat he is priced in, the rates table, part 4 with a fact every line shares
  printed once, and each line-and-side's condition. Built only from the leg card's pieces (a test
  holds every number outside the season table to his leg cards'). The leg card stays for `leg`,
  `entry` (the journal logs its numbers) and the screen's rows (pre-registered for the rerun). The game
  header gains implied points and each team's scoring. The separate catches-or-yards block is gone:
  part 1's columns are that comparison; nothing names the better leg (#245).
- **Where the book's 50/50 sits** is interpolated between half-point lines (catches and most yards are
  whole numbers, so a plain median printed "about 1 catches" for a 1.5 line priced near even).
- **"Special" means something was different in that game** (the user, 2026-10-26: "shouldn't it only be
  special if somebody was out, not if that somebody is out presently?"). The season read's special games
  are: he left early; a main teammate took no snap while on the roster (player.game_conditions); someone
  other than the team's regular starting QB -- most starts this season -- started. Who is out today is
  its own note ("Jalen Hurts (QB) is on IR; he started all 4 of these games"). The last-4 lineup check
  (#247) keeps its own rule: the screen reads it and the rerun is pre-registered on it.
- **Readability pass** (the user: "readability is the priority"): part 1 in three short tables (what
  the book says, what each side needs, his history), test results said once, the 50/50 row says "at the
  line" when the prices are even; part 2 a table per stat group with the averages as its last rows and
  the reasons listed under it; part 4 a grid, a row per factor and a column per line, each cell "▲ high",
  "▼ low" or "–" with its two numbers; "What needs to be true" a short Over/Under table.
- The freeze otherwise stands to 2026-11-02.

## 2026-10-26 (250) -- the catch rate is shown as a percent

The user, on the card preview: "doesn't this make more sense as a percentage?" Every card, the player card,
the screen's checks and the opponent figure now show the catch rate as a percent ("61.5% catch rate",
the table heading "Catch rate (%)") instead of catches per 10 targets; an ask on it is said in points
("5 more points of catch rate"). The same number times ten, shown in whole percent -- one point is
exactly the old 0.1 per 10, so every rounding, comparison and screen mark is as before (the review's
point: one-decimal percent would have changed the screen's marks the week-8 rerun is pre-registered on);
the model, the bars and every test result are unchanged (card.SHOW's factor 100, opponent.allows' value in percent, card.rate_str joins a rate to
its unit in one place).

## 2026-10-27 (251) -- the second average is the games like tonight

DAL at PHI, week 7: Makai Lemon went 7 for 67 with DeVonta Smith and Dontayvion Wicks out and Tanner
McKee starting. His card's second average left out exactly the games that looked like that night (Smith
out, McKee starting) and compared the line with the other two: 2.5 targets, 2.0 catches, 4.5 yards. The
user asked for the comparison with games like tonight instead. Replace, not add: the second average,
part 1's second count and part 4's row (renamed "Games like tonight", still the second row) now read
one set of games.
- **Games like tonight** (player.game_conditions): when an absence of tonight's -- a main teammate Out
  or on IR, or the regular QB, so a backup starts -- also happened in some of the games shown, a game is
  like tonight if each absence in it is one of tonight's. Smith out then and tonight counts; Goedert out
  then but playing tonight does not. A game he left early, played for another team or (a QB) did not
  start is never one. Lemon: weeks 5 and 6, 6.5 targets, 4.0 catches, 31 yards.
- When no game shares an absence with tonight (nobody out, or out tonight for the first time like
  Wicks), the second set is the games with nothing special, exactly as before.
- Part 2's second row reads "Like tonight, wk 5, 6 (2)"; the list under the tables is headed "What was
  different (*; the second average is the games like tonight)", since starred games are then kept.
- Display only: no bar, rate, model input or screen check reads it; the last-4 lineup check (#247) and
  the week-8 screen rerun are untouched. One game prompted it; it is a read of the relevant games, not
  a measured improvement.


## 2026-10-30 (252) -- Sleeper against the books compares the Sleeper line at the time of the snapshot

- **The defect (found grading the week-7 and week-8 cards, verified against the archive):** the
  scorecard's Sleeper-vs-DraftKings/FanDuel rule (#147, reports/sleeper_vs_books.md) joined each
  settled engine CALL to the one book snapshot per game. A call is the last decision per pricing
  model, so a model replaced mid-week left its Thursday line in play: Swift's week-5 rushing call
  was 61.5 (Thursday) against the books' 83.5 (Sunday), when Sleeper's own line was already 83.5.
  56 of the 111 graded bets compared lines 24+ hours apart, 38 of the 41 yardage bets among them.
  Root cause: code -- the rule is model-free, but it read the engine's calls for Sleeper's line.
- **The fix (the user's go, 2026-10-30):** Sleeper's line and prices come from the line archive,
  the quote nearest the book snapshot with both sides from one retrieval, within 15 minutes
  (scorecard.BOOKS_SAME_TIME_MIN; in weeks 4-8, 1,574 of 1,903 consensus keys had one within 15
  minutes and none between 15 and 60). One bet per player and market. The result is the player's
  settled stat; no settled stat, no bet (a missing stat used to grade as a loss). Thresholds, sides,
  grading and the reading rule are unchanged; the pre-registration carries a dated amendment.
- **Re-read through week 7:** 60 bets, 44 won (73.3%) against 65.2% needed, +12.1 per $100
  (pooled 95% range -1.5 to +25.6), no verdict (the rule needs 200+). 58 of the 60 are receptions lines,
  mostly where DraftKings and FanDuel disagree with each other by a catch and Sleeper prices the
  favoured side at -150 or worse; the 2 same-time yardage bets lost. The old figure (111, +5.2)
  is superseded.
- **Code review (high), 8 findings.** Fixed: a malformed archive or comparison row is skipped and
  counted, never a crash of the Tuesday scorecard; quotes and books are keyed by game (home and
  away team) and the result by Sleeper's event id, so two players sharing a name stay apart; the
  section prints its coverage (consensus, same-time quote, settled result); the documents quote
  the pooled range; tests for each. Kept, with the reason: the archive keeps only a line's latest
  retrieval (LINE_KEY has no time), so a line re-quoted unchanged after the snapshot drops out
  and one that later moved stays -- measured, 5 of the 60 bets, without them 55 bets, 40 won,
  +11.0; the exact fix (compare.py storing Sleeper's quote beside the books at capture) is a
  follow-up. Players are joined by name because neither the Odds API rows nor the archive carry
  a player ID; the game key narrows it.

## 2026-11-02 (253) -- closing captures are timed by a relay, labels are per game, weekly markers work

- **What was found (the user asked how logging and grading were going; read from the record on
  2026-11-02):** grading was on track and every run was green, but three things were wrong.
  - **Too few closing lines. Root cause: weak rule.** The record assumed the 15-minute cron. GitHub
    starts it about every four and a half hours (median gap 268 minutes across 199 ticks, longest
    582), so games with a quote inside the last hour numbered 9/15, 3/16, 14/16, 4/15, 4/14, 4/14
    for weeks 2-7 and 3 of the 13 played in week 8.
  - **`close` on rows hours from kickoff. Root cause: code.** The guard labels a run by its soonest
    kickoff and record_run copied that onto every prediction row, though #226 had already fixed it
    for quotes: CHI@SEA at 1,708 minutes in week 8, 14 games labelled against 4 true in week 7.
  - **Settle and the opening sweep ran on every tick in their span. Root cause: code.** The guard
    reads its marker before the workflow restores the cache that holds it, so it never saw one: 9
    extra settle commits 10/27-10/29 and 7 the week before.
- **The fixes (the user's go, 2026-11-02):**
  - **props/relay.py and the `close-relay` job.** After each tick that succeeded, a job sleeps until
    the next kickoff is 45 minutes away and dispatches the workflow with mode=auto, which the guard
    judges like a scheduled tick. That run relays again, so a slate carries itself. A kickoff further
    off than one sleep (340 minutes; job limit 350) gets a bridging hop, out to 16 hours, which is one
    sleep plus the longest gap. Sleeping costs nothing: the repo is public.
  - **record_run.row_snapshot_type.** A `close` run's row more than 60 minutes from its own kickoff
    is a `decision`. Without a kickoff time the run's type stands, as for quotes.
  - **Markers committed under props/record/ran, written after the work succeeds.** A failed settle
    or sweep is retried. Settle's marker waits until the latest week's games with a decision are all
    graded and none is pending, because reruns changed the graded file on 10/06 and 10/07.
- **The record is not rewritten; the scorecard's closing-line section judges the old labels when it
  reads them.** Measured through week 8 so far: 2,199 pairs on 60 games became 1,525 on 38, moved our
  way 17.8% to 16.9%, mean move +0.094 to +0.176. All closing-line figures before this entry include
  rows that were not closing lines.
- **Changes to what is graded, from week 9 on.** A row now labelled `decision` can be a game's last
  decision, so its call moves later. Applied to weeks 2-8 for measurement only, 27 of 5,397 calls
  would take a later snapshot and 204 calls that are not graded today would be (203 of them in week
  4). Weeks through 8 stay as they are, so the first label-gate review is unaffected.
- **Code review (high), 10 findings.** Fixed: only a `close` run counts as having taken a closing line
  (an opening sweep 45 minutes out did not); a game with no decision row cannot hold settle open; a
  broken relay cannot turn a run red (continue-on-error); the relay's group is per branch; a bad
  minutes value cannot crash the scorecard; the lock bump. Kept, with the reason: journal rows logged
  after the Tuesday settle now wait for the next one, or an operator dispatch of mode=settle (reruns
  through Thursday were an accident of the marker bug, and bets are normally logged before grading);
  mark reads the current season, which only matters for a forced settle of another season and is
  harmless; a replaced relay shows its run as cancelled, which notify.yml ignores; relay keeps its own
  small timestamp parser so it stays stdlib-only and off the release list.
- **Not validated yet.** Whether GitHub dispatches promptly enough is measured on week 9: the count of
  games with a quote inside the last hour should be close to all of them. If the relay falls short,
  this entry is where to start.

## 2026-11-29 (254) -- what the repo is for; the draft-kit briefs and the expired experiments go (the user's call)

- **The question.** Asked what the repo still needs, the user answered: keep props, get rid of the brief
  script and the experiments, update the context. The repo's jobs are now written at the top of CLAUDE.md
  and README.md: in-season fantasy decisions through `nfl fantasy ...`; prop legs through the calculator,
  the line capture and the journal; the draft kit parked until August.
- **Measured first.** Python by area on main: props/engine 1.1 MB, tests 0.8 MB, props/tests 0.5 MB,
  draftkit 0.5 MB, scripts 0.4 MB, props/calc 0.3 MB, fantasy 0.3 MB. The journal held 10 Power Play entries
  ($50 staked, none won; 22 of 41 graded legs hit, 54%, against about 56% needed for a 4-pick at 10x and
  55% for a 5-pick at 20x), the last logged 2026-10-27. At 54% a leg, ten losses in ten happens about half
  the time, so the record does not yet say whether the reads are good. That is why props stay and why the
  next props work is the record, not features.
- **The briefs.** `python -m draftkit waiverbrief / lineupbrief / earlycheck` and `scripts/SEASON BRIEFS.bat`
  wrote reports/waiver_brief.md, lineup_brief.md and early_check.md: a second path to what
  `nfl fantasy lineup / waiver` answer, with no schedule since #109 and no Windows task pointing at the
  .bat (checked 2026-11-29: the laptop's only task is `draftkit yahoo sync`, disabled). Deleted: the three
  commands, the .bat, the `/brief` page of the draft-day web server, `draftkit/waivers.py` and
  `draftkit/playoffs.py` (only the briefs imported them) with their tests, `render_lineup_brief` and
  `render_early_check`, the playoff-odds helpers in briefs.py, and the five `inseason:` knobs only the
  playoff-odds line read (`score_sigma`, `sims`, `regime_safe`, `regime_comfortable`, `regime_bubble`).
  The three report paths stay in .gitignore: the laptop still holds an old reports/lineup_brief.md.
- **What had to stay, found by tracing imports before cutting.** briefs.py was also the league loader:
  `build_context`, `SleeperSource`, `reserve_statuses` and `INSEASON_PLAYERS_MAX_AGE` are imported by
  `manager/context.py`, `manager/yahoo_context.py` and `draftkit/defense.py`, so every fantasy command runs
  through them. The file is renamed `draftkit/context.py` and keeps exactly that. `draftkit/lineup.py`
  (the optimizer), `weekly.py` and `seasondata.py` are shared with `fantasy/` and stay.
- **The three-lens scoreboard is not cut.** The waiver brief was its only printout. `record_actuals`
  stays, `context.scoreboard(ctx)` renders it, and `python -m draftkit seasonrefresh` now prints it after
  recording the week's points. No new command.
- **The experiments.** All seven were past their `# expires:` dates (2026-11-08 to 11-11), so
  `tests/test_core_guardrails.py::test_every_experiment_carries_an_unexpired_date` fails on any run from
  2026-11-09 (confirmed on main's tip, 2026-11-29). Deleted: `game_script_carries.py` (its finding is in reports/round44_carry_exits.md
  and reports/scoreboard.md; the engine's comment at props/engine/scripts/model.py:668 still names the
  path, and the engine is not edited), `oline_tiers_2026.py`, `receiving_back_2x2_2026.py`,
  `role_creation_2x2_2026.py`, `run_game_2x2_2026.py` and `run_game_weekly_2026.py` (the October
  running-back studies; the last commit holding them is this PR's parent). **Promoted, not deleted:**
  `screen_order_2026.py` moves to `props/tools/`, unchanged apart from its paths (repo root two levels
  up, output to reports/screen_order_2026.md). It is the pre-registered test of the calculator's screen
  against real lines, and the rerun #244 asks for (week 8 or later, same script, same rule) has not been
  run. Keeping props means keeping the one test that judges them.
- **Why nobody saw it.** The expiry test did its job, but nothing ran it: tests.yml runs on pull
  requests and on pushes to other branches, not on main, and no pull request was opened after
  2026-11-06. So the dates passed with the suite never run. Root cause: process, not code. CLAUDE.md
  now says to act on the date; a weekly run of the suite on main would have caught it and is not
  added here (not asked).
- **Not touched.** The props engine (dormant, still capturing lines; it retires when the calculator
  captures its own, #234). The draft kit's draft and validation code. The scheduled tasks on the laptop
  (the Tuesday pregame planner still runs; two disabled 2026-11-01 one-offs remain): those are the
  user's to change. The branch `experiments/script-entries` in its own worktree is separate work.
- **Code review (high), 3 findings.** Fixed: the ignore lines for the brief reports stay (an old local
  copy would have surfaced as untracked); the scoreboard prints without wrapping. Left, with the reason:
  `seasonrefresh` on a Yahoo league asks Sleeper for it and records nothing (it did before this change,
  and nothing runs it for Keefamania).
- **Release.** `draftkit/` and `config.yaml` are in the chat release, so the lock moves to nfl-v1.89.

## 2026-11-29 (255) -- a scheduled Keefamania export from the Yahoo API (the user's request)

- **The request.** A readable snapshot of Keefamania on main, refreshed on a schedule from this laptop's
  Yahoo access: my roster with slots and injury status, this week's matchup and opponent, the available
  players, and the league's week, one JSON file per item under data/yahoo/keefamania/ with a meta.json
  carrying the pull time in UTC; 7 PM and 9 PM Hong Kong time daily; commit only those files and push to
  main; never print or commit a credential; a failed pull pushes nothing and says so in meta.json.
- **What it is.** `scripts/yahoo_export.py` reads through `manager.yahoo_api` (the one Yahoo client) and
  writes `league.json`, `roster.json`, `matchup.json` (both teams' points and projections, and the
  opponent's roster; team names only, no manager nicknames, because the repo is public), `available_players.json` and `meta.json`. `scripts/YAHOO EXPORT.bat` runs it.
- **Why not `yahoo-sync`.** The sync stores Yahoo's raw payloads under state/<league>/yahoo/ for the
  fantasy commands on a host without credentials, keyed by API path, and has no free agents. The export
  is for a reader with no Yahoo access and no parser. Two jobs, two formats; the sync is unchanged.
- **Available players are the 100 most rostered of the whole pool.** Probed live first: Yahoo's players
  collection ignores a sort on percent rostered, and its `sort=AR` order is not by it either (Bryce
  Young at 69% sat beside players at 9%). So every page of `status=A` is read until an empty one (about
  45 calls of 25, about half a second each) and sorted here. Free agents and waivers are one list with an
  `availability` field and the waiver date. A guard stops at 80 pages and the file then says the list
  may be short.
- **Publishing without touching a checkout.** The commit is built on the freshly fetched origin/main
  with a private index file (`read-tree`, `update-index --cacheinfo`, `commit-tree`) and pushed without
  force; if main moved (the props capture pushes every few minutes near a game) it is rebuilt on the new
  tip, three tries. The checkout's branch, index and working tree are never read or written, so
  uncommitted work cannot ride along and a dirty tree cannot block the job; a test proves both on a
  clone with staged and unstaged work. The pre-commit hook does not run for a commit built this way, so
  its rule is kept by construction (the commit can only hold paths under data/yahoo/<league>/) and
  `data/yahoo/` joins the hygiene script's state prefixes for every ordinary commit.
- **Where it runs.** A worktree kept for the job, `Desktop\ff-yahoo-export`, because the main checkout
  is behind main by the user's choice and holds uncommitted work. The job borrows that checkout's venv
  and its credentials (`--creds-root`); a refreshed token is saved back to the same file. The Windows
  task `draftkit yahoo export` has two daily triggers written in UTC (11:00Z, 13:00Z), so Pacific
  daylight time cannot move them against Hong Kong. The laptop must be on or asleep; a missed start
  runs when it wakes.
- **Failure.** Any error in the pull writes meta.json with `ok: false`, the time and the error's kind
  and HTTP status (never Yahoo's response text, which is where a token could appear), leaves the other
  files as the last good pull wrote them, and commits and pushes nothing. With no credentials on the
  machine the export refuses rather than answer from the synced copy, as `yahoo_api.get` would.
- **Code review (high), 10 findings, all fixed before the first run.** The one that mattered most: clearing the
  private index with a plain `git rm --cached` is refused once main holds an earlier run's files, so every
  run after the first would have pulled and then failed to push; it is forced now and a test publishes
  twice from the folder inside the checkout. Also: a failed push is named by kind and git's own words are
  never logged (they can echo the remote URL); the HTTP status is read from its place in the message, not
  as the first number (the league key starts with 470); only an empty page ends the player list; manager
  nicknames are left out; a dropped connection is retried twice; the week never passes the league's last.
- **Not validated yet.** One live run by hand on 2026-11-29. Whether Task Scheduler starts it on time
  with the laptop asleep is seen on the first scheduled run; the log is data/logs/yahoo_export.log in
  the main checkout.

## 2026-11-29 (256) -- the two boards move into the repo (the user's call)

- **The request.** The WR + TE Target Board and the Backup RB Stash Board were built from a scratch folder
  in a temp directory, with their published source page as the only durable copy of the code. The user
  asked for them to live in the repo.
- **What moved.** `boards/src/` (16 files: the builders, the two page templates, the fixed 2022-25 hit
  rates, the known-answer tests) and `boards/backtest/` (10 files: the two pre-registered checks, their
  rules and their fixed results). Each file is byte for byte the one on the source page, read back from
  the page and compared with the working copy before the copy. The folder layout is the page's, so the
  backtests still find `../src`. One change followed from the review: four file opens gained
  `encoding="utf-8"` (the repo's rule), in `build_board.py`, `build_wr.py` and `backtest/gap_bt.py`; the
  three files were published back to the page, and a rebuild from the saved inputs gave the same board
  data as before. `.gitattributes` stores `boards/` with no line-ending conversion, so a Windows checkout
  stays identical to the page too; two result files were written with CRLF and are kept that way.
- **What did not.** The fetched data, the built pages and their JSON (`boards/src/data/`, `boards/src/out/`,
  `boards/backtest/data/`, all ignored): the repo is public and the route numbers come from SumerSports
  and HeatRadar under a permission for a private board, not redistributed publicly. The route cache stays
  in `~/.stash_boards`, which is also what limits the pull to once per NFL week. The scratch helpers that
  never went through the code-review skill (`shot_back.js`, `chk_tier.js`, `mk_nosched.py`) and the
  other screenshot helpers stay out.
- **A stated exception to the one data layer.** The boards read nflverse through `nflreadpy` and score
  half-PPR on their own. They are not ported to `core.fetch` and `core.scoring` because the same files
  must run from the source page in a fresh sandbox, which is how the `fantasy-stash-boards` chat skill
  refreshes them; a port would fork the two copies. `boards` is therefore left out of the guardrail
  scan, in the open (a comment at `SCANNED`), and the exception has a boundary that a test holds: nothing
  in `core/`, `fantasy/`, `props/`, `manager/`, `draftkit/`, `scripts/` or `skill/` may import from it.
  A board number wanted by a fantasy command or the calculator is rebuilt behind `core.fetch` and
  `core.scoring` and registered, not imported.
- **Guards.** `tests/test_boards_layout.py`: only the source-page files are tracked under `boards/`; the
  data and output folders are ignored; each template holds its one data placeholder and names its route
  sources (the permission's attribution condition); nothing depends on `boards/`; and the boards' own
  suites (156 tests in `src/`, 25 in `backtest/`) run from the repo's suite, so `pytest tests` covers
  them on the pinned Python 3.10 and pandas 1.5.3 as well as on the 3.12 they were written on.
- **Keeping the two copies identical.** A change is made in `boards/src/`, reviewed, then published to
  the source page under the same paths. Nothing checks this by machine: the page cannot be read from CI.
- **Not in the chat release.** `boards/` is outside `skill/release.py`'s file set, so the lock does not
  move and no tag is cut.
- **Which environment builds.** Every build ran on Python 3.12 with current pandas, pyarrow and
  nflreadpy. The repo's pinned environment (3.10, pandas 1.5.3, no pyarrow) runs the boards' tests and
  has never built a page.
- **Code review (high), 8 findings.** Seven fixed: the four opens; the README no longer implies the
  pinned environment builds; a test pins which files may hold a carriage return, since conversion is
  off; the dependency scan gained a word boundary and `experiments/`; the boards' suites run with a
  time limit; `boards/` counts as code to the commit-hygiene hook; the tracked-file list splits on
  lines. One is the owner's decision and is recorded with its answer in the pull request: the pull code
  for the two route sites, and the request header naming their permission, become public with this
  folder.
- **Seen, not changed.** `build_wr.py` writes one small field (`tprr_avg`) with its two keys in an order
  that varies from run to run. The values are the same and the page reads by key.

## 2026-12-13 (257) -- the Keefamania export carries the standings and the whole scoreboard (the user's request)

- **The request.** Two more files on every run of #255's export: `standings.json` (every team's name,
  manager, rank, W-L-T, points for, points against, streak) and `scoreboard.json` (every matchup of the
  current week, both teams' scores and projections). Still read-only, credentials where they were.
- **Managers are named now.** #255 left manager nicknames out because the repo is public. The user asked
  for the manager by name, and the same ten nicknames were already public in state/keefamania/yahoo/, so
  `standings.json` carries the nickname and nothing else of the manager record (Yahoo also sends a guid, a
  photo link and, on the caller's own team, an email). The matchup files keep team names only and
  share the `team_key`.
- **One more Yahoo call a run.** The standings are a new call; the scoreboard was already read for
  `matchup.json`, which is now taken from the same rows, so the two files cannot disagree.
- **Failure.** Standings with no teams, or a scoreboard with no matchups, fail the pull like any other bad
  answer: meta.json says so and nothing is pushed.

## 2026-12-15 (258) -- the two boards are polished, not redesigned (the user's call)

- **The call.** A cards-first redesign was mocked up and turned down: too simple, and the 2x2 charts were
  useful. The boards keep their sections; this makes them shorter and easier to filter.
- **Running backs.** One team filter and a player search in the bar drive the whole page, in place of three
  team menus. The header strip gains "Growing role": his share of the backfield in his last 3 games with the
  starter playing against his earlier ones (3+), from a 10-point rise. Not tested, and labelled so.
- **Backs the 2x2 left off.** It drew only ranked backs, so an even split with the starter (Corum, Mason,
  Marks in week 13) and a back whose starter missed the last game were missing from it. They are drawn now
  in their own colors. The ranking still leaves them out, as the 2022-25 test did.
- **A drawing fault on the live board.** Dots that overlap are nudged left, one after another, with no limit.
  Measured on the week 13 page: up to 23.5 points of share from the true value on a phone (Trevor Etienne;
  Mike Washington Jr. 22.5) and 3.1 on a wide screen. The nudge is now at most one point.
- **Rising could not see a new role.** It needs 3 full games before the last three, so Harrison Wallace III
  (out until week 9, then 7, 5 and 10 targets) had no change to rank. A player with fewer earlier games now
  counts when his last-3 WOPR is 0.40 or more (`NEW_ROLE_MIN`, a stated cutoff, not tested) and is listed
  first as new. Through week 13 he is the only one it adds.
- **Receivers and tight ends.** The 2x2 moves from the bottom to the top, carries the quick views, and can
  show the last 3 games across. The finder shows five more columns on a wide screen.
- **Length.** Long lists open on their first rows with a Show all button, and the running-back test tables
  and method are folded. Nothing was removed. Phone length, week 13: running backs 14,651 to 7,684 px,
  receivers and tight ends 10,117 to 8,512 px.

## 2026-12-19 (259) -- pre-registered: the screen-order rerun, amended (written before anything ran; the user's call)

#244 asked for a rerun at week 8 or later with "the same script, same rule, no new orders". That script cannot
run unchanged: #247 made order C the live order and changed the field the script sorted A on (the screen's
cushion is now the gap over his swing and can be empty), and its weeks are fixed at 1-5. The user chose
(2026-12-19, in the QA audit thread) to rerun under an amendment written here first. Nothing below was
looked at before this entry; the script change and its code review come after it, the run after both.

- **Legs.** 2026 weeks 2-14 (week 1 has no saved quotes; week 15 was in play when this was written).
  Same quote rule (the latest Sleeper quote saved at least 60 minutes before kickoff), same grader in a
  throwaway journal, same drops (void, push, did not play, ungraded). A side counts when today's screen
  would list it: workload meets the bar on both averages (the #247 lineup check included), not ruled Out.
  This applies to weeks 2-5 as well, so those weeks' numbers may differ from #244's.
- **Orders, top 3 per side per game, as in #244 with two definitions restated:**
  A cushion as a percent of the bar, computed in the script as the pre-#247 screen did (the full last-4
  gap over the shown bar; none sorts last); B fewest ✗, then most ✓, then A's cushion; C the live order,
  the screen's own sort (`screen.rank`: cushion in his swing with the 1-unit floor, none after every row
  with one, ties fewest ✗ then most ✓) -- #244 tested an earlier form of C without the floor; D share of
  season games at or past the bar, then A's cushion. Baseline: every leg at the bar, unordered.
- **Measure.** Unchanged: edge = hit rate minus the average break-even (1 / Sleeper multiplier) of the same
  legs; 95% ranges from 2000 bootstrap resamples of games, seed 20261011.
- **Decision rule.** The incumbent is C, the live order. C stays unless another order's edge on the total
  (weeks 2-14, Overs and Unders pooled) beats C's by at least 5 points AND the bootstrap range of that paired
  difference is entirely above zero; if more than one does, the largest. Sort order only: no new setting,
  weight or score. The screen's test line (#245) is not changed by this run; if the result calls for new
  wording, that is a separate change with the user.
- **Slices, and no others:** week 2, weeks 3-5, weeks 6-14 (the legs that did not exist at the first run:
  the out-of-sample part), total; Overs and Unders separately. The #246 "later idea" (QB or teammate changes
  inside the last 4) was never defined before the data, so it is not tested here.
- **Headline:** did the live order's (C) top 3 per side beat their average break-even on the total: "yes"
  when the whole range is above zero, "no" when it is entirely below, otherwise "not shown", with the range.
  The same line for weeks 6-14 alone is reported beside it.
- **Result (run 2026-12-19 on commit 92fa98e; numbers re-derived from the raw legs by a separate verification
  pass, no mismatches).** Did the live order's top 3 per side beat their average break-even on weeks 2-14?
  **No: -8.5 points (range -12.0 to -4.6), 1,006 graded legs.** Weeks 6-14 alone: no, -7.5 (range -12.3 to
  -3.0), 695 graded legs. Pooled total edges (points against break-even): C -8.5, A -10.3, B -8.5, D -9.2;
  every leg at the bar -8.0 (2,577 graded). Against C: A -1.8, B 0.0, D -0.8, none with its range above
  zero. **Decision: the live order stays.** Coverage: 5,668 lines; 2,624 sides at the bar; 47 dropped
  (all void). Ties at the top-3 cutoff fall to build order (13-24 games per order); breaking them the
  other way moves no pooled edge by more than 0.2 points. Full tables: reports/screen_order_2026_rerun.md.
  What it says: over thirteen weeks, legs the screen lists lose about 8 points against Sleeper's break-even
  whichever order picks them, and the top of the list does no better than the whole list. The screen's
  test line (#245) still quotes weeks 2-5; changing it is a separate step with the user.
