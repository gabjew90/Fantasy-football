# boards/

The two fantasy boards and the code that builds them: the Backup RB Stash Board and the WR + TE Target
Board. They moved here on 2026-11-29 (DECISIONS #256) from a scratch folder and their published source page.

- `src/` is the code, byte for byte the files on the boards' source page. The `fantasy-stash-boards` chat
  skill rebuilds the boards from that page, so the two copies must stay identical. `src/README.md` is the
  method note: what each number is, where it comes from and which parts were tested.
- `backtest/` holds the two one-time checks, each with its rules written first: `PREREG.md` -> `gap_bt.py`
  -> `result.json` (the WR + TE board's Vs usual) and `SCHED_PREREG.md` -> `sched_bt.py` ->
  `sched_result.json` (the schedule ahead). Their results are fixed in `wr.GAP_TEST` and `wr.SCHED_TEST`
  and are not rerun on a refresh.

## Run it

From `boards/src`. Every build so far ran on Python 3.12 with current `pandas`, `pyarrow` and `nflreadpy`.
The repo's pinned environment (Python 3.10, pandas 1.5.3) runs the boards' tests but has never built a page,
and it has no `pyarrow`.

    python fetch.py                  # nflverse, Sleeper status and the two route tables -> data/
    python build_board.py            # -> out/board.json
    python build_wr.py               # -> out/wr.json
    python render.py --preview       # -> out/stash_board.html, out/wr_board.html
    node shot.js out/wr_board_preview.html out/wr    # needs d3 7.9.0 and playwright in node_modules

Tests: `python -m unittest test_stash test_wr` in `src/` (156) and `python -m unittest test_gap_bt
test_sched_bt` in `backtest/` (25). The repo's own suite runs both (`tests/test_boards_layout.py`), so
`pytest tests` covers them.

## What stays out of the repo

This repository is public. The route numbers on the boards come from SumerSports and HeatRadar under a
permission for a private board: not redistributed publicly, attribution visible on the page.

- `src/data/`, `src/out/` and `backtest/data/` are ignored. The built pages and their JSON carry the route
  numbers, so they are never committed.
- The route tables are cached outside the repo, in `~/.stash_boards`, which is also what limits the pull to
  once per NFL week. Refresh from one machine.
- `tests/test_boards_layout.py` fails if a data or output file under `boards/` is tracked, if those folders
  stop being ignored, or if a template loses its SumerSports or HeatRadar attribution.

## Why it stands alone

The rest of the repo reads football data through `core.fetch` and scores through `core.scoring`. The boards
do not: they fetch with `nflreadpy` and score half-PPR on their own. That is a stated exception, for one
reason: the same files must run from the source page in a fresh sandbox that has nothing but `nflreadpy`
and `pandas`.

The exception has a boundary. The boards are pages to read. Nothing in `fantasy/`, `props/`, `manager/`,
`draftkit/` or `core/` may import from `boards/`, and a test enforces it. If a board's number is ever wanted
by a fantasy command or the calculator, it is rebuilt behind `core.fetch` and `core.scoring` and registered
in `core/registry.py`, not imported from here.

## Changing a board

1. Edit in `src/`, run both test suites, and put the change through the code-review skill.
2. Publish the changed files to the source page under the same `src/` and `backtest/` paths, so the page and
   this folder stay identical.
3. Rebuild and publish the two boards to their existing links. They are private pages; never a public link.
