"""Locks, local markers, other projects' plugins, git timeouts."""

from __future__ import annotations

import json
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.adapters import checkout, gitprocess

if TYPE_CHECKING:
    from collections.abc import Generator

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

PLUGIN = "oo-ratchet@punt-labs"
PROJECT = ("--scope", "project")


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


@pytest.mark.usefixtures("root")
def test_the_settings_file_is_locked_even_when_the_first_read_leaves_it(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["enable", *PROJECT]) == 0
    (git_sandbox.root / ".punt-labs/oo-ratchet/granted.json").unlink()
    locked: list[str] = []
    held = checkout.Checkout.locked

    @contextmanager
    def recording(files: checkout.Checkout, *hosts: str) -> Generator[None]:
        locked.extend(hosts)
        with held(files, *hosts):
            yield

    monkeypatch.setattr(checkout.Checkout, "locked", recording)
    assert main(["disable", *PROJECT]) == 0
    assert locked == ["CLAUDE.md", ".claude/settings.json"]


@pytest.mark.usefixtures("root")
def test_a_project_enable_says_this_checkout_stays_off(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["enable", *PROJECT]) == 0
    assert main(["disable"]) == 0
    capsys.readouterr()
    assert main(["enable", *PROJECT]) == 0
    assert "stays off in this checkout" in capsys.readouterr().out


def test_another_projects_install_is_not_on_here(
    root: Path,
    claude_stub: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    other = tmp_path_factory.mktemp("other")
    entry = {"id": PLUGIN, "scope": "local", "enabled": True}
    elsewhere = {**entry, "projectPath": str(other)}
    (claude_stub / "list").write_text(json.dumps([elsewhere]))
    (root / "sub").mkdir()
    monkeypatch.chdir(root / "sub")
    assert main(["doctor"]) == 0
    assert f"{PLUGIN} is not installed" in capsys.readouterr().out
    calls = (claude_stub / "calls").read_text().splitlines()
    assert calls == [f"{root}|plugin list --json"]


@pytest.mark.usefixtures("root")
def test_a_git_timeout_is_an_ordinary_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real = gitprocess.run_text

    def slow(
        command: list[str], *, cwd: Path, timeout: float
    ) -> subprocess.CompletedProcess[str]:
        if "--git-path" in command:
            raise subprocess.TimeoutExpired(command, timeout)
        return real(command, cwd=cwd, timeout=timeout)

    monkeypatch.setattr("oo_ratchet.core.adapters.checkout.run_text", slow)
    assert main(["enable"]) == 2
    assert "git did not name info/exclude" in capsys.readouterr().err


def test_a_lone_surrogate_names_the_settings_file(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / ".claude").mkdir()
    (root / ".claude/settings.local.json").write_text('{"model": "\\ud800"}')
    assert main(["enable"]) == 2
    err = capsys.readouterr().err
    assert ".claude/settings.local.json holds a lone surrogate" in err


@pytest.mark.usefixtures("root")
def test_a_plugin_list_that_cannot_be_read_fails_doctor(
    claude_stub: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (claude_stub / "list").write_text("nonsense")
    assert main(["doctor"]) == 1
    assert "FAIL  plugin: claude plugin list --json" in capsys.readouterr().out


@pytest.mark.usefixtures("root")
def test_a_failing_plugin_list_fails_doctor(
    claude_stub: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (claude_stub / "list-code").write_text("3")
    assert main(["doctor"]) == 1
    assert "FAIL  plugin: claude plugin list --json" in capsys.readouterr().out
