"""PL-2744: check compares a file of the base tree that has no base row.

The base baseline can lack the row, be ``{}``, or spell its key another way.
None of those makes a file of the base tree new: it is compared with its scores
there. Only a file the base tree does not have is new.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from tests.feature_branch import FUTURE, SHAPES, Branch

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

OLD = "pkg/kept.py"
MOVED = "pkg/moved.py"
NEW = "pkg/fresh.py"

gates = pytest.mark.parametrize("gate", ["coupling", "oo"])
routes = pytest.mark.parametrize("route", ["no-row", "empty", "dot-key"])


@pytest.fixture(autouse=True)
def _writes_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests write baselines; CI sets the variable that refuses writes."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


@pytest.fixture
def box(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> GitSandbox:
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox


def _baseline(gate: str) -> str:
    return f".punt-labs/oo-ratchet/{gate}-baseline.json"


def _commit_main(box: GitSandbox, message: str) -> str:
    """Commit the work tree and move origin/main there; return the commit."""
    base = box.commit(message)
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    return base


def _spoil_base_rows(box: GitSandbox, gate: str, route: str) -> None:
    """Commit a base baseline that has no row under ``OLD``'s own key."""
    path = box.root / _baseline(gate)
    rows: dict[str, object] = json.loads(path.read_text())
    kept = rows.pop(OLD)
    # A dot-key row is that file's row, so it records what the tree holds.
    spoiled = {"no-row": rows, "empty": {}, "dot-key": {**rows, f"./{OLD}": kept}}
    box.write(_baseline(gate), json.dumps(spoiled[route]) + "\n")
    _commit_main(box, f"main: {route}")


def _checked(branch: Branch, path: str, text: str) -> tuple[int, str]:
    """Rewrite ``path``, record it, and check the change."""
    branch.edit(path, text)
    branch.accept("update")
    return branch.run("check")


@pytest.fixture
def start(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, route: str
) -> Branch:
    """A branch whose base tree has ``OLD``, over its targets, with no base row."""
    branch = Branch(box, capsys, gate)
    branch.start({OLD: SHAPES[gate][0](12)})
    _spoil_base_rows(box, gate, route)
    return branch


@gates
@routes
def test_a_worsened_base_file_fails(start: Branch, gate: str) -> None:
    make, metric = SHAPES[gate]
    code, out = _checked(start, OLD, make(13))
    assert code == 1, out
    assert f"{OLD}: {metric}" in out
    assert "REGRESSED" in out


@gates
@routes
def test_an_improved_base_file_passes(start: Branch, gate: str) -> None:
    make, _ = SHAPES[gate]
    code, out = _checked(start, OLD, make(11))
    assert code == 0, out


@gates
@pytest.mark.parametrize("route", ["no-row"])
def test_an_unchanged_base_file_has_no_regression(start: Branch, gate: str) -> None:
    make, _ = SHAPES[gate]
    code, out = _checked(start, OLD, make(12) + "# a comment\n")
    assert "REGRESSED" not in out
    # oo still asks for an improvement on a file over its targets.
    assert code == (1 if gate == "oo" else 0), out


@gates
def test_a_renamed_base_file_is_compared_with_its_old_name(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    make, metric = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({OLD: make(12)})
    _spoil_base_rows(box, gate, "no-row")
    box.run_git("mv", OLD, MOVED)
    code, out = _checked(branch, MOVED, make(13))
    assert code == 1, out
    assert f"{MOVED}: {metric}" in out


@gates
def test_a_dot_key_row_is_compared_rather_than_the_base_tree(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    make, metric = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({OLD: make(12)})
    path = box.root / _baseline(gate)
    rows: dict[str, dict[str, float]] = json.loads(path.read_text())
    kept = rows.pop(OLD)
    rows[f"./{OLD}"] = {**kept, metric: kept[metric] - 1}
    box.write(_baseline(gate), json.dumps(rows) + "\n")
    _commit_main(box, "main: a tighter ./ row")
    code, out = _checked(branch, OLD, make(12) + "# a comment\n")
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


def test_a_dot_key_row_holds_a_reverted_file_to_the_locked_row(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    make, _ = SHAPES["oo"]
    branch = Branch(box, capsys, "oo")
    branch.start({OLD: make(12)})
    path = box.root / _baseline("oo")
    rows: dict[str, object] = json.loads(path.read_text())
    good = path.read_text()
    rows[f"./{OLD}"] = rows.pop(OLD)
    box.write(_baseline("oo"), json.dumps(rows) + "\n")
    _commit_main(box, "main: a ./ row")
    # The branch keeps a row for a gain it then reverted.
    locked: dict[str, dict[str, float]] = json.loads(good)
    locked[OLD]["max_complexity"] = 11.0
    box.write(_baseline("oo"), json.dumps(locked) + "\n")
    branch.edit("notes.txt", "a change with no python file")
    code, out = branch.run("check")
    assert code == 1, out
    assert OLD in out


@gates
def test_a_file_the_branch_added_is_new(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    make, _ = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({})
    code, out = _checked(branch, NEW, make(12))
    assert "NEW" in out
    assert code == (1 if gate == "oo" else 0), out
    assert ("INFO" in out) == (gate == "coupling")


def test_a_module_renamed_from_a_text_file_is_new(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    make, _ = SHAPES["coupling"]
    branch = Branch(box, capsys, "coupling")
    branch.start({"pkg/kept.txt": make(12)})
    box.run_git("mv", "pkg/kept.txt", OLD)
    code, out = _checked(branch, OLD, make(13))
    assert code == 0, out
    assert "INFO" in out


@gates
def test_an_unparseable_base_file_fails_closed(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    make, _ = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({})
    box.write(OLD, f"{FUTURE}def broken(:\n")
    base = _commit_main(box, "main: a module that does not parse")
    branch.edit(OLD, make(8))
    branch.accept("update")
    capsys.readouterr()
    code = main([gate, "check", "pkg"])
    said = "".join(capsys.readouterr())
    assert code == 2, said
    assert f"{OLD} could not be read or parsed at the base commit {base}" in said


def test_a_file_added_after_the_base_commit_is_new(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    make, _ = SHAPES["coupling"]
    branch = Branch(box, capsys, "coupling")
    branch.start({})
    before = box.run_git("rev-parse", "HEAD").strip()
    branch.edit(OLD, make(12))
    branch.accept("update")
    _commit_main(box, "main: a module and its row")
    branch.edit(OLD, make(13))
    branch.run("update")
    code, out = branch.run("check", "--base-ref", before)
    assert code == 0, out
    assert "INFO" in out
