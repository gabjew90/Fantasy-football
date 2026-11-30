"""Phase 1 item 4 — state/ must not ride along with code changes.

Six commits in this repo's history swept state/*.json into a feature commit,
which `git add -A` does silently.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_commit_hygiene import offending  # noqa: E402


def test_state_alone_is_fine():
    assert offending(["state/kv.json", "state/week_plan.json"]) == ([], [])


def test_code_alone_is_fine():
    assert offending(["draftkit/tracker.py", "tests/test_x.py"]) == ([], [])


def test_the_mix_is_refused():
    state, code = offending(["state/kv.json", "draftkit/tracker.py"])
    assert state == ["state/kv.json"]
    assert code == ["draftkit/tracker.py"]


def test_manager_code_counts_too():
    state, code = offending(["state/seen.json", "manager/age_decay.py"])
    assert state and code


def test_docs_and_reports_do_not_trip_it():
    """A state commit that also updates a generated report is not the failure
    mode; mixing state with CODE is."""
    assert offending(["state/kv.json", "reports/adp_movers.md",
                      "DECISIONS.md"]) == ([], [])


def test_windows_paths_are_normalised():
    """This runs on a Windows host; a check that passes because it was handed
    backslashes is worse than no check."""
    state, code = offending([r"state\kv.json", r"draftkit\vorp.py"])
    assert state == ["state/kv.json"]
    assert code == ["draftkit/vorp.py"]


# ------------------------------------------------- props/record is state too

def test_the_betting_record_counts_as_state():
    """props/record/ is machine-written, committed by the props workflow every
    fifteen minutes a game is near. The concrete hazard: record_run.py in
    `local` mode writes into the checkout, so a hand-run while editing code
    sweeps rows into a code commit."""
    state, code = offending(["props/record/predictions/2026/wk02.jsonl",
                                     "props/calls.py"])
    assert state == ["props/record/predictions/2026/wk02.jsonl"]
    assert code == ["props/calls.py"]


def test_the_workflows_own_record_commit_still_passes():
    """props.yml does `git add props/record` and nothing else; that must not
    trip the check it shares with every other commit."""
    assert offending(["props/record/predictions/2026/wk02.jsonl",
                              "props/record/lines/2026/line_archive_2026.jsonl"]) == ([], [])


def test_props_code_alone_is_fine():
    assert offending(["props/calls.py", "props/tests/test_calls.py"]) == ([], [])


def test_fantasy_state_and_the_betting_record_together_are_both_state():
    assert offending(["state/kv.json",
                              "props/record/predictions/2026/wk02.jsonl"]) == ([], [])


def test_the_bet_journal_is_state_like_the_record():
    """props/journal/ is graded and committed by the props workflow beside the
    record (DECISIONS #142): a journal entry alone commits cleanly, and a code
    change swept in with it is refused."""
    assert offending(["props/journal/2026.jsonl"]) == ([], [])
    assert offending(["props/journal/2026.jsonl", "props/record/scorecard.md"]) == ([], [])
    state, code = offending(["props/journal/2026.jsonl", "props/journal.py"])
    assert state == ["props/journal/2026.jsonl"] and code == ["props/journal.py"]


def test_the_yahoo_export_is_state_too():
    """data/yahoo/ is written and pushed by scripts/yahoo_export.py (DECISIONS #255): alone it passes, with code it does not."""
    assert offending(["data/yahoo/keefamania/meta.json", "data/yahoo/keefamania/roster.json"]) == ([], [])
    state, code = offending(["data/yahoo/keefamania/meta.json", "scripts/yahoo_export.py"])
    assert state == ["data/yahoo/keefamania/meta.json"] and code == ["scripts/yahoo_export.py"]


def test_boards_code_counts_too():
    state, code = offending(["data/yahoo/keefamania/roster.json", "boards/src/wr.py"])
    assert state == ["data/yahoo/keefamania/roster.json"]
    assert code == ["boards/src/wr.py"]
