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


@pytest.fixture(autouse=True)
def _writes_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests write baselines; CI sets the variable that refuses writes."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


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

    def commit(self, metric: str, files: dict[str, str], source: str = "pkg") -> None:
        """Commit ``files`` and their baseline, ``metric`` removed from each row."""
        for path, text in files.items():
            self._box.write(path, text)
        self._box.commit("source")
        assert self.run("update", source)[0] == 0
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


@pytest.mark.parametrize("verb", ["check", "update"])
def test_a_renamed_source_directory_is_compared_with_its_base(
    old: OldBaseline, git_sandbox: GitSandbox, verb: str
) -> None:
    git_sandbox.run_git("mv", "pkg", "lib")
    _, out = old.run(verb, "lib")
    assert "REGRESSED" not in out
    assert "complexity_excess regressed" not in out


def test_a_file_moved_into_the_source_is_compared_with_its_old_path(
    old: OldBaseline, git_sandbox: GitSandbox
) -> None:
    moved = "other/moved.py"
    files = {"other/__init__.py": FUTURE, moved: _module()}
    old.commit("complexity_excess", files, source=".")
    git_sandbox.run_git("mv", moved, "pkg/moved.py")
    assert old.run("update", "pkg")[0] == 0
    assert old.row("pkg/moved.py")["complexity_excess"] == 8.0
    assert "REGRESSED" not in old.run("check", "pkg")[1]


@pytest.fixture
def absent(old: OldBaseline, git_sandbox: GitSandbox) -> OldBaseline:
    """The baseline keeps a row for a file the base tree does not have."""
    git_sandbox.run_git("rm", "-q", MODULE)
    git_sandbox.commit("file gone, row stays")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    git_sandbox.write(MODULE, _module(first=9))
    git_sandbox.run_git("add", "-A")
    return old


@pytest.mark.parametrize(
    "args",
    [
        ("check", "pkg"),
        ("update", "pkg"),
        ("reconcile", "pkg"),
        ("relax", "--file", MODULE, "--justify", "x", "pkg"),
        ("rebaseline", "--file", MODULE, "--reason", "x", "pkg"),
    ],
)
def test_each_verb_says_the_file_is_not_in_the_base_tree(
    absent: OldBaseline, args: tuple[str, ...]
) -> None:
    code, out = absent.run(args[0], *args[1:])
    assert code == 1, out
    assert "not in the base tree" in out
    assert "regressed" not in out.lower().replace("regression detected", "")
    assert "oo relax" not in out


@pytest.mark.parametrize(
    "args",
    [
        ("relax", "--file", MODULE, "--justify", "x", "pkg"),
        ("rebaseline", "--file", MODULE, "--reason", "x", "pkg"),
    ],
)
def test_with_no_base_a_row_that_lacks_a_metric_is_refused_by_that_cause(
    old: OldBaseline, git_sandbox: GitSandbox, args: tuple[str, ...]
) -> None:
    git_sandbox.run_git("update-ref", "-d", "refs/remotes/origin/main")
    _edit(git_sandbox, _module(first=9))
    code, out = old.run(args[0], *args[1:])
    assert code == 1, out
    assert "lacks complexity_excess and no base commit resolves" in out


OTHER = "pkg/other.py"


@pytest.mark.parametrize("broken", [b"X = '\xe9'\n", b"def broken(:\n"])
def test_another_files_problem_at_the_base_does_not_stop_the_run(
    old: OldBaseline, git_sandbox: GitSandbox, broken: bytes
) -> None:
    (git_sandbox.root / OTHER).write_bytes(broken)
    git_sandbox.commit("a file the base cannot read")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    git_sandbox.write(OTHER, FUTURE)
    _edit(git_sandbox, _module(extra=HARMLESS))
    code, out = old.run("update", "pkg")
    assert code == 0, out


@pytest.mark.usefixtures("old")
def test_an_undecodable_base_file_is_named_by_repository_path_and_commit(
    git_sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    (git_sandbox.root / MODULE).write_bytes(b"X = '\xe9'\n")
    base = git_sandbox.commit("latin-1")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    _edit(git_sandbox, _module())
    capsys.readouterr()
    code = main(["oo", "check", "pkg"])
    said = "".join(capsys.readouterr())
    assert code == 2, said
    assert f"{MODULE} could not be read or parsed at the base commit {base}" in said
    assert "oo-scratch" not in said


@pytest.mark.usefixtures("old")
def test_a_failed_checkout_says_what_git_said_and_why_it_was_wanted(
    git_sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    hook = git_sandbox.write(
        ".git/hooks/post-checkout", "#!/bin/sh\necho hook-says-no >&2\nexit 1\n"
    )
    hook.chmod(0o755)
    _edit(git_sandbox, _module(extra=HARMLESS))
    capsys.readouterr()
    code = main(["oo", "check", "pkg"])
    said = "".join(capsys.readouterr())
    assert code != 0
    assert "hook-says-no" in said
    assert "to score files as they stood there" in said


@pytest.mark.parametrize(("first", "expected"), [(9, 1), (7, 0)])
def test_an_emptied_base_row_is_judged_against_the_base_code(
    old: OldBaseline, git_sandbox: GitSandbox, first: int, expected: int
) -> None:
    old.baseline.write_text(json.dumps({MODULE: {}, "pkg/__init__.py": {}}))
    git_sandbox.commit("emptied rows")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    _edit(git_sandbox, _module(first=first))
    old.run("update", "pkg")
    code, out = old.run("check", "pkg")
    assert code == expected, out


@pytest.mark.usefixtures("old")
def test_a_directory_named_like_a_module_at_the_base_does_not_stop_the_run(
    git_sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    git_sandbox.write("pkg/thing.py/data.txt", "not source\n")
    git_sandbox.commit("a directory named like a module")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    git_sandbox.run_git("rm", "-q", "-r", "pkg/thing.py")
    _edit(git_sandbox, _module(extra=HARMLESS))
    capsys.readouterr()
    code = main(["oo", "update", "pkg"])
    said = "".join(capsys.readouterr())
    assert code == 0, said
    assert "oo-scratch" not in said


@pytest.mark.parametrize(
    ("gate", "path", "within", "over", "metric"),
    [
        ("oo", MODULE, _module(first=4), _module(first=9), "complexity_excess"),
        ("coupling", HUB, _hub(3), _hub(12), "efferent_coupling"),
    ],
)
def test_no_waiver_covers_a_metric_the_base_tree_cannot_give(
    request: pytest.FixtureRequest,
    git_sandbox: GitSandbox,
    gate: str,
    path: str,
    within: str,
    over: str,
    metric: str,
) -> None:
    name = "old" if gate == "oo" else "old_coupling"
    repo: OldBaseline = request.getfixturevalue(name)
    git_sandbox.run_git("rm", "-q", path)
    git_sandbox.commit("file gone, row stays")
    git_sandbox.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    for text, verb in (
        (within, ("update", "pkg")),
        (over, ("relax", "--file", path, "--justify", "needed", "pkg")),
    ):
        git_sandbox.write(path, text)
        git_sandbox.run_git("add", "-A")
        code, out = repo.run(verb[0], *verb[1:])
        assert code == 0, out

    code, out = repo.run("check", "pkg")

    assert code == 1, out
    assert "not in base" in out
    assert f"{path}: {metric}" in out
