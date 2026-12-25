"""A directory the scan cannot list fails the gate instead of shrinking it."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.sources import _expand_root_pattern
from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from collections.abc import Iterator

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

HIDDEN = "class Bad:\n    def __init__(self, a, b, c, d, e):\n        self.a = a\n"
LAYERS = (
    '[project]\nname = "pkg"\n\n'
    '[tool.oo-ratchet.layers.core]\nprefixes = ["locked"]\nimports = []\n'
)


@pytest.fixture
def locked_dir(git_sandbox: GitSandbox) -> Iterator[Path]:
    """Return ``pkg/locked`` of a committed package, made unreadable."""
    if os.geteuid() == 0:
        pytest.skip("root lists a mode-000 directory")
    root = commit(
        git_sandbox,
        {
            "pyproject.toml": LAYERS,
            "pkg/__init__.py": CLEAN,
            "pkg/locked/__init__.py": CLEAN,
            "pkg/locked/hidden.py": HIDDEN,
        },
    )
    locked = root / "pkg" / "locked"
    locked.chmod(0)
    yield locked
    locked.chmod(0o755)


@pytest.mark.parametrize(
    "argv",
    [
        ("coupling", "show", "pkg", "--per-file"),
        ("coupling", "show", "pkg", "--json"),
        ("oo", "show", "pkg", "--per-file"),
        ("oo", "check", "pkg"),
        ("suppressions", "show", "pkg", "--json"),
        ("design", "list", "pkg", "--json"),
        ("layers", "show", "pkg", "--json"),
    ],
)
def test_gate_exits_2_naming_the_directory(
    argv: tuple[str, ...],
    locked_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(locked_dir.parents[1])
    code, out = run(capsys, *argv)
    assert code == 2, out
    # design prints its own "oo-ratchet design list: error: <cause>"; the rest
    # print "oo-ratchet <noun> <verb>: error: incomplete scan: <cause>".
    assert "cannot read pkg/locked: Permission denied" in out


def test_namespace_scan_exits_2(
    locked_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(locked_dir.parents[1])
    code, out = run(capsys, "oo", "show", "pkg", "--namespace", "pkg", "--per-file")
    assert code == 2, out
    assert "incomplete scan: cannot read" in out


NAMESPACE = (
    '[project]\nname = "x"\n\n'
    '[tool.oo-ratchet]\nnamespace = "ns"\nroots = ["parts/*/ns"]\n'
)
GOOD = CLEAN + "\n\ndef one() -> int:\n    return 1\n"


@pytest.fixture
def locked_glob_part(git_sandbox: GitSandbox) -> Iterator[Path]:
    """Return a baselined namespace repo whose ``parts/b`` is unreadable.

    ``parts/b/ns/hidden.py`` regressed after the baselines were committed, so a
    gate that drops ``parts/b`` from the ``parts/*/ns`` glob passes a regression.
    """
    if os.geteuid() == 0:
        pytest.skip("root lists a mode-000 directory")
    root = commit(
        git_sandbox,
        {
            "pyproject.toml": NAMESPACE,
            "parts/a/ns/m.py": GOOD,
            "parts/b/ns/hidden.py": GOOD,
        },
    )
    previous = Path.cwd()
    os.chdir(root)
    try:
        for gate in ("oo", "coupling"):
            assert dispatch([gate, "update"]) == 0
    finally:
        os.chdir(previous)
    git_sandbox.commit("baselines")
    git_sandbox.write("parts/b/ns/hidden.py", HIDDEN)
    part = root / "parts" / "b"
    part.chmod(0)
    yield root
    part.chmod(0o755)


@pytest.mark.parametrize("gate", ["oo", "coupling"])
def test_glob_root_over_unlistable_directory_exits_2(
    gate: str,
    locked_glob_part: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(locked_glob_part)
    code, out = run(capsys, gate, "check", "--base-ref", "HEAD")
    assert code == 2, out
    assert "incomplete scan: cannot read" in out
    assert "parts/b" in out


def test_glob_root_matches_with_the_platforms_case_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where the platform folds case (Windows' ``normcase``), a root pattern
    ``parts/*/App*`` matches ``parts/x/app``, as ``Path.glob`` did."""
    (tmp_path / "parts" / "x" / "app").mkdir(parents=True)
    monkeypatch.setattr(os.path, "normcase", str.lower)
    found = _expand_root_pattern(tmp_path / "parts" / "*" / "App*")
    monkeypatch.undo()
    assert found == [tmp_path / "parts" / "x" / "app"]


def test_goal_show_reports_the_incomplete_scan_as_the_other_gates_do(
    locked_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = locked_dir.parents[1]
    with (root / "pyproject.toml").open("a", encoding="utf-8") as toml:
        for check in ("layers", "design", "oo", "coupling", "suppressions"):
            table = f"[tool.oo-ratchet.goal.{check}]"
            toml.write(f'\n{table}\nmode = "advise"\nallow = 0\n')
    monkeypatch.chdir(root)
    capsys.readouterr()
    assert dispatch(["goal", "show", "pkg"]) == 2
    err = capsys.readouterr().err
    expected = "oo-ratchet goal show: error: incomplete scan: cannot read pkg/locked"
    assert expected in err
    assert "failed unexpectedly" not in err
