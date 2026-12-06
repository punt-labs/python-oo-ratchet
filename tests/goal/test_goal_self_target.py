"""This repository's own goal target: ``make check-goal`` and its CI step."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.layers_repo import BAD_KERNEL, OK_SERVICE, PYPROJECT
from tests.programs import program

ROOT = Path(__file__).resolve().parents[2]
ENFORCED = ("layers",)
CHECKS = ("layers", "design", "design-advisory", "oo", "coupling", "suppressions")
MODES = ("advise", "enforce")


def _goal_tables() -> dict[str, dict[str, object]]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    goal: dict[str, dict[str, object]] = data["tool"]["oo-ratchet"]["goal"]
    return goal


def _enforcing(tables: dict[str, dict[str, object]]) -> set[str]:
    """Return the targets that enforce; design-advisory never does."""
    return {
        name
        for name, table in tables.items()
        if name != "design-advisory" and table.get("mode") == "enforce"
    }


def _show(cwd: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [program("uv"), "run", "oo-ratchet", "goal", "show", "src/oo_ratchet/", *extra],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def measured(private_home: Path) -> dict[str, dict[str, object]]:
    assert private_home.is_dir()
    result = _show(ROOT, "--json")
    assert result.returncode == 0, result.stderr
    return {t["check"]: t for t in json.loads(result.stdout)["targets"]}


class TestPrivateHome:
    def test_cli_launch_records_land_in_the_private_home(
        self, private_home: Path, measured: dict[str, dict[str, object]]
    ) -> None:
        assert measured
        assert (private_home / ".punt-labs" / "oo-ratchet").is_dir()


class TestMakeTarget:
    def test_make_check_goal_target_exists_and_passes(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        assert re.search(r"^check-goal:", makefile, re.MULTILINE)
        result = subprocess.run(
            [program("make"), "check-goal"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        out = result.stdout.lower()
        for name in CHECKS:
            assert f"the {name} check has" in out, name
        for name in ENFORCED:
            assert f"the {name} check has 0 " in out, name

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

    def test_every_enforced_target_is_met(
        self, measured: dict[str, dict[str, object]]
    ) -> None:
        for name in ENFORCED:
            assert measured[name]["mode"] == "enforce"
            assert measured[name]["met"] is True, name

    def test_only_layers_enforces(self) -> None:
        enforcing = _enforcing(_goal_tables())
        assert enforcing == set(ENFORCED), (
            f"enforcing targets are {sorted(enforcing)}; enforcing another check "
            "is a deliberate change made together with this test"
        )

    def test_enforcing_coupling_is_caught(self) -> None:
        tables = _goal_tables()
        tables["coupling"] = {**tables["coupling"], "mode": "enforce"}
        assert _enforcing(tables) == {"layers", "coupling"}

    def test_every_check_is_measured(
        self, measured: dict[str, dict[str, object]]
    ) -> None:
        assert set(measured) == set(CHECKS)


class TestWorkflow:
    def test_ci_runs_check_goal_on_pull_request_and_main(self) -> None:
        text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        steps = text.split("      - ")
        goal = [s for s in steps if "make check-goal" in s]
        assert len(goal) == 1
        assert "if:" not in goal[0]
        assert "pull_request:" in text
        assert "branches: [main]" in text

    def test_ci_passes_the_base_to_check_goal(self) -> None:
        text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        goal = next(s for s in text.split("      - ") if "make check-goal" in s)
        assert 'make check-goal GOAL_BASE="--base-ref ${BASE}"' in goal
        merge_base = 'BASE="$(git merge-base "origin/${BASE_REF}" HEAD)"'
        assert merge_base in goal  # pull requests: the merge base with the target
        assert 'BASE="HEAD~1"' in goal  # pushes to main: the parent commit
        assert "$(GOAL_BASE)" in (ROOT / "Makefile").read_text(encoding="utf-8")


GOAL = '\n[tool.oo-ratchet.goal.layers]\nmode = "{mode}"\nallow = 0\n'


class TestRefusal:
    @staticmethod
    def _fixture(root: Path, mode: str, kernel: str) -> Path:
        (root / "pyproject.toml").write_text(
            PYPROJECT + GOAL.format(mode=mode), encoding="utf-8"
        )
        pkg = root / "src" / "app"
        pkg.mkdir(parents=True)
        for name, body in (
            ("__init__", ""),
            ("kernel", kernel),
            ("service", OK_SERVICE),
            ("cli", ""),
        ):
            (pkg / f"{name}.py").write_text(body, encoding="utf-8")
        return pkg

    def test_unmet_enforced_target_exits_1_and_says_not_met(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pkg = self._fixture(tmp_path, "enforce", BAD_KERNEL)
        monkeypatch.chdir(tmp_path)
        assert dispatch(["goal", "show", str(pkg)]) == 1
        assert "NOT MET" in capsys.readouterr().out

    def test_the_same_gap_in_advise_mode_exits_0_and_still_says_not_met(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pkg = self._fixture(tmp_path, "advise", BAD_KERNEL)
        monkeypatch.chdir(tmp_path)
        assert dispatch(["goal", "show", str(pkg)]) == 0
        assert "NOT MET" in capsys.readouterr().out

    def test_no_gap_in_enforce_mode_exits_0(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pkg = self._fixture(tmp_path, "enforce", "")
        monkeypatch.chdir(tmp_path)
        assert dispatch(["goal", "show", str(pkg)]) == 0
        assert "The goal is met" in capsys.readouterr().out
