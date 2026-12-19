"""props/board/ (the visual prop board, copied from the boards' source page on 2026-12-19): its own
known-answer tests run here, the way the release directory runs them, so `pytest props/tests_ci` (pull requests only) covers it."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOARD = ROOT / "props" / "board"


def test_the_prop_boards_own_suite_passes():
    env = dict(os.environ, PYTHONUTF8="1", PYTHONWARNINGS="ignore",
               PYTHONPATH=os.pathsep.join([str(BOARD), str(ROOT)]))
    out = subprocess.run([sys.executable, "-m", "unittest", "test_jobopen"], cwd=ROOT, env=env,
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert out.returncode == 0, out.stderr[-3000:]
    assert re.search(r"Ran \d+ tests", out.stderr) and "OK" in out.stderr.splitlines()[-1], out.stderr[-500:]


def test_nothing_imports_the_prop_board():
    rx = re.compile(r"^\s*(?:from|import)\s+(?:props\.board\b|jobopen\b|export\b|matchup\b)", re.M)
    hits = [f.relative_to(ROOT).as_posix()
            for top in ("core", "fantasy", "props/calc", "props/engine", "manager", "draftkit", "skill")
            for f in (ROOT / top).rglob("*.py")
            if rx.search(f.read_text(encoding="utf-8", errors="replace"))]
    assert not hits, f"{hits} import the prop board: it is a page to read, not a library"
