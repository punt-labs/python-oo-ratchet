"""A baseline written by an older version lacks a metric the gate now scores."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

MODULE = "pkg/mission_file.py"
FUTURE = "from __future__ import annotations\n\n\n"


def _branches(name: str, count: int) -> str:
    tests = "".join(f"    if a == {n}:\n        return {n}\n" for n in range(count))
    return f"def {name}(a: int) -> int:\n{tests}    return -1\n\n\n"


def _module(first: int = 8, extra: str = "") -> str:
    """Return a module over the complexity-excess target (4 + 4 at first=8)."""
    return FUTURE + _branches("first", first) + _branches("second", 8) + extra


HARMLESS = "def harmless() -> int:\n    return 1\n"


class OldBaseline:
    """A repo whose committed baseline lacks one metric of every row."""

    _box: GitSandbox
    _capsys: pytest.CaptureFixture[str]
    _gate: str

    def __new__(
        cls,
        box: GitSandbox,
        capsys: pytest.CaptureFixture[str],
        gate: str,
    ) -> Self:
        self = super().__new__(cls)
        self._box, self._capsys, self._gate = box, capsys, gate
        return self

    def commit(self, metric: str, files: dict[str, str]) -> None:
        """Commit ``files`` and their baseline, ``metric`` removed from each row."""
        for path, text in files.items():
            self._box.write(path, text)
        self._box.commit("source")
        assert self.run("update", "pkg")[0] == 0
        baseline = self.baseline
        rows = json.loads(baseline.read_text())
        for row in rows.values():
            row.pop(metric, None)
        baseline.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n")
        self._box.commit("baseline of an older version")
        self._box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")

    @property
    def baseline(self) -> Path:
        """Return the gate's in-tree baseline."""
        name = f"{self._gate}-baseline.json"
        return self._box.root / ".punt-labs" / "oo-ratchet" / name

    def row(self, path: str) -> dict[str, float]:
        """Return the in-tree row of ``path``."""
        rows: dict[str, dict[str, float]] = json.loads(self.baseline.read_text())
        return rows[path]

    def last_audit(self) -> dict[str, object]:
        """Return the newest record of the gate's audit log."""
        log = self.baseline.with_name(f"{self._gate}-audit.jsonl")
        record: dict[str, object] = json.loads(log.read_text().splitlines()[-1])
        return record

    def run(self, verb: str, *args: str) -> tuple[int, str]:
        """Run one gate verb; return its exit code and report."""
        self._capsys.readouterr()
        code = main([self._gate, verb, *args])
        return code, self._capsys.readouterr().out


