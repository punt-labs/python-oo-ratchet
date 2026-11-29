"""``goal show --base-ref REF``: warn when the goal tables loosened since the base."""

from __future__ import annotations

import json

import pytest

from tests.layers_repo import LayersRepo
from tests.test_goal_show import GoalRunner

pytestmark = pytest.mark.slow


def table(allow: int, mode: str = "advise", cap: int | None = None) -> str:
    """Return the goal tables of the sandbox repository."""
    head = "[tool.oo-ratchet.goal]\n"
    if cap is not None:
        head += f"trade-cap = {cap}\n"
    return f'{head}\n[tool.oo-ratchet.goal.layers]\nmode = "{mode}"\nallow = {allow}\n'


@pytest.fixture
def goal(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> GoalRunner:
    """Return a runner over the sandbox repo."""
    return GoalRunner(repo, capsys)


def test_goalpost_guard_warns_when_allow_rises(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    goal.target(table(0))
    base = repo.commit()
    goal.target(table(1))
    repo.commit()
    plain, _, _ = goal.show()
    code, out, err = goal.show("--base-ref", base)
    assert (plain, err) == (code, "")
    assert f"WARNING: target changed since {base[:10]}: allow rose" in out
    assert "layers 0 -> 1" in out
    _, js, _ = goal.show("--base-ref", base, "--json")
    assert json.loads(js)["target_changed"] is True
