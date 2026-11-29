"""Three-lens scoreboard (season spec Task 7; league-scoped since 2026-08-31)."""

from draftkit.config import Config
from draftkit.lenses import load_lenses, scoreboard_md, spearman


def test_spearman_identity_and_reversal():
    assert spearman([1, 2, 3, 4], [1, 2, 3, 4]) == 1.0
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0


def test_scoreboard_renders_all_teams():
    cfg = Config.load()                       # omnibeta carries the lenses block
    lenses = load_lenses(cfg)
    assert len(lenses) == 12
    actual = {t: 100.0 - i for i, t in enumerate(lenses)}  # our-board order = reality
    md = scoreboard_md(actual, cfg)
    assert md.count("|") > 12 * 5
    assert "our board: **+1.00**" in md


def test_scoreboard_needs_data():
    cfg = Config.load()
    assert "not enough" in scoreboard_md({"farmerjamal": 100.0}, cfg)


def test_scoreboard_without_a_league_block_is_off_not_borrowed():
    md = scoreboard_md({"a": 1.0, "b": 2.0, "c": 3.0}, cfg=None)
    assert "off for this league" in md


def test_the_context_scoreboard_reads_the_recorded_points(tmp_path):
    """`python -m draftkit seasonrefresh` is the scoreboard's only printout since the waiver brief went
    (DECISIONS #254): context.scoreboard sums actuals.jsonl by roster, names each team through the
    league's users and skips a line that is not JSON."""
    import json

    from draftkit import context

    cfg = Config.load()                       # omnibeta carries the lenses block
    teams = list(load_lenses(cfg))

    class Cfg:                                # the league's lenses, the processed folder pointed at tmp
        def get(self, k, d=None):
            return cfg.get(k, d)

        def path(self, k):
            return tmp_path

    (tmp_path / "season").mkdir()
    rows = [{"week": w, "roster_id": i + 1, "points": 100.0 - i} for w in (1, 2) for i in range(len(teams))]
    (tmp_path / "season" / "actuals.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
    ctx = {"cfg": Cfg(), "users": {f"u{i}": t for i, t in enumerate(teams)},
           "rosters": [{"roster_id": i + 1, "owner_id": f"u{i}"} for i in range(len(teams))]}
    md = context.scoreboard(ctx)
    assert f"| {teams[0]} | 200 |" in md       # two weeks summed
    assert "our board: **+1.00**" in md        # the board's order was made the real one

