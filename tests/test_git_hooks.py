"""Run gates from real ``pre-commit`` hooks: the commit keeps the staged files.

Git hands a hook variables that point at the index being committed. A gate that
checks a base commit out in a scratch directory must not hand them on.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Self

import pytest

from oo_ratchet.__main__ import main
from tests.conftest import GitSandbox
from tests.programs import program

pytestmark = pytest.mark.slow


@pytest.fixture(autouse=True)
def _writes_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests write baselines; CI sets the variable that refuses writes."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


_HEADER = "from __future__ import annotations\n\n\n"
_STAGED = ["pkg/extra.py", "pkg/m.py"]
_BASELINE = ".punt-labs/oo-ratchet/oo-baseline.json"


def _branches(name: str, count: int) -> str:
    tests = "".join(f"    if a == {n}:\n        return {n}\n" for n in range(count))
    return f"def {name}(a: int) -> int:\n{tests}    return -1\n\n\n"


def _module(first: int) -> str:
    return _HEADER + _branches("first", first) + _branches("second", 8)


class Hooked:
    """A repository with an old baseline, committed from a main or linked checkout."""

    _main: GitSandbox
    _work: Path

    def __new__(cls, box: GitSandbox, layout: str) -> Self:
        self = super().__new__(cls)
        self._main = box
        self._work = box.root
        self._seed()
        if layout == "linked":
            self.link()
        return self

    def link(self) -> None:
        """Move the work to a linked worktree of the repository."""
        self._work = self._main.root.parent / "linked"
        self._main.run_git("worktree", "add", "-q", "-b", "feat", str(self._work))

    @property
    def work(self) -> Path:
        return self._work

    def _seed(self) -> None:
        self._main.write("pkg/__init__.py", _HEADER)
        self._main.write("pkg/m.py", _module(8))
        self._main.commit("source")

    def age_baseline(self, metric: str) -> None:
        """Commit a baseline written without ``metric``, as an older version's."""
        baseline = self._main.root / _BASELINE
        rows: dict[str, dict[str, float]] = json.loads(baseline.read_text())
        for row in rows.values():
            row.pop(metric, None)
        baseline.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n")

    def stage(self, first: int) -> None:
        (self._work / "pkg/m.py").write_text(_module(first))
        (self._work / "pkg/extra.py").write_text(_HEADER)
        self.git("add", "--", *_STAGED)

    def hook(self, *command: str) -> None:
        """Install ``oo-ratchet command`` as the repository's pre-commit hook."""
        path = self._main.root / ".git/hooks/pre-commit"
        path.parent.mkdir(exist_ok=True)
        run = " ".join(f"'{a}'" for a in (sys.executable, "-m", "oo_ratchet", *command))
        path.write_text(f"#!/bin/sh\nexec {run}\n")
        path.chmod(0o755)

    def commit(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [program("git"), "commit", "-q", "-m", "work"],
            cwd=self._work,
            capture_output=True,
            text=True,
            check=False,
        )

    def git(self, *args: str) -> list[str]:
        done = subprocess.run(
            [program("git"), *args],
            cwd=self._work,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.splitlines()


@pytest.fixture(params=["main", "linked"])
def layout(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def box(tmp_path: Path) -> GitSandbox:
    root = tmp_path / "repo"
    root.mkdir()
    return GitSandbox(root)


@pytest.fixture
def old(box: GitSandbox, layout: str, monkeypatch: pytest.MonkeyPatch) -> Hooked:
    """An old baseline at the base commit, so ``oo check`` scans a scratch tree."""
    hooked = Hooked(box, "main")
    monkeypatch.chdir(box.root)
    assert main(["oo", "update", "pkg"]) == 0
    hooked.age_baseline("complexity_excess")
    box.commit("old baseline")
    box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
    if layout == "linked":
        hooked.link()
    monkeypatch.chdir(hooked.work)
    return hooked


class TestOoCheckInAHook:
    def _stage_improvement(self, old: Hooked) -> None:
        old.stage(first=7)
        assert main(["oo", "update", "pkg"]) == 0
        old.git("add", "--", ".punt-labs/oo-ratchet")
        old.hook("oo", "check", "pkg")

    def test_the_commit_holds_the_staged_files(self, old: Hooked) -> None:
        self._stage_improvement(old)

        done = old.commit()

        assert done.returncode == 0, done.stdout + done.stderr
        committed = old.git("show", "--name-only", "--format=", "HEAD")
        assert set(_STAGED) <= set(committed)
        assert old.git("status", "--porcelain") == []

    def test_a_regression_is_refused_and_stays_staged(self, old: Hooked) -> None:
        old.stage(first=12)
        old.hook("oo", "check", "pkg")

        done = old.commit()

        assert done.returncode != 0
        # git sends a hook's stdout to stderr
        assert "REGRESSED" in done.stderr, done.stderr
        assert old.git("diff", "--cached", "--name-only") == _STAGED


class TestDesignCheckInAHook:
    def test_the_commit_holds_the_staged_files(
        self, box: GitSandbox, layout: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        hooked = Hooked(box, layout)
        monkeypatch.chdir(hooked.work)
        hooked.stage(first=7)
        hooked.hook("design", "check", "--base-ref", "HEAD", "pkg")

        done = hooked.commit()

        assert done.returncode == 0, done.stdout + done.stderr
        assert hooked.git("show", "--name-only", "--format=", "HEAD") == _STAGED
        assert hooked.git("status", "--porcelain") == []


_LAYERS = "[project]\nname = 'pkg'\nversion = '0'\n\n[tool.oo-ratchet.layers]\n"
_ENTRY = "entry = ['pkg', 'pkg.m', 'pkg.extra']\n"
_LOOSE = _LAYERS + "domain = ['pkg.core']\nadapters = ['pkg.app']\n" + _ENTRY
_TIGHT = _LAYERS + "domain = ['pkg.app']\nadapters = ['pkg.core']\n" + _ENTRY


class TestLayersCheckInAHook:
    """A tightened policy makes ``layers check`` scan the base in a scratch tree."""

    def test_the_commit_holds_the_staged_files(
        self, box: GitSandbox, layout: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        hooked = Hooked(box, "main")
        box.write("pkg/core.py", _HEADER + "LIMIT = 3\n")
        box.write("pkg/app.py", _HEADER + "from pkg.core import LIMIT\n\nTOP = LIMIT\n")
        box.write("pkg/extra.py", _HEADER)
        box.write("pyproject.toml", _LOOSE)
        monkeypatch.chdir(box.root)
        assert main(["layers", "update", "pkg"]) == 0
        box.commit("layers")
        box.run_git("update-ref", "refs/remotes/origin/main", "HEAD")
        if layout == "linked":
            hooked.link()
        monkeypatch.chdir(hooked.work)
        (hooked.work / "pyproject.toml").write_text(_TIGHT)
        (hooked.work / "pkg/extra.py").write_text(_HEADER + "MORE = 1\n")
        update = ["layers", "update", "pkg", "--allow-config-change", "--source", "t"]
        assert main(update) == 0
        hooked.git("add", "--", "pyproject.toml", "pkg/extra.py", ".punt-labs")
        staged = hooked.git("diff", "--cached", "--name-only")
        hooked.hook(
            "layers", "check", "--base-ref", "HEAD", "--allow-config-change", "pkg"
        )

        done = hooked.commit()

        assert done.returncode == 0, done.stdout + done.stderr
        assert hooked.git("show", "--name-only", "--format=", "HEAD") == staged
        assert {"pkg/extra.py", "pyproject.toml"} <= set(staged)
        assert hooked.git("status", "--porcelain") == []


class TestANestedRepositoryInAHook:
    """A hook's ``GIT_DIR`` names the outer repository, not the one nested in it."""

    def test_the_commit_is_refused(
        self, box: GitSandbox, layout: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        hooked = Hooked(box, layout)
        monkeypatch.chdir(hooked.work)
        vendor = hooked.work / "pkg/vendor"
        vendor.mkdir()
        (vendor / "v.py").write_text(_module(12))
        GitSandbox(vendor).commit("vendored")
        hooked.stage(first=7)
        hooked.hook("oo", "check", "pkg")

        done = hooked.commit()

        assert done.returncode != 0
        assert "nested repository" in done.stderr, done.stderr
        assert hooked.git("diff", "--cached", "--name-only") == _STAGED


class TestARunUnderGitsVariables:
    def test_git_dir_and_work_tree_still_name_the_repository(
        self,
        box: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        hooked = Hooked(box, "main")
        monkeypatch.chdir(box.root)
        hooked.stage(first=7)
        monkeypatch.setenv("GIT_DIR", str(box.root / ".git"))
        monkeypatch.setenv("GIT_WORK_TREE", str(box.root))
        monkeypatch.setenv("GIT_INDEX_FILE", str(box.root / ".git/index"))

        code = main(["design", "check", "--base-ref", "HEAD", "pkg"])

        assert code == 0, capsys.readouterr()
        assert box.run_git("diff", "--cached", "--name-only").split() == _STAGED
        assert box.run_git("worktree", "list").count("\n") == 1
