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


class _Installed:
    """A stand-in for an installed distribution that holds one metadata file."""

    def __init__(self, text: str | None) -> None:
        self._text = text

    def read_text(self, filename: str) -> str | None:
        assert filename == "direct_url.json"
        return self._text


def _install(monkeypatch: pytest.MonkeyPatch, text: str | None) -> None:
    """Make the package look installed with `text` as its direct_url.json."""

    def installed(name: str) -> _Installed:
        return _Installed(text)

    monkeypatch.setattr("oo_ratchet.doctor.probes.distribution", installed)


def test_the_install_check_reads_the_direct_url_of_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = '{"url": "file:///work/oo-ratchet", "dir_info": {"editable": true}}'
    _install(monkeypatch, text)
    result = _probe(tmp_path)["install"]
    assert result.status is Status.OK
    assert result.detail == "editable install of /work/oo-ratchet"


def test_a_package_with_no_direct_url_is_a_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(monkeypatch, None)
    result = _probe(tmp_path)["install"]
    assert result.detail == "not editable: a release from a package index"


@pytest.mark.parametrize(
    ("text", "detail"),
    [
        (
            '{"url": "file:///work/my%20checkout", "dir_info": {"editable": true}}',
            "editable install of /work/my checkout",
        ),
        (
            '{"url": "file:///work/oo-ratchet", "dir_info": {}}',
            "not editable: installed from file:///work/oo-ratchet",
        ),
        (
            '{"url": "https://example.com/x.whl", "archive_info": {"hashes": {}}}',
            "not editable: installed from https://example.com/x.whl",
        ),
    ],
)
def test_the_install_check_tells_an_editable_install_from_any_other(
    text: str, detail: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(monkeypatch, text)
    result = _probe(tmp_path)["install"]
    assert result.status is Status.OK
    assert result.detail == detail


@pytest.mark.parametrize("text", ['["file:///work/oo-ratchet"]', '{"dir_info": {}}'])
def test_a_direct_url_that_is_not_an_object_with_a_url_warns(
    text: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(monkeypatch, text)
    result = _probe(tmp_path)["install"]
    assert result.status is Status.WARN
    assert "direct_url.json" in result.detail


def test_a_windows_checkout_url_is_shown_as_a_windows_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def windows(path: str) -> str:
        """What url2pathname does on Windows: drop the slash before the drive."""
        return path.removeprefix("/").replace("/", "\\")

    monkeypatch.setattr("oo_ratchet.doctor.probes.url2pathname", windows)
    text = '{"url": "file:///C:/work/oo-ratchet", "dir_info": {"editable": true}}'
    _install(monkeypatch, text)
    detail = _probe(tmp_path)["install"].detail
    assert detail == "editable install of C:\\work\\oo-ratchet"


def test_a_malformed_url_warns_instead_of_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(monkeypatch, '{"url": "file://[bad", "dir_info": {"editable": true}}')
    result = _probe(tmp_path)["install"]
    assert result.status is Status.WARN
    assert "direct_url.json" in result.detail


def test_an_unreadable_direct_url_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(monkeypatch, "{not json")
    result = _probe(tmp_path)["install"]
    assert result.status is Status.WARN
    assert "direct_url.json" in result.detail


def test_the_install_check_warns_when_the_package_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(name: str) -> _Installed:
        raise PackageNotFoundError(name)

    monkeypatch.setattr("oo_ratchet.doctor.probes.distribution", missing)
    result = _probe(tmp_path)["install"]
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
    assert "/oo-ratchet-dev:setup-dev" in result.detail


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
