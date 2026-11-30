# Playoff-week schedule number: the check, written before it was run

Written 2026-11-25, before `sched_bt.py` read any past season.

## Question

The boards show, for each team and position, the average of its weeks 15-17 opponents' defense numbers
(`wr.def_vs_pos`, `wr.sched_ahead`). Does that number, built from games through week 11, say anything about
how the team's players at that position score in weeks 15-17?

## Data

nflverse weekly player stats and schedules, regular seasons 2016-2025. Positions WR, TE, RB, each on its own.
Half-PPR points as nflverse gives them (the boards' definition). No route data is used.

## What is compared

For each season, team and position:

- **Schedule number** (what the page shows): the mean of the three weeks 15-17 opponents' numbers. An
  opponent's number uses only games through week 11, computed by the same `wr.py` functions the boards use.
- **Outcome**: the team's half-PPR points at the position in its weeks 15-17 games, divided by what it scored
  per game in weeks 1-11 times the number of those games, minus 1. +0.10 = it scored 10% more than its own
  weeks 1-11 usual.

A team-season is left out when a weeks 15-17 opponent has no number or the team has no weeks 15-17 game on file.

## Measures (per position, seasons pooled)

1. **Slope** of outcome on schedule number (least squares). 1.0 would mean the number shows up in full.
2. **Softest third minus hardest third**: within each season, the mean outcome of the third of teams with the
   highest schedule number minus the third with the lowest, averaged over seasons.
3. Rank correlation (Spearman) between the two, for reference.

Intervals: 95%, from resampling whole seasons with replacement, 2,000 draws, seed 1. Ten seasons is few, so
the intervals are coarse.

Secondary, for reference only: the slope of a defense's own weeks 15-17 number on its number through week 11.

## How the result is read (set now)

- **Holds** for a position when the slope's interval lies above 0.
- **No evidence** otherwise.

Either way the number is shown with the result stated beside it. It feeds no quick view, no default order and not
Vs usual; it can be sorted on like any other column, and its own list is ordered by it. No cutoff, weight or floor
in `wr.SCHED` is changed after seeing the result. One run; a rerun happens only to fix a defect in the script, and
is said so.

## Amended 2026-11-25, before the run (from the code review of the script)

No outcome had been computed when these were made; the fetch step prints coverage only.

1. **The outcome's usual leaves out rematches.** A team's usual is its points per game in weeks 1-11 in the games
   that were not against one of its weeks 15-17 opponents. A game against such an opponent is inside that
   defense's number, so one early game would move the schedule number and the yardstick together and pull the
   slope down. The defense-level slope uses the same usual, so an offense's usual never includes a game against
   that defense.
2. **A team whose scheduled weeks 15-17 game was not played is left out** for that season (2022 Buffalo and
   Cincinnati), because its schedule number counts an opponent it never met.
3. **Team codes.** The schedule keeps a moved team's old code (OAK, SD, STL) and the weekly stats use today's; the
   script maps the schedule's to the stats'. The run stops if any played game has no weekly stats.
4. The sentence about views and rankings above was reworded to match the page: the list is ordered by the number.

## Known limits, accepted before running

- Weeks 15-17 are three games per team, so the outcome is noisy.
- In 2016-2020 week 17 was the last week of the season and some teams rested starters.
- The outcome is a team's whole position group, not one player.
- The usual in the outcome comes from weeks 1-11, so a team that changed quarterbacks after week 11 moves the
  outcome for reasons the schedule number can't know.
