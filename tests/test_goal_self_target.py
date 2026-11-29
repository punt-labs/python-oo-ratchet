"""This repository's own goal target: ``make check-goal`` and its CI step."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ("layers", "design", "design-advisory", "oo", "coupling", "suppressions")
MODES = ("advise", "enforce")


def _goal_tables() -> dict[str, dict[str, object]]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    goal: dict[str, dict[str, object]] = data["tool"]["oo-ratchet"]["goal"]
    return goal


def _show(cwd: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "oo-ratchet", "goal", "show", "src/oo_ratchet/", *extra],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(scope="module")
def measured() -> dict[str, dict[str, object]]:
    result = _show(ROOT, "--json")
    assert result.returncode == 0, result.stderr
    return {t["check"]: t for t in json.loads(result.stdout)["targets"]}


class TestMakeTarget:
    def test_make_check_goal_target_exists_and_passes(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        assert re.search(r"^check-goal:", makefile, re.MULTILINE)
        result = subprocess.run(
            ["make", "check-goal"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "The goal is met" in result.stdout

    def test_check_depends_on_check_goal(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        line = next(ln for ln in makefile.splitlines() if ln.startswith("check:"))
        assert "check-goal" in line.split("##")[0].split()

    def test_check_goal_is_phony_and_in_help(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        assert re.search(r"^\.PHONY:.*\bcheck-goal\b", makefile, re.MULTILINE)
        assert re.search(r"^check-goal:.*## \S", makefile, re.MULTILINE)


class TestGoalTables:
    def test_every_supported_check_has_a_table(self) -> None:
        assert set(_goal_tables()) == set(CHECKS)

    def test_modes_are_valid_and_advisory_is_never_enforced(self) -> None:
        for name, table in _goal_tables().items():
            assert table.get("mode", "advise") in MODES, name
        assert _goal_tables()["design-advisory"].get("mode", "advise") == "advise"

    def test_layers_stays_enforced_at_zero(self) -> None:
        layers = _goal_tables()["layers"]
        assert layers["mode"] == "enforce"
        assert layers["allow"] == 0

    def test_every_allowance_covers_the_measured_count(
        self, measured: dict[str, dict[str, object]]
    ) -> None:
        for name in CHECKS:
            count = measured[name]["count"]
            allow = _goal_tables()[name]["allow"]
            assert isinstance(count, int)
            assert isinstance(allow, int)
            assert allow >= count, f"{name}: allows {allow}, measured {count}"
            assert measured[name]["met"] is True


class TestWorkflow:
    def test_ci_runs_check_goal_on_pull_request_and_main(self) -> None:
        text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        steps = text.split("      - ")
        goal = [s for s in steps if "make check-goal" in s]
        assert len(goal) == 1
        assert "if:" not in goal[0]
        assert "pull_request:" in text
        assert "branches: [main]" in text


class TestRefusal:
    def test_enforced_allowance_below_measured_count_is_refused(
        self, tmp_path: Path
    ) -> None:
        shutil.copytree(ROOT / "src", tmp_path / "src")
        shutil.copy(ROOT / "README.md", tmp_path / "README.md")
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        text = text.replace(
            '[tool.oo-ratchet.goal.suppressions]\nmode = "advise"\nallow = 19',
            '[tool.oo-ratchet.goal.suppressions]\nmode = "enforce"\nallow = 1',
        )
        (tmp_path / "pyproject.toml").write_text(text, encoding="utf-8")
        result = _show(tmp_path)
        assert result.returncode == 1, result.stdout + result.stderr
        assert "suppressions" in result.stdout
