# props/board/

The visual prop board: prop-leg cards from the calculator drawn as one page. Until 2026-12-19 this code
lived only on the boards' source page (https://claude.ai/artifact/MKy8K1EkW1aB9DSdyKxYXv, under `props/`).
It was copied here in the QA audit of that date so it no longer depends on one page. The PR that moved it
also fixed four review findings (the catch rate on the per-game dots, the template's .txt name, one bad leg
stopping the export, the test's place off the capture path), and the page got the same files.

- `export.py` writes `legs.json`: every card number comes from the calculator (`props.calc`
  `build_card` / `card.compute`), plus the needed-rate curve from the calculator's own solve.
- `jobopen.py` adds "last time the job opened": a leg's games where a main teammate who is hurt now did
  not play or left early, beside his games with that teammate. Plain history; it feeds no card number.
- `matchup.py` adds the opponent's game-by-game allowed numbers, rank and defensive injuries from
  nflverse files already on disk (play-by-play, weekly rosters, injuries). It fetches nothing.
- `render.py` fills `prop_template.txt` with `legs.json` and writes the page.
- `test_jobopen.py` holds the known-answer tests for `jobopen.py`.

The files run from the chat release directory, where `props.calc` imports and these files sit beside it
(`sys.path.insert(0, ".")`, `import jobopen`). The two copies stay identical: change a file here, review
it, and put the same file on the source page.

Like the calculator's other readers, nothing here feeds the calculator, and nothing imports from this
folder. The built `legs.json` and page are outputs and are not committed.

Tests: `props/tests_ci/test_prop_board.py` runs `test_jobopen` from the repo root, so `pytest props/tests_ci`
covers it on pull requests (not the capture path: props.yml runs `props/tests` before every capture).
