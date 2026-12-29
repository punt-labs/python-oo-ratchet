"""``goal summary`` reads each commit's goal tables from that commit."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.goal.test_goal_design import BAG
from tests.layers_repo import PYPROJECT

if TYPE_CHECKING:
    from pathlib import Path

    from tests.layers_repo import LayersRepo

pytestmark = pytest.mark.slow

LAYERS = "\n[tool.oo-ratchet.goal.layers]\nallow = {allow}\n"
SUPPRESSIONS = "\n[tool.oo-ratchet.goal.suppressions]\nallow = {allow}\n"
IGNORES = '\n[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101"]\n'
ACCEPT = '\n[tool.oo-ratchet.goal.suppressions.accept]\n"tests/*" = ["S101"]\n'


def summary(src: Path, since: str, *flags: str) -> int:
    """Run ``goal summary`` through the real dispatcher."""
    return dispatch(["goal", "summary", str(src), "--since", since, *flags])


def document(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str], since: str
) -> dict[str, Any]:
    """Return the ``--json`` summary of the package since ``since``."""
    capsys.readouterr()
    summary(repo.root / "src" / "app", since, "--json")
    parsed: dict[str, Any] = json.loads(capsys.readouterr().out)
    return parsed


def text(repo: LayersRepo, capsys: pytest.CaptureFixture[str], since: str) -> str:
    """Return the text summary of the package since ``since``."""
    capsys.readouterr()
    summary(repo.root / "src" / "app", since)
    return capsys.readouterr().out


def lowered(repo: LayersRepo) -> str:
    """Commit allow 15, then allow 13; return the start commit."""
    repo.write("pyproject.toml", PYPROJECT + LAYERS.format(allow=15))
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + LAYERS.format(allow=13))
    repo.commit()
    return start


def test_each_commit_block_shows_that_commits_allowance(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    start = lowered(repo)
    before, after = text(repo, capsys, start).split("\n1. ")
    assert "15 allowed" in before
    assert "13 allowed" not in before
    assert "13 allowed" in after
    assert "15 allowed" not in after


def test_each_commit_in_json_carries_its_own_allowance(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    start = lowered(repo)
    found = document(repo, capsys, start)
    assert found["start"]["allow"] == {"layers": 15}
    assert found["commits"][0]["allow"] == {"layers": 13}
    assert found["targets"] == [{"allow": 13, "check": "layers", "count": 1}]


def test_a_commit_that_declared_no_table_says_so(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", PYPROJECT)
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + LAYERS.format(allow=7))
    repo.commit()
    before, after = text(repo, capsys, start).split("\n1. ")
    assert "layers: 1 gaps" in before
    assert "no allowance declared at this commit" in before
    assert "7 allowed" not in before
    assert "7 allowed" in after
    assert document(repo, capsys, start)["start"]["allow"] == {"layers": None}


def test_a_check_declared_later_is_not_counted_twice(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    design = "\n[tool.oo-ratchet.goal.design]\nallow = 0\n"
    repo.write("pyproject.toml", PYPROJECT + design)
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + design + LAYERS.format(allow=0))
    repo.commit()
    found = document(repo, capsys, start)
    assert found["start"]["counts"] == found["commits"][0]["counts"]
    assert found["commits"][0]["added"] == {}
    assert found["commits"][0]["causes_cleared"] == []


def test_a_malformed_goal_table_at_an_earlier_commit_exits_2_naming_it(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", PYPROJECT + LAYERS.format(allow=-1))
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + LAYERS.format(allow=1))
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start)
    captured = capsys.readouterr()
    assert code == 2
    assert f"at {start}" in captured.err
    assert "allow must be an integer" in captured.err
    assert captured.out == ""


def accepted_later(repo: LayersRepo) -> str:
    """Commit a per-file ignore, then accept it; return the start commit."""
    base = PYPROJECT + IGNORES + SUPPRESSIONS.format(allow=1)
    repo.write("pyproject.toml", base)
    start = repo.commit()
    repo.write("pyproject.toml", base + ACCEPT)
    repo.commit()
    return start


def test_a_count_changed_by_the_goal_table_is_named_as_such(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    start = accepted_later(repo)
    found = document(repo, capsys, start)
    assert found["start"]["counts"]["suppressions"]["2"] == 1
    assert found["commits"][0]["counts"]["suppressions"]["2"] == 0
    assert found["commits"][0]["recounted"] == ["suppressions"]
    after = text(repo, capsys, start).split("\n1. ")[1]
    assert "goal table changed what is counted: suppressions" in after


def test_a_lowered_allowance_alone_recounts_nothing(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    start = lowered(repo)
    assert document(repo, capsys, start)["commits"][0]["recounted"] == []
    assert "goal table changed" not in text(repo, capsys, start)


@pytest.mark.parametrize(
    "broken",
    ["[tool.oo-ratchet]\ngoal = 3\n\n" + PYPROJECT, PYPROJECT + "\n[broken\n"],
    ids=["goal-not-a-table", "unparseable"],
)
def test_an_unreadable_goal_config_at_an_earlier_commit_exits_2_naming_it(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str], broken: str
) -> None:
    repo.write("pyproject.toml", broken)
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + LAYERS.format(allow=1))
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start)
    captured = capsys.readouterr()
    assert code == 2
    assert f"at {start}: " in captured.err
    assert captured.out == ""


def test_a_commits_own_advisory_table_wins_over_the_later_design_table(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    advisory = "\n[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n"
    reviewed = (
        "[[tool.oo-ratchet.goal.design-advisory.reviewed]]\n"
        'rule = "stateless-function-bag"\npath = "src/app/cli.py"\n'
        'symbol = "Bag"\nreason = "kept"\n'
    )
    design = (
        "\n[tool.oo-ratchet.goal.design]\nallow = 1\n"
        'rules = ["stateless-function-bag"]\n'
    )
    repo.edit("cli", BAG)
    repo.write("pyproject.toml", PYPROJECT + advisory + reviewed)
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + advisory + design)
    repo.commit()
    found = document(repo, capsys, start)
    assert sum(found["start"]["counts"]["design"].values()) == 0
    assert sum(found["commits"][0]["counts"]["design"].values()) == 1


OO = "\n[tool.oo-ratchet.goal.oo]\nallow = 0\n"
OTHER_IGNORE = '\n[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["E501"]\n'


@pytest.mark.parametrize(
    ("before", "ignored"),
    [("", 0), (OTHER_IGNORE, 1)],
    ids=["no-ignore-yet", "another-rule-ignored"],
)
def test_an_accept_borrowed_from_head_skips_ignores_the_commit_lacks(
    repo: LayersRepo,
    capsys: pytest.CaptureFixture[str],
    before: str,
    ignored: int,
) -> None:
    repo.write("pyproject.toml", PYPROJECT + before + OO)
    start = repo.commit()
    head = PYPROJECT + IGNORES + OO + SUPPRESSIONS.format(allow=0) + ACCEPT
    repo.write("pyproject.toml", head)
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start, "--json")
    captured = capsys.readouterr()
    assert code == 0, captured.err
    first = json.loads(captured.out)["start"]
    assert first["counts"]["suppressions"]["2"] == ignored
    assert first["allow"]["suppressions"] is None


def test_a_stale_accept_in_a_commits_own_table_exits_2_naming_it(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    stale = PYPROJECT + SUPPRESSIONS.format(allow=0) + ACCEPT
    repo.write("pyproject.toml", stale)
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + SUPPRESSIONS.format(allow=0))
    repo.commit()
    capsys.readouterr()
    code = summary(repo.root / "src" / "app", start)
    captured = capsys.readouterr()
    assert code == 2
    assert f"at {start}: " in captured.err
    assert "does not ignore S101" in captured.err
    assert captured.out == ""


def test_a_smell_record_recounts_nothing(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    advisory = "\n[tool.oo-ratchet.goal.design-advisory]\nallow = 0\n"
    smell = (
        "[[tool.oo-ratchet.goal.design-advisory.reviewed]]\n"
        'rule = "Comments"\npath = "src/app/cli.py"\n'
        'symbol = ""\nreason = "kept"\n'
    )
    repo.write("pyproject.toml", PYPROJECT + advisory)
    start = repo.commit()
    repo.write("pyproject.toml", PYPROJECT + advisory + smell)
    repo.commit()
    assert document(repo, capsys, start)["commits"][0]["recounted"] == []
    assert "goal table changed" not in text(repo, capsys, start)


NOQA_SERVICE = "import app.kernel\nVALUE = 1  # noqa: E501\n"
PLAIN_SERVICE = "import app.kernel\n"


@pytest.mark.parametrize(
    ("accept_before", "accept_after", "service_before", "service_after", "added"),
    [
        ("", ACCEPT, PLAIN_SERVICE, PLAIN_SERVICE, {}),
        (ACCEPT, "", PLAIN_SERVICE, PLAIN_SERVICE, {}),
        (ACCEPT, "", PLAIN_SERVICE, NOQA_SERVICE, {"2": 1}),
        ("", ACCEPT, NOQA_SERVICE, PLAIN_SERVICE, {}),
    ],
    ids=["adds-accept", "removes-accept", "removes-and-adds", "adds-and-clears"],
)
def test_a_commit_is_compared_under_one_set_of_counting_rules(
    repo: LayersRepo,
    capsys: pytest.CaptureFixture[str],
    accept_before: str,
    accept_after: str,
    service_before: str,
    service_after: str,
    added: dict[str, int],
) -> None:
    base = PYPROJECT + IGNORES + SUPPRESSIONS.format(allow=9)
    repo.edit("service", service_before)
    repo.write("pyproject.toml", base + accept_before)
    start = repo.commit()
    repo.edit("service", service_after)
    repo.write("pyproject.toml", base + accept_after)
    repo.commit()
    cleared = service_before == NOQA_SERVICE
    step = document(repo, capsys, start)["commits"][0]
    assert len(step["causes_cleared"]) == int(cleared), step["causes_cleared"]
    assert step["added"] == added
    assert step["traded"] is False
    assert step["recounted"] == ["suppressions"]
    after = text(repo, capsys, start).split("\n1. ")[1].split("\nNet change")[0]
    assert ("cause worked: none derivable" in after) is not cleared
    assert ("added gaps" in after) is bool(added)
    assert "TRADE" not in after


def test_layer_rules_count_under_layers_at_a_commit_that_had_only_design(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    design = "\n[tool.oo-ratchet.goal.design]\nallow = 9\n"
    repo.write("pyproject.toml", PYPROJECT + design)
    start = repo.commit()
    capsys.readouterr()
    dispatch(["goal", "show", str(repo.root / "src" / "app"), "--json"])
    shown = json.loads(capsys.readouterr().out)["targets"]
    assert [(t["check"], t["count"]) for t in shown] == [("design", 1)]
    repo.write("pyproject.toml", PYPROJECT + design + LAYERS.format(allow=1))
    repo.commit()
    counts = document(repo, capsys, start)["start"]["counts"]
    assert sum(counts["design"].values()) == 0
    assert sum(counts["layers"].values()) == 1
