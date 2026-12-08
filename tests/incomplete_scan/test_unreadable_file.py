"""A module the scan cannot read or decode stops every gate with exit 2."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

LAYERS = (
    '[project]\nname = "pkg"\n\n'
    '[tool.oo-ratchet.layers.core]\nprefixes = ["sub"]\nimports = []\n'
)
GOOD = CLEAN + "\n\ndef one() -> int:\n    return 1\n"
GATES = [
    ("layers", "show", "pkg", "--json"),
    ("design", "list", "pkg"),
    ("design", "list", "pkg", "--json"),
    ("suppressions", "show", "pkg", "--json"),
    ("suppressions", "check", "pkg", "--base-ref", "HEAD"),
]


@pytest.fixture
def package(git_sandbox: GitSandbox) -> Path:
    """Return the root of a committed, readable package with a layer table."""
    return commit(
        git_sandbox,
        {
            "pyproject.toml": LAYERS,
            "pkg/__init__.py": CLEAN,
            "pkg/sub/__init__.py": CLEAN,
            "pkg/a.py": GOOD,
        },
    )


@pytest.mark.parametrize("argv", GATES)
def test_unreadable_module_exits_2_naming_it(
    argv: tuple[str, ...],
    package: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if os.geteuid() == 0:
        pytest.skip("root reads a mode-000 file")
    locked = package / "pkg" / "locked.py"
    locked.write_text(GOOD + "x = 1  # noqa: E501\n")
    locked.chmod(0)
    monkeypatch.chdir(package)
    try:
        code, out = run(capsys, *argv)
    finally:
        locked.chmod(0o644)
    assert code == 2, out
    assert "cannot read pkg/locked.py: Permission denied" in out


@pytest.mark.parametrize("argv", GATES)
def test_non_utf8_module_exits_2_naming_it(
    argv: tuple[str, ...],
    package: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (package / "pkg" / "latin.py").write_bytes(b"x = 1\ny = '\xe9'\n")
    monkeypatch.chdir(package)
    code, out = run(capsys, *argv)
    assert code == 2, out
    assert "cannot read pkg/latin.py: not UTF-8" in out


def test_layers_unparseable_module_exits_2_naming_it(
    package: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (package / "pkg" / "bad.py").write_text("def broken(:\n")
    monkeypatch.chdir(package)
    code, out = run(capsys, "layers", "show", "pkg", "--json")
    assert code == 2, out
    assert "incomplete scan: pkg/bad.py could not be parsed" in out


def test_design_keeps_an_unparseable_module_advisory(
    package: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (package / "pkg" / "bad.py").write_text("def broken(:\n")
    monkeypatch.chdir(package)
    code, out = run(capsys, "design", "list", "pkg")
    assert code == 0, out
    assert "skipped (unparseable): pkg/bad.py" in out


def test_suppressions_refuses_a_module_its_coding_cookie_rejects(
    package: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A module that is valid UTF-8 but declares ``ascii`` is not retried as
    UTF-8: its declared decoding failed, so the scan is incomplete."""
    (package / "pkg" / "liar.py").write_text(
        "# coding: ascii\ny = 'é'\n", encoding="utf-8"
    )
    monkeypatch.chdir(package)
    code, out = run(capsys, "suppressions", "show", "pkg", "--json")
    assert code == 2, out
    assert "cannot read pkg/liar.py: not valid under its declared encoding" in out
