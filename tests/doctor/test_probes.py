"""The checks `oo-ratchet doctor` makes of the machine and the repository."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest

from oo_ratchet.doctor.probes import Probes
from oo_ratchet.doctor.results import CheckResult, Status

GOAL = """\
[tool.oo-ratchet.goal.oo]
mode = "advise"
allow = 3

[tool.oo-ratchet.goal.coupling]
mode = "advise"
allow = 2

[tool.oo-ratchet.goal.llm]
enabled = true
"""


def _by_name(results: list[CheckResult]) -> dict[str, CheckResult]:
    return {r.name: r for r in results}


def _probe(root: Path) -> dict[str, CheckResult]:
    return _by_name(Probes(root).results())


def test_the_running_python_and_the_package_version_pass(tmp_path: Path) -> None:
    found = _probe(tmp_path)
    assert found["python"].status is Status.OK
    assert found["oo-ratchet"].status is Status.OK
    assert found["oo-ratchet"].detail == version("punt-oo-ratchet")


def test_a_missing_package_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr("oo_ratchet.doctor.probes.version", missing)
    result = _probe(tmp_path)["oo-ratchet"]
    assert result.status is Status.WARN
    assert "punt-oo-ratchet" in result.detail


def test_git_missing_from_the_path_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    result = _probe(tmp_path)["git"]
    assert result.status is Status.FAIL
    assert "base commit" in result.detail


def test_git_on_the_path_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "bin" / "git"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake.parent))
    assert _probe(tmp_path)["git"].status is Status.OK


@pytest.mark.parametrize("tool", ["uv", "claude"])
def test_a_missing_optional_tool_only_warns(
    tool: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert _probe(tmp_path)[tool].status is Status.WARN


def test_outside_a_project_no_project_check_runs(tmp_path: Path) -> None:
    found = _probe(tmp_path)
    for name in ("pyproject", "goal", "state files"):
        assert name not in found


def test_a_project_with_goal_tables_passes_and_counts_them(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(GOAL)
    found = _probe(tmp_path)
    assert found["pyproject"].status is Status.OK
    assert found["goal"].status is Status.OK
    assert found["goal"].detail == "2 checks: coupling, oo"


def test_a_project_with_no_goal_tables_warns_and_names_the_fix(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    result = _probe(tmp_path)["goal"]
    assert result.status is Status.WARN
    assert "/oo-ratchet:setup" in result.detail


def test_an_unparseable_pyproject_fails(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.oo-ratchet\n")
    assert _probe(tmp_path)["pyproject"].status is Status.FAIL


def test_a_legacy_state_file_in_the_root_warns_and_names_it(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(GOAL)
    (tmp_path / ".oo-baseline.json").write_text("{}")
    result = _probe(tmp_path)["state files"]
    assert result.status is Status.WARN
    assert ".oo-baseline.json" in result.detail
    assert (tmp_path / ".oo-baseline.json").exists(), "doctor moves nothing"


def test_a_project_with_no_legacy_state_file_passes(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(GOAL)
    assert _probe(tmp_path)["state files"].status is Status.OK


def test_the_advisor_key_variable_decides_the_advisor_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    missing = _probe(tmp_path)["advisor"]
    assert missing.status is Status.WARN
    assert "OPENAI_API_KEY" in missing.detail
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert _probe(tmp_path)["advisor"].status is Status.OK


def test_the_advisor_check_never_prints_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value")
    assert "sk-secret-value" not in _probe(tmp_path)["advisor"].detail
