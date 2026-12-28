"""PL-2744: the base tree is compared only through the selection it made itself.

A file has a base-tree score only when a valid scan of the source selection at
the base commit yields one. Otherwise it is new, whatever its history.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from tests.feature_branch import FUTURE, SHAPES

if TYPE_CHECKING:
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
        path_ = box.root / ".punt-labs" / "oo-ratchet" / f"{gate}-baseline.json"
        rows: dict[str, object] = json.loads(path_.read_text())
        del rows[drop]
        path_.write_text(json.dumps(rows) + "\n")
    box.commit("main")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    box.run_git("checkout", "-q", "-b", "feature")


def _gate(
    capsys: pytest.CaptureFixture[str], gate: str, verb: str, *options: str
) -> tuple[int, str]:
    capsys.readouterr()
    code = main([gate, verb, *options])
    return code, "".join(capsys.readouterr())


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
