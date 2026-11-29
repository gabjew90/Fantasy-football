# Does scoring below a role's usual predict more points later?

Written 2026-11-04, before any historical data was downloaded. A one-time check, not part of the routine board refresh.

## Hypothesis
Among WRs and TEs with the same points per game through week 8, those scoring furthest below what their
WOPR and yards per route usually score go on to score more over the rest of the season.

## Data
- Seasons 2016-2025 (the ten most recent finished seasons), nflverse.
- Yards per route uses the labeled estimate (`wr.route_yards`), because real route counts exist only for 2026.
  SumerSports is not pulled for past seasons: its permission covers one weekly pull of the current tables.

## Population
The board's chart rule at the snapshot: WR or TE, 10+ targets, 50+ estimated routes, 25%+ of team dropbacks,
through week 8. The primary test also needs 3+ games in the outcome window.

## Measures, each using only weeks up to the snapshot
- `ppg`: half-PPR points per game (`wr.half_ppr_ppg`), early-exit games out.
- `usual`: fitted value of `ppg ~ wopr + yprr`, one fit per season and position, on that population.
- `gap = ppg - usual`.

## Outcome
Half-PPR points per game from week 9 through the second-last regular-season week (the last week has rested
starters), in games played, early exits out.

## Decision, separately for WR and TE. All four must hold.
Model A: `rest ~ ppg`. Model B: `rest ~ ppg + gap`. Each predicts a season from a fit on the other nine.
1. Model B's pooled mean absolute error is at least 1% lower than Model A's.
2. Model B's error is lower in at least 7 of the 10 seasons.
3. The lowest-gap quarter (per season and position) beats everyone else by at least 0.5 points per game on
   `rest - Model A's prediction`, with the 95% bootstrap interval (resampling whole players) above 0.
4. That edge is above 0 in both 2016-2020 and 2021-2025.

If a position passes: the finder shows "usual for that role" for it and sorts by gap.
If it fails: no such column for it, and the finder sorts it by WOPR.

## Reported, not deciding
- Snapshots at weeks 6 and 10.
- The share who score more later than they had so far, lowest-gap quarter vs same-position peers within 1 point per game.
- The same edge among players with `usual` of 10+, the range a fantasy starter comes from.
- Rest-of-season points per team game with missed games counted as 0, and how many drop out for under 3 games.
- The board's current views (Buy-lows, Stashes, Big role low production) and a points-over-expected band of -0.25 or lower.
- A shuffled-gap run, which should fail.
- 2026 through week 8: real vs estimated yards per route, to size the cost of testing on the estimate.

## Harness checks before the result is read
- Known answer: the snapshot code rebuilt on 2026 through week 8 reproduces the published board's WOPR and points per game.
- Synthetic: a planted effect passes; a panel with no effect fails.
