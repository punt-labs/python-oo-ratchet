"""``goal show`` reports the small classes of one package as one problem."""

from __future__ import annotations

import json
import shlex
from typing import Any

import pytest

from tests.goal.test_goal_design import ADVISORY, DesignRunner, goal
from tests.layers_repo import LayersRepo

__all__ = ["goal"]

DESIGN = "[tool.oo-ratchet.goal.design]\nallow = 0\n"
TINY = "class Tiny{n}:\n    def go(self) -> int:\n        return {n}\n"
HOLLOW = (
    "class Price:\n    def __new__(cls, items):\n"
    "        self = super().__new__(cls)\n        self._items = items\n"
    "        return self\n\n    def total(self):\n        return sum(self._items)\n\n\n"
    "def bill(items):\n    return Price(items).total()\n"
)
BRANCHY = "def main(x):\n" + "".join(
    f"    if x == {n}:\n        return {n}\n" for n in range(1, 30)
)


def _next(goal: DesignRunner, *args: str) -> list[dict[str, Any]]:
    code, out, err = goal.show("--json", "--all", *args)
    assert code == 0, err
    rows: list[dict[str, Any]] = json.loads(out)["next"]
    return rows


def _spread(repo: LayersRepo, count: int) -> None:
    """Write ``count`` tiny classes, each in its own module of ``app.tiny``."""
    repo.edit("tiny/__init__", "")
    for n in range(count):
        repo.edit(f"tiny/m{n}", TINY.format(n=n))


def test_200_tiny_classes_over_200_modules_are_one_problem_and_come_first(
    goal: DesignRunner, repo: LayersRepo
) -> None:
    _spread(repo, 200)
    repo.edit("cli", BRANCHY)
    goal.target_alone(DESIGN + ADVISORY)
    first = _next(goal)[0]
    assert first["id"] == "design:small-classes:tiny"
    assert (first["clears"], first["modules"]) == (200, 200)


def test_tiny_classes_of_two_packages_are_two_problems(
    goal: DesignRunner, repo: LayersRepo
) -> None:
    _spread(repo, 2)
    goal.target_alone(DESIGN)
    found = {r["id"]: r["clears"] for r in _next(goal)}
    assert found == {
        "design:small-classes:tiny": 2,
        "design:small-classes:__init__": 1,
    }


def test_the_problem_names_its_classes_and_the_move_for_each(
    goal: DesignRunner, repo: LayersRepo
) -> None:
    repo.edit("tiny/__init__", "")
    repo.edit("tiny/a", TINY.format(n=1))
    repo.edit("tiny/b", HOLLOW)
    goal.target_alone(DESIGN)
    why = next(r["why"] for r in _next(goal) if r["id"].endswith(":tiny"))
    assert "2 classes in the package tiny" in why
    assert "`Tiny1` in tiny.a" in why
    assert "`Price` in tiny.b" in why
    assert "make it a module function" in why


def test_cause_lists_every_class_with_its_move(
    goal: DesignRunner, repo: LayersRepo
) -> None:
    _spread(repo, 7)
    goal.target_alone(DESIGN)
    code, out, _ = goal.show("--cause", "design:small-classes:tiny")
    assert code == 0
    rows = [x for x in out.splitlines() if x.startswith("  tiny.m")]
    assert len(rows) == 7
    assert all("make the copies one class or one table" in x for x in rows)


def test_the_printed_command_quotes_a_package_name_the_shell_would_run(
    goal: DesignRunner, repo: LayersRepo
) -> None:
    package = "a;id"
    repo.edit(f"{package}/__init__", "")
    for n in range(7):
        repo.edit(f"{package}/m{n}", TINY.format(n=n))
    goal.target_alone(DESIGN)
    advice = next(r["advice"] for r in _next(goal) if package in r["id"])
    cause = f"design:small-classes:{package}"
    assert f"--cause {shlex.quote(cause)} " in advice


def test_a_rule_that_is_reported_per_package_has_no_cause_of_its_own(
    goal: DesignRunner,
) -> None:
    goal.target_alone(DESIGN)
    code, _, err = goal.show("--cause", "design:hollow-class:service")
    assert code == 2
    assert "unknown cause id" in err


def test_the_working_rules_accept_fewer_classes_in_a_package(
    goal: DesignRunner, repo: LayersRepo
) -> None:
    _spread(repo, 2)
    goal.target_alone(DESIGN)
    _, out, _ = goal.show()
    text = " ".join(out.split())
    assert "it lists fewer classes than before" in text


def test_a_class_in_the_init_of_a_package_is_that_package_s_problem(
    goal: DesignRunner, repo: LayersRepo
) -> None:
    repo.edit("tiny/__init__", HOLLOW)
    goal.target_alone(DESIGN)
    assert "design:small-classes:tiny" in {r["id"] for r in _next(goal)}


@pytest.mark.parametrize("package", ["tiny", "none"], ids=["there", "cleared"])
def test_a_cause_is_answered_when_only_the_advice_is_a_target(
    goal: DesignRunner, repo: LayersRepo, package: str
) -> None:
    repo.edit("tiny/__init__", "")
    held = "class Cache:\n    def a(self): ...\n\n    def b(self): ...\n"
    repo.edit("tiny/a", held + "\n\ndef get():\n    return Cache().a()\n")
    goal.target_alone(ADVISORY)
    code, out, _ = goal.show("--cause", f"design:small-classes:{package}")
    assert code == 0
    assert package in out
