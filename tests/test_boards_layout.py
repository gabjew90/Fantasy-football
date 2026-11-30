"""boards/ in a public repo (DECISIONS #256): the code is here, the data is not, and nothing depends on it.

The boards' route numbers come from SumerSports and HeatRadar under a permission for a private board (not
redistributed publicly, attribution visible), so a built page or its JSON must never be committed. The boards
also fetch and score on their own, a stated exception to the one-data-layer rule that holds only while they
stay a leaf: pages to read, imported by nothing.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BOARDS = ROOT / "boards"
SOURCE = {"README.md", "board_template.txt", "build_board.py", "build_wr.py", "config.py", "fetch.py", "fpoe.py",
          "rb_extra.py", "render.py", "shot.js", "stash.py", "test_stash.py", "test_wr.py", "wr.py",
          "wr_template.txt", "zone_rates.json"}
BACKTEST = {"PREREG.md", "SCHED_PREREG.md", "fetch_hist.py", "fetch_inj.py", "gap_bt.py", "result.json",
            "sched_bt.py", "sched_result.json", "test_gap_bt.py", "test_sched_bt.py"}
GENERATED = ("boards/src/data/pbp.parquet", "boards/src/data/sleeper_status.json", "boards/src/out/wr.json",
             "boards/src/out/board.json", "boards/src/out/wr_board.html", "boards/src/out/stash_board.html",
             "boards/backtest/data/stats.parquet", "boards/src/node_modules/d3/dist/d3.min.js")


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def tracked() -> list[str]:
    out = git("ls-files", "boards")
    if out.returncode != 0:
        pytest.skip("not a git checkout")
    return out.stdout.splitlines()


def test_only_the_source_page_files_are_tracked_under_boards():
    files = set(tracked())
    if not files:
        pytest.skip("boards/ is not committed yet")
    want = ({"boards/README.md"} | {f"boards/src/{f}" for f in SOURCE} | {f"boards/backtest/{f}" for f in BACKTEST})
    assert files == want, f"unexpected {sorted(files - want)}, missing {sorted(want - files)}"


@pytest.mark.parametrize("path", GENERATED)
def test_fetched_data_and_built_pages_are_ignored(path):
    out = git("check-ignore", "-q", path)
    if out.returncode not in (0, 1):
        pytest.skip("not a git checkout")
    assert out.returncode == 0, f"{path} is not ignored: a build would leave route data ready to commit"


def test_the_templates_are_templates_and_keep_their_attribution():
    wr = (BOARDS / "src" / "wr_template.txt").read_text(encoding="utf-8")
    rb = (BOARDS / "src" / "board_template.txt").read_text(encoding="utf-8")
    for name, text in (("wr_template.txt", wr), ("board_template.txt", rb)):
        assert text.count("__DATA__") == 1, f"{name} must hold the one data placeholder, not built data"
    assert "SumerSports" in wr and "HeatRadar" in wr, "the WR + TE page must name both route sources"
    assert "HeatRadar" in rb, "the RB page must name its route source"


def test_nothing_outside_boards_depends_on_it():
    rx = re.compile(r"^\s*(?:from|import)\s+(?:boards\b|stash\b|wr\b|rb_extra\b|fpoe\b)|\bboards[\\/](?:src|backtest)\b", re.M)
    hits = []
    for top in ("core", "fantasy", "props", "manager", "draftkit", "scripts", "skill", "experiments", "nfl.py"):
        p = ROOT / top
        for f in ([p] if p.is_file() else p.rglob("*.py")):
            if rx.search(f.read_text(encoding="utf-8", errors="replace")):
                hits.append(f.relative_to(ROOT).as_posix())
    assert not hits, f"{hits} read from boards/: rebuild the number behind core.fetch and core.scoring instead"


@pytest.mark.parametrize("folder, modules", [("src", ["test_stash", "test_wr"]), ("backtest", ["test_gap_bt", "test_sched_bt"])])
def test_the_boards_own_suites_pass(folder, modules):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONWARNINGS="ignore")
    env.pop("SRC", None)                      # the backtest tests find ../src on their own
    out = subprocess.run([sys.executable, "-m", "unittest", *modules], cwd=BOARDS / folder, env=env,
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert out.returncode == 0, out.stderr[-3000:]
    assert re.search(r"Ran \d+ tests", out.stderr) and "OK" in out.stderr.splitlines()[-1], out.stderr[-500:]


def test_boards_are_stored_without_line_ending_conversion():
    out = git("check-attr", "text", "--", "boards/src/wr.py", "boards/backtest/result.json")
    if out.returncode != 0:
        pytest.skip("not a git checkout")
    lines = out.stdout.strip().splitlines()
    assert len(lines) == 2 and all(x.endswith("text: unset") for x in lines), (
        f"{lines}: with conversion on, a Windows checkout no longer matches the source page byte for byte")


def test_only_the_two_result_files_carry_carriage_returns():
    """With conversion off, an editor that saves CRLF would commit it and the file would stop matching the
    source page. The two result files were written on Windows and are published that way."""
    files = tracked()
    if not files:
        pytest.skip("boards/ is not committed yet")
    crlf = sorted(f for f in files if b"\r" in (ROOT / f).read_bytes())
    assert crlf == ["boards/backtest/result.json", "boards/backtest/sched_result.json"]
