"""PL-2744: the base tree is compared only through the selection it made itself.

A file has a base-tree score only when a valid scan of the source selection at
the base commit yields one. Otherwise it is new, whatever its history.
"""

from __future__ import annotations

import ast
import json
import tempfile
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from tests.feature_branch import FUTURE, SHAPES

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

gates = pytest.mark.parametrize("gate", ["coupling", "oo"])


@pytest.fixture(autouse=True)
def _writes_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests write baselines; CI sets the variable that refuses writes."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


@pytest.fixture
def box(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> GitSandbox:
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox


def _module(gate: str, count: int) -> str:
    make, _ = SHAPES[gate]
    return make(count).replace("from pkg", "from ns")


def _configure(box: GitSandbox, *roots: str) -> None:
    listed = ", ".join(f'"{root}"' for root in roots)
    box.write(
        "pyproject.toml",
        '[project]\nname = "x"\nversion = "0"\n\n'
        f'[tool.oo-ratchet]\nnamespace = "ns"\nroots = [{listed}]\n',
    )


def _main_branch(
    box: GitSandbox, gate: str, files: dict[str, str], *, drop: str = ""
) -> None:
    """Commit ``files`` and their baseline on main; leave the work on a branch."""
    for path, text in files.items():
        box.write(path, text)
    box.run_git("add", "-A")
    assert main([gate, "update"]) == 0
    if drop:
        _drop_row(box, gate, drop)
    box.commit("main")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")


def _gate(
    capsys: pytest.CaptureFixture[str], gate: str, verb: str, *options: str
) -> tuple[int, str]:
    capsys.readouterr()
    code = main([gate, verb, *options])
    return code, "".join(capsys.readouterr())


def _drop_row(box: GitSandbox, gate: str, path: str) -> None:
    """Remove the row of ``path``, if there is one, from the baseline."""
    baseline = box.root / ".punt-labs" / "oo-ratchet" / f"{gate}-baseline.json"
    rows: dict[str, object] = json.loads(baseline.read_text())
    rows.pop(path, None)
    baseline.write_text(json.dumps(rows) + "\n")


def _leaves(root: str) -> dict[str, str]:
    return {f"{root}/m{n}.py": FUTURE for n in range(14)}


@gates
@pytest.mark.parametrize("count", [8, 12], ids=["at-target", "over-target"])
@pytest.mark.parametrize("inits", [False, True], ids=["plain", "both-init"])
def test_a_module_from_a_folder_that_is_no_root_is_new(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    gate: str,
    count: int,
    *,
    inits: bool,
) -> None:
    _configure(box, "src/ns")
    files = {
        **_leaves("src/ns"),
        "src/ns/z.py": _module(gate, 12),
        "tests/ns/kept.py": _module(gate, count),
    }
    if inits:
        files |= {"src/ns/__init__.py": FUTURE, "tests/ns/__init__.py": FUTURE}
    _main_branch(box, gate, files)
    box.run_git("mv", "tests/ns/kept.py", "src/ns/kept.py")
    box.write("src/ns/z.py", _module(gate, 11))
    box.write("src/ns/kept.py", _module(gate, count + 1))
    box.run_git("add", "-A")
    _gate(capsys, gate, "update")
    code, out = _gate(capsys, gate, "check")
    assert code == (1 if gate == "oo" and count == 12 else 0), out
    assert "NEW" in out
    assert "REGRESSED" not in out


@gates
def test_a_moved_configured_root_is_compared_with_its_base_scores(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    _configure(box, "src/ns")
    old, new = "src/ns/kept.py", "lib/ns/kept.py"
    files = {**_leaves("src/ns"), old: _module(gate, 12)}
    _main_branch(box, gate, files, drop=old)
    (box.root / "lib").mkdir()
    box.run_git("mv", "src/ns", "lib/ns")
    _configure(box, "lib/ns")
    box.write(new, _module(gate, 13))
    box.run_git("add", "-A")
    _gate(capsys, gate, "update")
    code, out = _gate(capsys, gate, "check")
    assert code == 1, out
    assert f"{new}: {SHAPES[gate][1]}" in out
    assert "REGRESSED" in out


def _assert_new(
    capsys: pytest.CaptureFixture[str], gate: str, count: int, *source: str
) -> None:
    """``update`` and ``check`` judge the module of ``count`` as a new file."""
    _gate(capsys, gate, "update", *source)
    code, out = _gate(capsys, gate, "check", *source)
    assert code == (1 if gate == "oo" and count >= 10 else 0), out
    assert "NEW" in out
    assert "REGRESSED" not in out
    assert "failed unexpectedly" not in out


@gates
@pytest.mark.parametrize("count", [8, 12], ids=["at-target", "over-target"])
def test_a_base_root_with_no_module_gives_no_scores(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, count: int
) -> None:
    box.write("src/ns/py.typed", "")
    box.write("tools/kept.py", _module(gate, count))
    box.write("pkg/__init__.py", FUTURE)
    box.run_git("add", "-A")
    assert main([gate, "update", "pkg"]) == 0
    box.commit("main")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")
    _configure(box, "src/ns")
    box.run_git("mv", "tools/kept.py", "src/ns/kept.py")
    box.run_git("add", "-A")
    _assert_new(capsys, gate, count)


@gates
def test_a_base_selection_with_a_duplicate_module_gives_no_scores(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str
) -> None:
    kept = "lib/ns/kept.py"
    _configure(box, "lib/ns", "pkg/ns")
    for path, text in {
        **_leaves("lib/ns"),
        "pkg/ns/other.py": FUTURE,
        kept: _module(gate, 12),
    }.items():
        box.write(path, text)
    box.run_git("add", "-A")
    assert main([gate, "update"]) == 0
    _drop_row(box, gate, kept)
    box.write("pkg/ns/m0.py", FUTURE)
    box.commit("main: m0 in both roots")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")
    box.run_git("rm", "-q", "pkg/ns/m0.py")
    box.write(kept, _module(gate, 13))
    box.run_git("add", "-A")
    _assert_new(capsys, gate, 13)


@gates
@pytest.mark.parametrize("was", ["link-outside", "link-inside", "directory"])
def test_a_path_that_held_no_module_at_the_base_is_new(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, was: str
) -> None:
    kept = "pkg/kept.py"
    make, _ = SHAPES[gate]
    files = {**_leaves("pkg"), "pkg/__init__.py": FUTURE}
    files |= {"pkg/real.py": make(12), "tools/real.py": make(12)}
    for path, text in files.items():
        box.write(path, text)
    box.run_git("add", "-A")
    assert main([gate, "update", "pkg"]) == 0
    link = box.root / kept
    if was == "directory":
        box.write(f"{kept}/note.txt", "not a module\n")
    else:
        link.symlink_to("real.py" if was == "link-inside" else "../tools/real.py")
    _drop_row(box, gate, kept)
    box.commit("main: kept.py is no module")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")
    box.run_git("rm", "-rq", kept)
    box.write(kept, make(13))
    box.run_git("add", "-A")
    _assert_new(capsys, gate, 13, "pkg")


TOO_DEEP = 1_000_000


def _expression(terms: int) -> str:
    return "X = " + "+".join(["1"] * terms) + "\n"


def _interpreter_builds(terms: int) -> bool:
    """Return whether the running interpreter can build that expression's tree.

    The limit differs between Python builds and with the stack size.
    """
    try:
        ast.parse(_expression(terms))
    except RecursionError:
        return False
    return True


too_deep = pytest.param(
    TOO_DEEP,
    marks=pytest.mark.skipif(
        _interpreter_builds(TOO_DEEP),
        reason="this interpreter builds the tree, so the file can be scored",
    ),
)
deep = pytest.mark.parametrize("terms", [5_000, too_deep], ids=["parses", "too-deep"])


def _deep(gate: str, terms: int) -> str:
    """Return a module with one expression of ``terms`` terms."""
    make, _ = SHAPES[gate]
    return make(12) + _expression(terms)


def _base_holds(box: GitSandbox, gate: str, path: str, text: str) -> None:
    """Commit main with a row for no ``pkg/kept.py`` and ``text`` at ``path``."""
    make, _ = SHAPES[gate]
    for name, module in {**_leaves("pkg"), "pkg/__init__.py": FUTURE}.items():
        box.write(name, module)
    box.write("pkg/kept.py", make(12))
    box.run_git("add", "-A")
    assert main([gate, "update", "pkg"]) == 0
    _drop_row(box, gate, "pkg/kept.py")
    box.write(path, text)
    box.commit("main: a deep expression")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")


@gates
@deep
def test_a_base_file_too_deep_to_score_is_new(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, terms: int
) -> None:
    make, _ = SHAPES[gate]
    _base_holds(box, gate, "pkg/kept.py", _deep(gate, terms))
    box.write("pkg/kept.py", make(13))
    box.run_git("add", "-A")
    if terms > 10_000:
        _assert_new(capsys, gate, 13, "pkg")
    else:  # it can be scored, so the worse file is a regression
        code, out = _gate(capsys, gate, "check", "pkg")
        assert code == 1, out
        assert "REGRESSED" in out


@gates
@deep
def test_a_base_file_too_deep_to_score_does_not_hide_the_others(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, terms: int
) -> None:
    make, metric = SHAPES[gate]
    _base_holds(box, gate, "pkg/gen.py", _deep(gate, terms))
    box.write("pkg/gen.py", make(8))
    box.write("pkg/kept.py", make(13))
    box.run_git("add", "-A")
    code, out = _gate(capsys, gate, "check", "pkg")
    assert code == 1, out
    assert f"pkg/kept.py: {metric}" in out
    assert "REGRESSED" in out
    assert "failed unexpectedly" not in out


@gates
@pytest.mark.parametrize("at_base", ["bad-toml", "roots-match-nothing"])
def test_an_invalid_base_selection_is_named_in_one_warning(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, at_base: str
) -> None:
    kept = "src/ns/kept.py"
    _configure(box, "src/ns")
    for path, text in {**_leaves("src/ns"), kept: _module(gate, 12)}.items():
        box.write(path, text)
    box.run_git("add", "-A")
    assert main([gate, "update"]) == 0
    _drop_row(box, gate, kept)
    if at_base == "bad-toml":
        box.write("pyproject.toml", "[tool.oo-ratchet\n")
    else:
        _configure(box, "nowhere/ns")
    base = box.commit("main: settings that select nothing")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")
    _configure(box, "src/ns")
    box.write(kept, _module(gate, 13))
    box.run_git("add", "-A")
    _gate(capsys, gate, "update")
    code, out = _gate(capsys, gate, "check")
    assert code == (1 if gate == "oo" else 0), out
    assert "NEW" in out
    warning = f"no scores from the base commit {base.strip()}"
    assert out.count(warning) == 1, out
    assert "files without a base row are judged as new" in out


def _assert_judged_new_with_a_warning(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], gate: str, why: str
) -> None:
    """Restore good settings on a branch, worsen ``kept``, and read ``check``."""
    base = box.commit("main: settings that select nothing valid")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")
    for path, text in _leaves("src/ns").items():
        box.write(path, text)
    _configure(box, "src/ns")
    box.write("src/ns/kept.py", _module(gate, 13))
    box.run_git("add", "-A")
    _gate(capsys, gate, "update")
    code, out = _gate(capsys, gate, "check")
    assert code == (1 if gate == "oo" else 0), out
    assert "NEW" in out
    assert "REGRESSED" not in out
    assert out.count(f"no scores from the base commit {base.strip()}") == 1, out
    assert why in out


def _baselined(box: GitSandbox, gate: str) -> None:
    """Write good settings and ``kept``, record them, and drop the row of kept."""
    _configure(box, "src/ns")
    for path, text in {
        **_leaves("src/ns"),
        "src/ns/kept.py": _module(gate, 12),
    }.items():
        box.write(path, text)
    box.run_git("add", "-A")
    assert main([gate, "update"]) == 0
    _drop_row(box, gate, "src/ns/kept.py")


def _outside_package(tmp_path: Path, gate: str) -> Path:
    """Return a namespace directory outside the repository, holding ``kept``."""
    package = tmp_path / "outside" / "ns"
    package.mkdir(parents=True)
    (package / "kept.py").write_text(_module(gate, 12))
    return package


@gates
def test_a_base_root_that_climbs_out_of_the_checkout_is_invalid(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    gate: str,
) -> None:
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    _outside_package(elsewhere, gate)
    scratch = elsewhere / "scratch"
    scratch.mkdir()
    # the checkout is <scratch>/oo-scratch-*/<repository>
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    _baselined(box, gate)
    _configure(box, "../../../outside/ns")
    _assert_judged_new_with_a_warning(box, capsys, gate, "escapes checkout")


@gates
def test_a_base_root_linked_out_of_the_checkout_is_invalid(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    tmp_path_factory: pytest.TempPathFactory,
    gate: str,
) -> None:
    package = _outside_package(tmp_path_factory.mktemp("elsewhere"), gate)
    (package / "kept.py").rename(package / "other.py")
    _baselined(box, gate)
    (box.root / "linked").mkdir()
    (box.root / "linked" / "ns").symlink_to(package)
    _configure(box, "src/ns", "linked/ns")
    box.run_git("add", "-A")
    _assert_judged_new_with_a_warning(box, capsys, gate, "escapes checkout")


@gates
@pytest.mark.parametrize(
    "declared", ['roots = ["src/ns"]', 'namespace = "ns"'], ids=["roots", "namespace"]
)
def test_an_incomplete_base_declaration_is_invalid(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    gate: str,
    declared: str,
) -> None:
    _baselined(box, gate)
    box.write("pyproject.toml", f"[tool.oo-ratchet]\n{declared}\n")
    _assert_judged_new_with_a_warning(
        box, capsys, gate, "needs both roots and namespace"
    )


@gates
def test_a_row_is_not_completed_from_files_outside_the_checkout(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    tmp_path_factory: pytest.TempPathFactory,
    gate: str,
) -> None:
    make, metric = SHAPES[gate]
    modules = {**_leaves("pkg"), "pkg/__init__.py": FUTURE}
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "pkg"
    elsewhere.mkdir()
    for path, text in {**modules, "pkg/kept.py": make(13)}.items():
        (elsewhere.parent / path).write_text(text)
    for path, text in {**modules, "pkg/kept.py": make(12)}.items():
        box.write(path, text)
    box.run_git("add", "-A")
    assert main([gate, "update", "pkg"]) == 0
    baseline = box.root / ".punt-labs" / "oo-ratchet" / f"{gate}-baseline.json"
    rows: dict[str, dict[str, float]] = json.loads(baseline.read_text())
    del rows["pkg/kept.py"][metric]
    baseline.write_text(json.dumps(rows) + "\n")
    box.run_git("rm", "-rqf", "pkg")
    (box.root / "pkg").symlink_to(elsewhere)
    box.run_git("add", "-A")
    box.commit("main: pkg is a link out of the repository")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")
    (box.root / "pkg").unlink()
    for path, text in {**modules, "pkg/kept.py": make(12)}.items():
        box.write(path, text)
    box.run_git("add", "-A")
    _, out = _gate(capsys, gate, "check", "pkg")
    # the file outside is worse, so reading it would show an improvement
    assert "IMPROVED" not in out, out
    assert "failed unexpectedly" not in out, out
