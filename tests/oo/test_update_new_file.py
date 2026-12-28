"""PL-2588: update and reconcile judge a file with no base row as check does.

A row the branch itself recorded for a new file is not a comparison: check
never reads it, so neither write may refuse the file against it. A file that has
a row at the base is refused when worse, as before.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

FUTURE = "from __future__ import annotations\n\n\n"
NEW = "pkg/fresh.py"
OLD = "pkg/kept.py"
MOVED = "pkg/moved.py"
# coupling has no reconcile verb.
oo_writes = pytest.mark.parametrize("verb", ["update", "reconcile"])
writes = pytest.mark.parametrize(
    ("gate", "verb"), [("oo", "update"), ("oo", "reconcile"), ("coupling", "update")]
)


def _imports(count: int) -> str:
    """Return a module with ``count`` internal imports (coupling target 10)."""
    lines = "".join(f"from pkg import m{n}\n" for n in range(count))
    names = ", ".join(f"m{n}" for n in range(count))
    return f"{FUTURE}{lines}\nUSED = ({names},)\n"


def _branches(count: int) -> str:
    """Return a module of one function of complexity ``count + 1`` (target 10)."""
    tests = "".join(f"    if a == {n}:\n        return {n}\n" for n in range(count))
    return f"{FUTURE}def pick(a: int) -> int:\n{tests}    return -1\n"


SHAPES = {
    "oo": (_branches, "max_complexity"),
    "coupling": (_imports, "efferent_coupling"),
}


@pytest.fixture(autouse=True)
def _writes_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests write baselines; CI sets the variable that refuses writes."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


class Branch:
    """A feature branch of a repository, driven through one gate's verbs."""

    _box: GitSandbox
    _capsys: pytest.CaptureFixture[str]
    _gate: str

    def __new__(
        cls, box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
    ) -> Self:
        self = super().__new__(cls)
        self._box, self._capsys, self._gate = box, capsys, gate
        return self

    def start(self, files: dict[str, str], *, recorded: bool = True) -> None:
        """Commit ``files`` on main, with their baseline unless not ``recorded``."""
        leaves = {f"pkg/m{n}.py": FUTURE for n in range(14)}
        for path, text in {"pkg/__init__.py": FUTURE, **leaves, **files}.items():
            self._box.write(path, text)
        self._box.run_git("add", "-A")
        if recorded:
            self.accept("update")
        self._box.commit("main")
        self._box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
        self._box.run_git("checkout", "-q", "-b", "feature")

    def edit(self, path: str, text: str) -> None:
        """Write ``path`` and stage it, so the gate sees a new file as touched."""
        self._box.write(path, text)
        self._box.run_git("add", "-A")

    def run(self, verb: str) -> tuple[int, str]:
        """Run one gate verb; return its exit code and report."""
        self._capsys.readouterr()
        code = main([self._gate, verb, "pkg"])
        return code, self._capsys.readouterr().out

    def accept(self, verb: str) -> None:
        """Run a gate verb that must pass."""
        code, out = self.run(verb)
        assert code == 0, out

    def row(self, path: str) -> dict[str, float]:
        """Return the in-tree row of ``path``."""
        name = f"{self._gate}-baseline.json"
        baseline = self._box.root / ".punt-labs" / "oo-ratchet" / name
        rows: dict[str, dict[str, float]] = json.loads(baseline.read_text())
        return rows[path]


@pytest.fixture
def coupling(
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Branch:
    monkeypatch.chdir(git_sandbox.root)
    return Branch(git_sandbox, capsys, "coupling")


@pytest.fixture
def oo(
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Branch:
    monkeypatch.chdir(git_sandbox.root)
    return Branch(git_sandbox, capsys, "oo")


@pytest.mark.parametrize("cap", [None, 20], ids=["over-target", "within-raised-cap"])
def test_coupling_update_records_a_reworked_new_file(
    coupling: Branch, cap: int | None
) -> None:
    coupling.start({})
    if cap is not None:
        table = f'[tool.oo-ratchet.coupling.caps."{NEW}"]\n'
        coupling.edit("pyproject.toml", f"{table}efferent_coupling = {cap}\n")
    coupling.edit(NEW, _imports(8))
    coupling.accept("update")
    coupling.edit(NEW, _imports(12))
    coupling.accept("update")
    assert coupling.row(NEW)["efferent_coupling"] == 12.0
    coupling.accept("check")


def test_coupling_update_ignores_a_row_the_branch_committed(
    coupling: Branch, git_sandbox: GitSandbox
) -> None:
    coupling.start({})
    coupling.edit(NEW, _imports(8))
    coupling.accept("update")
    git_sandbox.commit("new module and its row")
    coupling.edit(NEW, _imports(12))
    coupling.accept("update")


@oo_writes
def test_oo_records_a_reworked_new_file_and_check_refuses_it(
    oo: Branch, verb: str
) -> None:
    oo.start({})
    oo.edit(NEW, _branches(1))
    oo.accept("update")
    oo.edit(NEW, _branches(12))
    oo.accept(verb)
    assert oo.row(NEW)["max_complexity"] == 13.0
    code, out = oo.run("check")
    assert code == 1, out
    assert f"{NEW}: max_complexity" in out


@oo_writes
def test_oo_ignores_a_row_the_branch_committed(
    oo: Branch, git_sandbox: GitSandbox, verb: str
) -> None:
    oo.start({})
    oo.edit(NEW, _branches(1))
    oo.accept("update")
    git_sandbox.commit("new module and its row")
    oo.edit(NEW, _branches(12))
    oo.accept(verb)


@writes
def test_a_file_with_a_base_row_is_still_refused(
    request: pytest.FixtureRequest, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({OLD: make(8)})
    branch.edit(OLD, make(12))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@writes
def test_a_renamed_file_with_a_base_row_is_still_refused(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({OLD: make(12)})
    git_sandbox.run_git("mv", OLD, MOVED)
    branch.edit(MOVED, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{MOVED}: {metric}" in out


@writes
def test_the_gain_an_in_tree_row_locked_is_kept(
    request: pytest.FixtureRequest, gate: str, verb: str
) -> None:
    make, _ = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({OLD: make(13)})
    branch.edit(OLD, make(11))
    branch.accept("update")
    branch.edit(OLD, make(12))
    code, out = branch.run(verb)
    # oo compares with the base row too, so giving back part of the gain passes.
    kept = 0 if (gate, verb) == ("oo", "update") else 1
    assert code == kept, out


@writes
def test_a_write_fails_closed_on_a_corrupt_base_baseline(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    make, _ = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({})
    baseline = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    good = (git_sandbox.root / baseline).read_text()
    git_sandbox.write(baseline, "not json\n")
    git_sandbox.commit("corrupt base")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    git_sandbox.write(baseline, good)
    branch.edit(NEW, make(1))
    code, out = branch.run(verb)
    assert code != 0, out
    assert git_sandbox.root.joinpath(baseline).read_text() == good


@writes
def test_the_in_tree_row_is_compared_when_the_base_has_no_baseline(
    request: pytest.FixtureRequest, gate: str, verb: str
) -> None:
    make, _ = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({}, recorded=False)
    branch.edit(NEW, make(8))
    branch.accept("update")
    branch.edit(NEW, make(12))
    code, out = branch.run(verb)
    assert code == 1, out