@pytest.fixture
def old(
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> OldBaseline:
    monkeypatch.chdir(git_sandbox.root)
    repo = OldBaseline(git_sandbox, capsys, "oo")
    repo.commit(
        "complexity_excess",
        {"pkg/__init__.py": FUTURE, MODULE: _module()},
    )
    return repo


def _edit(box: GitSandbox, text: str, path: str = MODULE) -> None:
    box.write(path, text)


def test_check_does_not_call_an_unmoved_metric_regressed(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(extra=HARMLESS))
    _, out = old.run("check", "pkg")
    assert "REGRESSED" not in out


def test_update_records_an_unmoved_metric(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(extra=HARMLESS))
    assert old.run("update", "pkg")[0] == 0
    assert old.row(MODULE)["complexity_excess"] == 8.0


def test_an_unmoved_metric_is_not_an_improvement(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(extra=HARMLESS))
    old.run("update", "pkg")
    code, out = old.run("check", "pkg")
    assert (code, "no metric improved" in out, "REGRESSED" in out) == (1, True, False)


def test_a_worse_metric_than_the_base_tree_is_regressed(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(first=9))
    code, out = old.run("check", "pkg")
    assert code == 1
    assert "pkg/mission_file.py: complexity_excess" in out


def test_update_refuses_a_metric_worse_than_the_base_tree(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(first=9))
    code, out = old.run("update", "pkg")
    assert code == 1
    assert "complexity_excess regressed" in out


def test_a_better_metric_than_the_base_tree_is_an_improvement(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(first=7))
    assert old.run("update", "pkg")[0] == 0
    code, out = old.run("check", "pkg")
    assert code == 0, out
    assert "IMPROVED" in out


def test_a_renamed_file_is_compared_with_its_base_version(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    git_sandbox.run_git("mv", MODULE, "pkg/moved.py")
    assert old.run("update", "pkg")[0] == 0
    _, out = old.run("check", "pkg")
    assert "REGRESSED" not in out


def test_relax_waives_a_metric_worse_than_the_base_tree(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(first=9))
    code, out = old.run("relax", "--file", MODULE, "--justify", "needed", "pkg")
    assert code == 0, out
    code, out = old.run("check", "pkg")
    assert code == 0, out


def test_a_named_bless_accepts_an_unmoved_metric(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, _module(extra=HARMLESS))
    code, out = old.run("rebaseline", "--file", MODULE, "--reason", "upgrade", "pkg")
    assert code == 0, out


def test_a_bless_of_an_unmoved_metric_waives_no_later_worsening(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    other = "pkg/other.py"
    old.commit("complexity_excess", {other: _module()})
    _edit(git_sandbox, _module(extra=HARMLESS))
    blessed = old.run("rebaseline", "--file", MODULE, "--reason", "upgrade", "pkg")
    assert blessed[0] == 0, blessed[1]
    waived = old.last_audit()["deltas"]

    _edit(git_sandbox, _module(extra=_branches("third", 8)))
    _edit(git_sandbox, _module(first=7), other)
    assert old.run("rebaseline", "--reason", "reset", "pkg")[0] == 0
    code, out = old.run("check", "pkg")

    assert code == 1, out
    assert f"{MODULE}: complexity_excess" in out
    assert waived == {}


def test_an_unparseable_base_file_fails_closed(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    _edit(git_sandbox, "def broken(:\n")
    git_sandbox.commit("broken")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    _edit(git_sandbox, _module())
    code, out = old.run("check", "pkg")
    assert code == 2, out


HUB = "pkg/hub.py"


def _hub(count: int, extra: str = "") -> str:
    """Return a module over the efferent-coupling target."""
    imports = "".join(f"from pkg import m{n}\n" for n in range(count))
    names = ", ".join(f"m{n}" for n in range(count))
    return f"{FUTURE}{imports}\nUSED = ({names},)\n{extra}"


@pytest.fixture
def old_coupling(
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> OldBaseline:
    monkeypatch.chdir(git_sandbox.root)
    repo = OldBaseline(git_sandbox, capsys, "coupling")
    leaves = {f"pkg/m{n}.py": FUTURE for n in range(14)}
    repo.commit(
        "efferent_coupling",
        {"pkg/__init__.py": FUTURE, **leaves, HUB: _hub(12)},
    )
    return repo


SPLIT = "pkg/split.py"


def _split_class(extra: str = "") -> str:
    """Return a module whose one class holds two unrelated field groups (LCOM 0.5)."""
    return (
        f"{FUTURE}class Split:\n"
        "    def a(self) -> int:\n        return self._a\n\n"
        "    def a2(self) -> int:\n        return self._a\n\n"
        "    def b(self) -> int:\n        return self._b\n\n"
        f"    def b2(self) -> int:\n        return self._b\n{extra}"
    )


@pytest.fixture
def old_cohesion(
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> OldBaseline:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write(
        "pyproject.toml",
        '[tool.oo-ratchet.coupling.caps."pkg/split.py"]\nmax_lcom = 0.1\n',
    )
    repo = OldBaseline(git_sandbox, capsys, "coupling")
    repo.commit("max_lcom", {"pkg/__init__.py": FUTURE, SPLIT: _split_class()})
    return repo


@pytest.mark.parametrize("verb", ["check", "update"])
def test_an_unmoved_cohesion_score_is_not_regressed(
    old_cohesion: OldBaseline, git_sandbox: GitSandbox, verb: str
) -> None:
    _edit(git_sandbox, _split_class(extra="\n\nSIZE = 1\n"), SPLIT)
    code, out = old_cohesion.run(verb, "pkg")
    assert code == 0, out


@pytest.mark.parametrize("verb", ["check", "update"])
def test_a_cohesion_score_worse_than_the_base_tree_is_refused(
    old_cohesion: OldBaseline, git_sandbox: GitSandbox, verb: str
) -> None:
    third = (
        "\n    def c(self) -> int:\n        return self._c\n\n"
        "    def c2(self) -> int:\n        return self._c\n"
    )
    _edit(git_sandbox, _split_class(extra=third), SPLIT)
    code, out = old_cohesion.run(verb, "pkg")
    assert code == 1, out
    assert "max_lcom" in out


@pytest.mark.parametrize("verb", ["check", "update"])
def test_coupling_does_not_call_an_unmoved_metric_regressed(
    old_coupling: OldBaseline, git_sandbox: GitSandbox, verb: str
) -> None:
    _edit(git_sandbox, _hub(12, extra="\nSIZE = 1\n"), HUB)
    code, out = old_coupling.run(verb, "pkg")
    assert code == 0, out


@pytest.mark.parametrize("verb", ["check", "update"])
def test_coupling_refuses_a_metric_worse_than_the_base_tree(
    old_coupling: OldBaseline, git_sandbox: GitSandbox, verb: str
) -> None:
    _edit(git_sandbox, _hub(13), HUB)
    code, out = old_coupling.run(verb, "pkg")
    assert code == 1
    assert "efferent_coupling" in out
