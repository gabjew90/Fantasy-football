# Fantasy stash boards: source

Rebuilds the Backup RB Stash Board and the WR + TE Target Board from fresh nflverse data.

    pip install nflreadpy pandas pyarrow --break-system-packages
    python fetch.py                  # -> data/*.parquet (current season + ffopportunity 2012..now)
    python -m unittest test_stash test_wr
    python build_board.py            # -> out/board.json
    python build_wr.py               # -> out/wr.json (wide receivers and tight ends)
    python render.py --preview       # -> out/stash_board.html, out/wr_board.html (+ _preview with d3 inlined)
    node shot.js out/wr_board_preview.html out/wr   # needs playwright + d3 in node_modules

The WR + TE board's Status comes from Sleeper's public player list (fetch.py saves data/sleeper_status.json; a failed pull falls back to the
labeled weekly roster). Since 2026-11-10 the Backup RB board reads the same list (wr.rb_board_status) for its injury and roster tags, with
the weekly roster and injury report only for a player Sleeper's list doesn't have, named in the page's note. Its Target finder sorts by Vs usual: points per game minus what WOPR and yards per route usually score (wr.role_usual).
That measure passed a one-time pre-registered test on 2016-2025 (see backtest/ on the source page; results fixed in wr.GAP_TEST, not rerun on a refresh).

Route % by week on the WR + TE cards comes from HeatRadar's public WR and TE routes table, with its permission (2026-11-04: personal, non-commercial,
a light weekly pull, not redistributed publicly or behind a paywall, attribution visible). wr.heatradar_pull enforces one pull per NFL week and keeps WR, TE and RB rows
(RB rows since 2026-11-25, when HeatRadar extended the permission to them).
Route % = its routes / nflverse team dropbacks. Rows that are a multi-week total split evenly (wr.heatradar_spread, mostly weeks 1-4) are left off, and it mostly doesn't list no-target games.
Its targets are checked against nflverse on every build; if they stop lining up or there is no pull, the cards fall back to one season number.
Since 2026-11-10 the cards draw route % as the solid line and snap share (dashed) only where the two differ by 10+ points on average; the page opens on
receivers and tight ends together (the chart stays one position, with its own switch), and the finder adds WOPR over the last three full games (shares(last_n=3)),
marked * when a top-three target earner was out in one of them. It is descriptive and untested, unlike Vs usual.

The RB board's Passing-game role chart (since 2026-11-25) uses the RB rows: route rate = his routes / his team's dropbacks in his games, targets per route =
his targets / his routes, both through the last week HeatRadar reaches (rb_extra.pass_role). A game HeatRadar doesn't list gets his snaps x his own routes per
snap; a split multi-week total is used as a sum when its targets add up to nflverse's (heatradar_match's split_routes). Blank under 40 routes or with more than
half filled in. Target share (targets / team targets in his games) is exact and needs no route data. Descriptive, untested.

