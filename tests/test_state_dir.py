"""Gate state lives in ``.punt-labs/oo-ratchet/`` and never in the project root.

PLD-1 of the Punt Labs repository layout standard puts a tool's shared data
under ``.punt-labs/<tool>/``. These tests drive the real gates in real git
repositories: where each gate writes, the automatic move of the legacy
root-level files on the next run, the refusal when both places hold a file, and
a base commit that still holds the legacy files (the pull request that moves a
repository's own files).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.coupling.cli import main as coupling_main
from oo_ratchet.layers.cli import main as layers_main
from oo_ratchet.oo.cli import main as oo_main
from oo_ratchet.suppression.cli import main as suppression_main
from tests.layers_repo import PYPROJECT

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

STATE = ".punt-labs/oo-ratchet"
MODULE = (
    '"""A module."""\n\nfrom __future__ import annotations\n\n\n'
    'def answer() -> int:\n    """Return the answer."""\n    return 42\n'
)


@dataclass(frozen=True)
class Gate:
    """One gate, the files its first ``--update`` writes and where they were."""

    name: str
    main: Callable[[list[str]], int]
    src: str
    written: tuple[tuple[str, str], ...]  # (legacy root name, new name)


GATES = (
    Gate(
        "oo",
        oo_main,
        "src/pkg",
        (
            (".oo-baseline.json", "oo-baseline.json"),
            (".oo-audit.jsonl", "oo-audit.jsonl"),
        ),
    ),
    Gate(
        "coupling",
        coupling_main,
        "src/pkg",
        (
            (".oo-coupling-baseline.json", "coupling-baseline.json"),
            (".oo-coupling-audit.jsonl", "coupling-audit.jsonl"),
        ),
    ),
    Gate(
        "suppressions",
        suppression_main,
        "src/pkg",
        ((".suppression-baseline.json", "suppression-baseline.json"),),
    ),
    Gate(
        "layers",
        layers_main,
        "src/app",
        (
            (".oo-layers-baseline.json", "layers-baseline.json"),
            (".oo-layers-audit.jsonl", "layers-audit.jsonl"),
        ),
    ),
)


@pytest.fixture(params=GATES, ids=lambda g: g.name)
def gate(
    request: pytest.FixtureRequest,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
) -> Gate:
    """Return a gate, with a clean package committed in the current directory."""
    chosen: Gate = request.param
    monkeypatch.chdir(git_sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    git_sandbox.write("src/pkg/__init__.py", MODULE)
    git_sandbox.write("pyproject.toml", PYPROJECT)
    git_sandbox.write("src/app/__init__.py", "")
    git_sandbox.write("src/app/kernel.py", "")
    git_sandbox.write("src/app/service.py", "import app.kernel\n")
    git_sandbox.write("src/app/cli.py", "")
    git_sandbox.commit("package")
    return chosen


def _adopt(gate: Gate) -> None:
    assert gate.main([gate.src, "--update"]) == 0


def _legacy_layout(root: Path, gate: Gate) -> dict[str, str]:
    """Rewrite the state a gate wrote as the root files an old version left."""
    moved: dict[str, str] = {}
    for legacy, new in gate.written:
        source = root / STATE / new
        moved[legacy] = source.read_text()
        (root / legacy).write_text(moved[legacy])
        source.unlink()
    return moved


def _root_state(root: Path) -> list[str]:
    return sorted(
        p.name for p in root.iterdir() if p.name.startswith((".oo-", ".suppression-"))
    )


def test_update_writes_the_state_directory_and_leaves_the_root_clean(
    gate: Gate, git_sandbox: GitSandbox
) -> None:
    _adopt(gate)
    root = git_sandbox.root
    for _, new in gate.written:
        assert (root / STATE / new).is_file(), new
    assert _root_state(root) == []


def _check_against(gate: Gate, base: str) -> list[str]:
    return [gate.src, "--check", "--base-ref", base, "--require-base"]


def test_legacy_root_files_move_on_the_next_run(
    gate: Gate, git_sandbox: GitSandbox
) -> None:
    _adopt(gate)
    root = git_sandbox.root
    legacy = _legacy_layout(root, gate)
    base = git_sandbox.commit("legacy layout")
    assert gate.main(_check_against(gate, base)) == 0
    for old, new in gate.written:
        assert not (root / old).exists(), old
        assert (root / STATE / new).read_text() == legacy[old], new


def test_both_places_holding_a_file_is_an_error_and_nothing_moves(
    gate: Gate, git_sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    _adopt(gate)
    root = git_sandbox.root
    old, new = gate.written[0]
    (root / old).write_text("legacy\n")
    before = (root / STATE / new).read_text()
    base = git_sandbox.commit("both places")
    capsys.readouterr()
    assert gate.main(_check_against(gate, base)) == 1
    out = capsys.readouterr().out
    assert old in out
    assert f"{STATE}/{new}" in out
    assert (root / old).read_text() == "legacy\n"
    assert (root / STATE / new).read_text() == before


def test_a_base_commit_holding_the_legacy_files_is_still_the_base(
    gate: Gate, git_sandbox: GitSandbox
) -> None:
    _adopt(gate)
    root = git_sandbox.root
    _legacy_layout(root, gate)
    base = git_sandbox.commit("legacy layout")
    assert gate.main(_check_against(gate, base)) == 0  # moves the files
    git_sandbox.commit("state directory")
    assert gate.main(_check_against(gate, base)) == 0


def test_one_gate_run_moves_the_legacy_files_of_every_gate(
    gate: Gate, git_sandbox: GitSandbox
) -> None:
    root = git_sandbox.root
    for other in GATES:
        _adopt(other)
        _legacy_layout(root, other)
    base = git_sandbox.commit("every gate's legacy files")
    assert gate.main(_check_against(gate, base)) == 0
    assert _root_state(root) == []
    for other in GATES:
        for _, new in other.written:
            assert (root / STATE / new).is_file(), new


def test_a_symlinked_state_directory_is_refused_and_nothing_leaves_the_repo(
    gate: Gate,
    git_sandbox: GitSandbox,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    (git_sandbox.root / ".punt-labs").symlink_to(outside, target_is_directory=True)
    capsys.readouterr()
    assert gate.main([gate.src, "--update"]) == 1
    assert "symbolic link" in capsys.readouterr().out
    assert list(outside.iterdir()) == []
