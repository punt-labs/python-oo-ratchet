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
    """Rewrite ``path``, try to record it, and check the change."""
    branch.edit(path, text)
    branch.run("update")  # refused when the file is worse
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


held = pytest.mark.parametrize("route", ["no-row", "empty", "dot-key"])
writes = pytest.mark.parametrize(
    ("gate", "verb"), [("oo", "update"), ("oo", "reconcile"), ("coupling", "update")]
)


@writes
@held
def test_a_write_refuses_a_worsened_base_file(
    start: Branch, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    start.edit(OLD, make(13))
    code, out = start.run(verb)
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@writes
@held
def test_a_write_records_an_improved_base_file(
    start: Branch, gate: str, verb: str
) -> None:
    make, metric = SHAPES[gate]
    start.edit(OLD, make(11))
    code, out = start.run(verb)
    assert code == 0, out
    assert "files improved: 1" in out
    # complexity is one more than the branch count
    assert start.row(OLD)[metric] == (12.0 if gate == "oo" else 11.0)


@gates
@held
def test_relax_waives_a_worsened_base_file(start: Branch, gate: str) -> None:
    make, _ = SHAPES[gate]
    start.edit(OLD, make(13))
    start.run("update")
    code, out = start.run("relax", "--file", OLD, "--justify", "a required change")
    assert code == 0, out
    code, out = start.run("check")
    assert code == 0, out
    assert "RELAXED" in out


@gates
def test_relax_waives_a_renamed_base_file(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    make, _ = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({OLD: make(12)})
    _spoil_base_rows(box, gate, "no-row")
    box.run_git("mv", OLD, MOVED)
    branch.edit(MOVED, make(13))
    code, out = branch.run("relax", "--file", MOVED, "--justify", "a required change")
    assert code == 0, out
    code, out = branch.run("check")
    assert code == 0, out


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


broken = pytest.mark.parametrize(
    "content", [b"def broken(:\n", b"X = '\xe9'\n"], ids=["syntax", "encoding"]
)


@gates
@broken
@pytest.mark.parametrize("count", [8, 12], ids=["at-target", "over-target"])
def test_a_base_file_with_no_scores_is_judged_as_new(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    gate: str,
    content: bytes,
    count: int,
) -> None:
    make, _ = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({})
    (box.root / OLD).write_bytes(content)
    _commit_main(box, "main: a module that cannot be read")
    branch.edit(OLD, make(count))
    code, out = branch.run("relax", "--file", OLD, "--justify", "x")
    assert code == 1, out  # as for any file with no row
    code, out = branch.run("update")
    assert code == 0, out
    if gate == "oo":
        assert "files improved: 0" in out
        code, out = branch.run("reconcile")
        assert code == 0, out
    code, out = branch.run("check")
    assert code == (1 if gate == "oo" and count == 12 else 0), out
    assert "NEW" in out
    assert ("INFO" in out) == (gate == "coupling")


@writes
def test_a_git_failure_at_the_base_fails_closed(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, verb: str
) -> None:
    make, _ = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({OLD: make(12)})
    _spoil_base_rows(box, gate, "no-row")
    base = box.run_git("rev-parse", "HEAD").strip()
    hook = box.write(
        ".git/hooks/post-checkout", "#!/bin/sh\necho hook-says-no >&2\nexit 1\n"
    )
    hook.chmod(0o755)
    box.write(OLD, make(11))
    for command in (verb, "check"):
        capsys.readouterr()
        code = main([gate, command, "pkg"])
        said = "".join(capsys.readouterr())
        assert code != 0, said
        assert f"cannot read {OLD} at the base commit {base}" in said
        assert "hook-says-no" in said
        assert "to score files as they stood there" in said


@gates
@held
def test_a_scoped_bless_compares_a_base_file_with_the_base_tree(
    start: Branch, gate: str
) -> None:
    make, metric = SHAPES[gate]
    start.edit(OLD, make(13))
    code, out = start.run("rebaseline", "--file", OLD, "--reason", "x")
    assert code == 1, out
    assert metric in out
    start.edit(OLD, make(11))
    code, out = start.run("rebaseline", "--file", OLD, "--reason", "x")
    assert code == 0, out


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


OUTSIDE = "tools/kept.py"


def _moved_in(
    box: GitSandbox, branch: Branch, gate: str, files: dict[str, str]
) -> None:
    """Move a module from outside the scanned ``pkg`` into it."""
    make, _ = SHAPES[gate]
    branch.start({OUTSIDE: make(12), **files})
    box.run_git("mv", OUTSIDE, OLD)


@gates
def test_a_module_moved_into_the_source_is_new(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    branch = Branch(box, capsys, gate)
    _moved_in(box, branch, gate, {})
    over = 1 if gate == "oo" else 0  # over its targets
    for verb in ("relax", "rebaseline"):
        text = "--justify" if verb == "relax" else "--reason"
        code, out = branch.run(verb, "--file", OLD, text, "x")
        assert code == 1, out  # as for any new file
    code, out = branch.run("update")
    assert code == 0, out
    if gate == "oo":
        code, out = branch.run("reconcile")
        assert code == 0, out
    code, out = branch.run("check")
    assert code == over, out
    assert "NEW" in out
    assert "REGRESSED" not in out


def test_a_moved_in_module_over_target_fails_beside_an_improvement(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    make, metric = SHAPES["oo"]
    branch = Branch(box, capsys, "oo")
    _moved_in(box, branch, "oo", {"pkg/helper.py": make(12)})
    code, out = _checked(branch, "pkg/helper.py", make(11))
    assert code == 1, out
    assert f"{OLD}: {metric}" in out


@gates
def test_a_rename_between_two_roots_is_compared_with_the_base_score(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    make, metric = SHAPES[gate]
    old, new = "pkg/ns/old.py", "lib/ns/old.py"
    box.write(
        "pyproject.toml",
        '[project]\nname = "x"\nversion = "0"\n\n'
        '[tool.oo-ratchet]\nnamespace = "ns"\nroots = ["lib/ns", "pkg/ns"]\n',
    )
    box.write("lib/ns/stay.py", FUTURE)
    for n in range(14):
        box.write(f"lib/ns/m{n}.py", FUTURE)
    box.write(old, make(12).replace("from pkg import", "from ns import"))
    box.run_git("add", "-A")
    capsys.readouterr()
    assert main([gate, "update"]) == 0
    rows: dict[str, object] = json.loads((box.root / _baseline(gate)).read_text())
    del rows[old]
    box.write(_baseline(gate), json.dumps(rows) + "\n")
    _commit_main(box, "main: no row for old.py")
    box.run_git("checkout", "-q", "-b", "feature")
    box.run_git("mv", old, new)
    box.write(new, make(13).replace("from pkg import", "from ns import"))
    box.run_git("add", "-A")
    main([gate, "update"])
    capsys.readouterr()
    code = main([gate, "check"])
    out = capsys.readouterr().out
    assert code == 1, out
    assert f"{new}: {metric}" in out
    assert "REGRESSED" in out


@gates
@pytest.mark.parametrize("dropped", [True, False], ids=["no-row", "row"])
def test_a_scoped_bless_follows_a_rename(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    gate: str,
    *,
    dropped: bool,
) -> None:
    make, metric = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({OLD: make(12)})
    if dropped:
        _spoil_base_rows(box, gate, "no-row")
    box.run_git("mv", OLD, MOVED)
    branch.edit(MOVED, make(13))
    code, out = branch.run("rebaseline", "--file", MOVED, "--reason", "x")
    assert code == 1, out
    assert metric in out
    branch.edit(MOVED, make(11))
    code, out = branch.run("rebaseline", "--file", MOVED, "--reason", "x")
    assert code == 0, out
    rows: dict[str, object] = json.loads((box.root / _baseline(gate)).read_text())
    assert OLD not in rows
    code, out = branch.run("check")
    assert code == 0, out


def test_reconcile_refuses_a_worsened_renamed_base_file(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    make, metric = SHAPES["oo"]
    branch = Branch(box, capsys, "oo")
    branch.start({OLD: make(12)})
    _spoil_base_rows(box, "oo", "no-row")
    box.run_git("mv", OLD, MOVED)
    branch.edit(MOVED, make(13))
    code, out = branch.run("reconcile")
    assert code == 1, out
    assert f"{MOVED}: {metric}" in out


@gates
def test_an_exact_key_wins_over_a_dot_key(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    make, metric = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({OLD: make(12)})
    path = box.root / _baseline(gate)
    rows: dict[str, dict[str, float]] = json.loads(path.read_text())
    rows[f"./{OLD}"] = {**rows[OLD], metric: rows[OLD][metric] - 5}
    box.write(_baseline(gate), json.dumps(rows) + "\n")
    _commit_main(box, "main: two keys for one file")
    code, out = _checked(branch, OLD, make(11))
    assert code == 0, out


@gates
@pytest.mark.parametrize(
    ("verb", "why"), [("relax", "--justify"), ("rebaseline", "--reason")]
)
def test_a_git_failure_stops_a_scoped_waiver(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    gate: str,
    verb: str,
    why: str,
) -> None:
    make, _ = SHAPES[gate]
    branch = Branch(box, capsys, gate)
    branch.start({OLD: make(12)})
    _spoil_base_rows(box, gate, "no-row")
    base = box.run_git("rev-parse", "HEAD").strip()
    hook = box.write(
        ".git/hooks/post-checkout", "#!/bin/sh\necho hook-says-no >&2\nexit 1\n"
    )
    hook.chmod(0o755)
    box.write(OLD, make(13))
    capsys.readouterr()
    code = main([gate, verb, "pkg", "--file", OLD, why, "x"])
    said = "".join(capsys.readouterr())
    assert code != 0, said
    assert f"cannot read {OLD} at the base commit {base}" in said
    assert "hook-says-no" in said