The WR + TE board's "How much each team throws" chart (since 2026-11-25, wr.team_env) shows each team's dropbacks a game against its pass rate over
expected (the mean of nflverse's pass_oe), for the whole season and for the games its current quarterback started. A game's quarterback is the passer
with the most dropbacks; the current one is from the team's latest game. One start is marked provisional, and a quarterback Sleeper lists as out is
drawn hollow. If play-by-play lacks a column it needs, the build prints DATA MISSING and the section says so. Descriptive, untested.

The WR + TE board's "Teammate back" view (since 2026-11-25) is the other half of an absence. wr.returning finds each team's main target earners
(15%+ of targets over 3+ full games, 2+ games out or under 25% of snaps) who are due back (missed the latest game on the injury report, not listed
out or doubtful now) or whose current run of full games started within the team's last three. wr.with_without runs shares() over the weeks he
played and the weeks he missed, and wr.back_fields lists a teammate whose season or last-3 WOPR is 0.10+ above his WOPR with him (2+ full games
each way). His WOPR is measured on this team's games, so a player who changed teams is not compared across two offenses; a game the returning
player left early is on neither side. If the injury report doesn't reach the cutoff week the build prints DATA MISSING and the view says so.
The cutoffs are wr.BACK. The player panel and the team section's absence list show the same players. Descriptive, untested.

Both boards show "The schedule ahead" (since 2026-11-25): each team's opponents through the fantasy playoff weeks (wr.SCHED: weeks 15-17) and
how much each of those defenses allows to the position. wr.pos_points adds up each team's half-PPR points at WR, TE and RB in every game played
(games from the schedule, so a game with no touch at a position counts as 0; a game with no weekly stats at all is left out and printed as DATA
MISSING). wr.def_vs_pos gives each defense a number: the points the position scored against it / what the same offenses averaged at that position
in their other games, minus 1 (from 4 games). wr.sched_ahead averages the playoff-week opponents' numbers and ranks the teams, 1 = softest. The
WR + TE board has it as a finder column under More columns, in the player summary and as a list in the Teams section; the RB board as a table
column, in the hover box and as a list. It was checked once on 2016-2025 (backtest/SCHED_PREREG.md, written first; backtest/sched_bt.py); the
result is fixed in wr.SCHED_TEST and not rerun on a refresh. The number feeds no quick view, no default order and
not Vs usual; it can be sorted on like any other column. With no schedule data the build prints DATA MISSING and the section says so.

Since 2026-11-26 the pages show a tier in place of the percentage. wr.sched_ahead marks the softest quarter of the ranked teams Soft and the
hardest quarter Hard (wr.SCHED tier_share 0.25: 8 and 8 of 32, a stated cut, not tuned), the rest Neutral. The list shows those two ends and
folds the teams between them; "Show numbers" prints each opponent's number and the average, which are otherwise in the hover text. The player
summary has one line (opponents, tier, rank) and the weeks before the playoffs are under Week by week. The finder sorts the column by rank
within the position, so a position whose numbers swing more does not lead. A tag by the heading gives the check's word for the position
(wr.sched_verdict, from the fixed result's own ranges: "holds up" = the slope's range and the softest-third minus hardest-third range both lie
above 0; "small effect" = only the slope's does; "unproven" = the slope's range includes 0). A position that is not "holds up" or "small
effect" is drawn without color. The words are labels added after the run; they read the fixed numbers and are not a new test. The full
result is in each page's Method.

Since 2026-11-29, a display pass on both pages; no number changed. Color: blue and orange mean more and less than usual and nothing else (the Vs usual
bar, the whole-position chart's dot color, the schedule). The chart's dot color used to run the other way (red = above). Shares are gray; on the RB
board purple = clear #2, green = starter, gray = other backs, and a weekly bar is gray, or gold in a game the starter missed; a team whose quarterback
changed is purple; the selection is ink. Each set of colors was run through the dataviz skill's validator (color-blind and normal-vision separation,
light and dark). Weekly cards mark a week with no bar on the baseline (solid = out, dotted = bye, outlined = left early) and print the word once per
run of weeks, where it fits (gapMarks). The RB ranking's label sits to the right of its dot. The team passing chart draws one arrow at a time, for the
hovered or picked team, and a crowded team name moves out on a leader line. The RB 2x2's horizontal scale starts just under the lowest share on the
board. Both pages open with the top of their own lists (drawAns): on WR + TE three finder views in the finder's own order, on RB the backs whose
starter missed last week and the clear #2s by share. They use the same rules as the lists below and add no measure. The RB page has a section bar and
"How to read this" folds; its table groups the rows under a heading per role when sorted by role and pins the name column.

Week cutoff is automatic: the latest week whose regular-season games are all final and present in
play-by-play, snap counts and ffopportunity. Override with env CUTOFF=6 (and SEASON=2026).
Env NFL_DATA / BOARD_OUT change the data and output folders.

A game a player left early (under half his usual snap share AND listed Out, Doubtful, Questionable or
on IR for his team's next game: stash.early_exits + hurt_next) shows as "left early" on the weekly
cards and is left out of his target share, WOPR, targets per game and trends. The RB board's 2x2
axis (share of non-starter work) is unchanged: it is the tested next-man-up signal. Target counts
keep every game. The newest week's exits show only once the next game's injury report (or an IR move)
is out, usually Wednesday to Friday; a build before that leaves them as real games.

Files: stash.py (RB roles, events, snapshot), rb_extra.py + fpoe.py (RB efficiency columns),
wr.py (SumerSports routes run, one pull per NFL week under its 2026-11-04 permission for personal, non-commercial use: not redistributed publicly or behind a paywall, attribution stays visible. Tables update about Tuesday 8am ET, so pull after that. The limit is a local cache in ~/.stash_boards, so refresh from one machine; target share, air-yards share, WOPR, receiving FPOE, weekly share, estimated yards per route run and route participation, half-PPR points per game), build_*.py (JSON),
*_template.html (D3 pages, data injected at __DATA__), zone_rates.json (fixed 2022-25 hit rates
shown on the RB board), test_*.py (known-answer tests).
