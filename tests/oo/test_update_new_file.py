"""PL-2588: update and reconcile judge a file with no base row as check does.

A row the branch recorded for a file it added, and did not commit, is not a
comparison: neither write may refuse the file against it. A file the base tree
has, or whose row is committed, is refused when worse.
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

    def run(self, verb: str, *options: str) -> tuple[int, str]:
        """Run one gate verb; return its exit code and report."""
        self._capsys.readouterr()
        code = main([self._gate, verb, "pkg", *options])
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


@writes
def test_a_row_head_committed_still_binds(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({})
    branch.edit(NEW, make(8))
    branch.accept("update")
    git_sandbox.commit("new module and its row")
    branch.edit(NEW, make(12))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{NEW}: {metric}" in out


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


def _corrupt_base(branch: Branch, box: GitSandbox, gate: str, bad: bytes) -> str:
    """Start with ``OLD`` and commit ``bad`` as the base baseline; return the base.

    The work tree keeps the good baseline.
    """
    branch.start({OLD: SHAPES[gate][0](8)})
    baseline = box.root / ".punt-labs" / "oo-ratchet" / f"{gate}-baseline.json"
    good = baseline.read_bytes()
    baseline.write_bytes(bad)
    base = box.commit("corrupt base")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    baseline.write_bytes(good)
    return base.strip()


@pytest.mark.parametrize("bad", [b"not json\n", b"\xff\xfe{"], ids=["json", "utf8"])
@writes
def test_a_corrupt_base_baseline_fails_closed_where_a_file_would_be_refused(
    request: pytest.FixtureRequest,
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    gate: str,
    verb: str,
    bad: bytes,
) -> None:
    branch: Branch = request.getfixturevalue(gate)
    base = _corrupt_base(branch, git_sandbox, gate, bad)
    name = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    good = (git_sandbox.root / name).read_text()
    branch.edit(OLD, SHAPES[gate][0](12))
    capsys.readouterr()
    code = main([gate, verb, "pkg"])
    said = "".join(capsys.readouterr())
    assert code != 0, said
    assert f"{base}:{name}" in said
    assert (git_sandbox.root / name).read_text() == good


@pytest.mark.parametrize(
    ("gate", "verb"), [("oo", "reconcile"), ("coupling", "update")]
)
def test_an_unread_corrupt_base_baseline_does_not_stop_a_write(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    branch: Branch = request.getfixturevalue(gate)
    _corrupt_base(branch, git_sandbox, gate, b"not json\n")
    git_sandbox.commit("baseline repaired")
    branch.edit(NEW, SHAPES[gate][0](1))
    code, out = branch.run(verb)
    assert code == 0, out


@writes
def test_an_unread_corrupt_tip_baseline_does_not_stop_a_write(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    branch: Branch = request.getfixturevalue(gate)
    branch.start({})
    name = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    git_sandbox.run_git("checkout", "-q", "-b", "tip")
    git_sandbox.write(name, "not json\n")
    git_sandbox.commit("corrupt tip")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "tip")
    git_sandbox.run_git("checkout", "-q", "feature")
    branch.edit(NEW, SHAPES[gate][0](1))
    code, out = branch.run(verb)
    assert code == 0, out


@pytest.mark.parametrize("gate", ["oo", "coupling"])
def test_an_unborn_head_has_no_committed_baseline(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({})
    git_sandbox.run_git("checkout", "-q", "--orphan", "lone")
    branch.edit(NEW, make(8))
    code, out = branch.run("update", "--base-ref", "origin/main")
    assert code == 0, out
    branch.edit(NEW, make(12))
    code, out = branch.run("update", "--base-ref", "origin/main")
    assert code == 1, out
    assert f"{NEW}: {metric}" in out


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


def _main_baseline(box: GitSandbox, gate: str, rows: dict[str, object]) -> None:
    """Commit ``rows`` as the baseline and move origin/main to that commit."""
    box.write(f".punt-labs/oo-ratchet/{gate}-baseline.json", json.dumps(rows) + "\n")
    box.commit("main: another baseline")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.mark.parametrize("shape", ["no-row", "empty", "dot-key"])
@pytest.mark.parametrize("backfill", ["committed", "uncommitted"])
@writes
def test_a_file_of_the_base_tree_is_refused_whatever_the_base_rows_say(
    request: pytest.FixtureRequest,
    git_sandbox: GitSandbox,
    gate: str,
    verb: str,
    shape: str,
    backfill: str,
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({OLD: make(12)})
    name = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    rows: dict[str, object] = json.loads((git_sandbox.root / name).read_text())
    kept = rows.pop(OLD)
    changed = {
        "no-row": rows,
        "empty": {},
        "dot-key": {**rows, f"./{OLD}": kept},
    }[shape]
    _main_baseline(git_sandbox, gate, changed)
    branch.accept("update")
    if backfill == "committed":
        git_sandbox.commit("backfilled row")
    branch.edit(OLD, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


def _added_on_main(branch: Branch, box: GitSandbox, text: str) -> str:
    """Add ``OLD`` and its row on main; return the commit before it."""
    branch.start({})
    before = box.run_git("rev-parse", "HEAD").strip()
    branch.edit(OLD, text)
    branch.accept("update")
    box.commit("main: kept.py and its row")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    return before


@writes
def test_a_stale_origin_main_does_not_make_a_recorded_file_new(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    before = _added_on_main(branch, git_sandbox, make(12))
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", before)
    branch.edit(OLD, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@pytest.mark.parametrize("gate", ["oo", "coupling"])
def test_an_old_base_ref_does_not_make_a_recorded_file_new(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    before = _added_on_main(branch, git_sandbox, make(12))
    branch.edit(OLD, make(13))
    code, out = branch.run("update", "--base-ref", before)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@writes
def test_a_file_deleted_and_added_again_is_compared_with_the_base_row(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({OLD: make(12)})
    git_sandbox.run_git("rm", "-q", OLD)
    branch.accept("update")
    git_sandbox.commit("deleted")
    branch.edit(OLD, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out
    baseline = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    assert OLD not in json.loads((git_sandbox.root / baseline).read_text())


def test_oo_update_compares_a_base_row_whose_file_the_base_tree_lacks(
    oo: Branch, git_sandbox: GitSandbox
) -> None:
    make, metric = SHAPES["oo"]
    gate, verb, branch = "oo", "update", oo
    branch.start({OLD: make(12)})
    git_sandbox.run_git("rm", "-q", OLD)
    git_sandbox.commit("file gone, row stays")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    branch.accept("update")
    name = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    rows: dict[str, object] = json.loads((git_sandbox.root / name).read_text())
    rows.pop(OLD, None)
    git_sandbox.write(name, json.dumps(rows) + "\n")
    git_sandbox.commit("row dropped")
    branch.edit(OLD, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


def _incoming(branch: Branch, box: GitSandbox, name: str, path: str, text: str) -> None:
    """Commit ``path`` on a new branch ``name`` off main, then return to feature."""
    box.run_git("checkout", "-q", "-b", name, "origin/main")
    branch.edit(path, text)
    if path == OLD:
        branch.accept("update")
    box.commit(f"{name}: {path}")
    box.run_git("checkout", "-q", "feature")


@pytest.mark.parametrize("others", [(), ("notes",)], ids=["merge", "octopus"])
@writes
def test_a_file_an_uncommitted_merge_brings_in_is_not_new(
    request: pytest.FixtureRequest,
    git_sandbox: GitSandbox,
    gate: str,
    verb: str,
    others: tuple[str, ...],
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({})
    for name in others:
        _incoming(branch, git_sandbox, name, f"{name}.txt", "text")
    _incoming(branch, git_sandbox, "incoming", OLD, make(12))
    git_sandbox.write("work.txt", "branch work")
    git_sandbox.commit("branch: work")
    git_sandbox.run_git("merge", "-q", "--no-commit", "--no-ff", *others, "incoming")
    branch.edit(OLD, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@pytest.mark.parametrize("committed", ["{}\n", None], ids=["empty", "absent"])
@writes
def test_nothing_is_new_when_head_has_no_baseline_rows(
    request: pytest.FixtureRequest,
    git_sandbox: GitSandbox,
    gate: str,
    verb: str,
    committed: str | None,
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    before = _added_on_main(branch, git_sandbox, make(12))
    name = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    good = (git_sandbox.root / name).read_text()
    if committed is None:
        git_sandbox.run_git("rm", "-q", name)
    else:
        git_sandbox.write(name, committed)
    git_sandbox.commit("HEAD: no rows")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", before)
    git_sandbox.write(name, good)
    branch.edit(OLD, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@writes
def test_a_file_a_squash_merge_brings_in_is_not_new(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({})
    _incoming(branch, git_sandbox, "incoming", OLD, make(12))
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "incoming")
    git_sandbox.write("work.txt", "branch work")
    git_sandbox.commit("branch: work")
    git_sandbox.run_git("merge", "-q", "--squash", "incoming")
    branch.edit(OLD, make(13))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@writes
def test_a_committed_row_under_another_spelling_of_the_path_still_binds(
    request: pytest.FixtureRequest, git_sandbox: GitSandbox, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    branch: Branch = request.getfixturevalue(gate)
    branch.start({})
    name = f".punt-labs/oo-ratchet/{gate}-baseline.json"
    rows: dict[str, object] = json.loads((git_sandbox.root / name).read_text())
    spelled = {**rows, f"./{NEW}": {metric: 9.0}}
    git_sandbox.write(name, json.dumps(spelled) + "\n")
    git_sandbox.commit("a row keyed ./")
    branch.edit(NEW, make(8))
    branch.accept("update")
    branch.edit(NEW, make(12))
    code, out = branch.run(verb)
    assert code == 1, out
    assert f"{NEW}: {metric}" in out
