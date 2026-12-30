"""What a killed run leaves behind, and what the next run does about it."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Self

import pytest

from oo_ratchet.core.adapters.stopsignals import stop_signals
from tests.design.test_design_shadow import git, seed

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals and flock"),
]

# Runs the real command line, stopping in the scan of the base checkout.
_PAUSED = """
import pathlib, signal, sys, time
from oo_ratchet.__main__ import main
from oo_ratchet.design.enforcement import output

def pause(*_args, **_kwargs):
    pathlib.Path(sys.argv[1]).touch()
    time.sleep(120)

if sys.argv[2] == "nohup":
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
output._shadow_scan = pause
sys.exit(main(sys.argv[3:]))
"""


class _Runs:
    """Runs of ``design check`` on one repository, in their own temporary folder."""

    _repo: Path
    _scratch: Path
    _live: list[subprocess.Popen[str]]

    def __new__(cls, repo: Path, scratch: Path) -> Self:
        self = super().__new__(cls)
        self._repo, self._scratch, self._live = repo, scratch, []
        return self

    def left(self) -> list[Path]:
        """Return what is in the runs' temporary folder."""
        return sorted(self._scratch.iterdir())

    def worktrees(self) -> int:
        """Return how many work trees the repository has registered."""
        listing = git(self._repo, "worktree", "list", "--porcelain")
        return sum(line.startswith("worktree ") for line in listing.splitlines())

    def finish(self) -> subprocess.CompletedProcess[str]:
        """Run the command to its end."""
        return subprocess.run(
            [sys.executable, "-m", "oo_ratchet", *self._command()],
            cwd=self._repo,
            env=self._env(),
            capture_output=True,
            text=True,
            check=False,
        )

    def paused(self, how: str = "") -> subprocess.Popen[str]:
        """Start a run and return once it is scanning its base checkout."""
        flag = self._repo.parent / f"paused-{len(self._live)}"
        return self._start(["-c", _PAUSED, str(flag), how], flag)

    def started(self, flag: Path) -> subprocess.Popen[str]:
        """Start a run and return once ``flag`` exists."""
        return self._start(["-m", "oo_ratchet"], flag)

    def stop_all(self) -> None:
        """Kill every run still going."""
        for run in self._live:
            run.kill()
            run.communicate()

    def _start(self, program: list[str], flag: Path) -> subprocess.Popen[str]:
        run = subprocess.Popen(
            [sys.executable, *program, *self._command()],
            cwd=self._repo,
            env=self._env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self._live.append(run)
        deadline = time.monotonic() + 60
        while not flag.exists():
            assert run.poll() is None, run.communicate()
            assert time.monotonic() < deadline, f"the run never made {flag.name}"
            time.sleep(0.02)
        return run

    def _env(self) -> dict[str, str]:
        return {**os.environ, "TMPDIR": str(self._scratch)}

    @staticmethod
    def _command() -> list[str]:
        return ["design", "check", "pkg", "--base-ref", "base"]


@pytest.fixture
def runs(tmp_path: Path) -> Iterator[_Runs]:
    repo, scratch = tmp_path / "repo", tmp_path / "scratch"
    (repo / "pkg").mkdir(parents=True)
    scratch.mkdir()
    git(repo, "init", "-q", "-b", "main")
    seed(repo, {"model.py": "value = 1\n"})
    found = _Runs(repo, scratch)
    yield found
    found.stop_all()


@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_a_stopped_run_cleans_up_as_an_interrupted_one_does(
    runs: _Runs, name: str
) -> None:
    number = signal.Signals[name]
    run = runs.paused()
    assert runs.worktrees() == 2
    run.send_signal(number)
    _, err = run.communicate(timeout=60)
    assert run.returncode == 128 + number
    assert "Traceback" not in err
    assert runs.left() == []
    assert runs.worktrees() == 1


def test_a_run_stopped_while_git_makes_its_checkout_cleans_up(
    runs: _Runs, tmp_path: Path
) -> None:
    repo, started = tmp_path / "repo", tmp_path / "started"
    # A process git started for the checkout still writes after git is killed.
    late = f'touch "{started}"; sleep 1; mkdir -p "$PWD"; cat'
    git(repo, "config", "filter.late.smudge", late)
    (repo / ".git/info/attributes").write_text("*.py filter=late\n")
    run = runs.started(started)
    run.send_signal(signal.SIGTERM)
    _, err = run.communicate(timeout=60)
    assert run.returncode == 128 + signal.SIGTERM
    time.sleep(1.5)
    assert runs.left() == [], err
    assert runs.worktrees() == 1


def test_a_run_that_ignores_hangups_still_does(runs: _Runs) -> None:
    run = runs.paused("nohup")
    run.send_signal(signal.SIGHUP)
    run.send_signal(signal.SIGTERM)
    run.communicate(timeout=60)
    assert run.returncode == 128 + signal.SIGTERM


@pytest.mark.parametrize("locked", [False, True], ids=["plain", "locked"])
def test_the_next_run_removes_what_a_killed_run_left(
    runs: _Runs, tmp_path: Path, *, locked: bool
) -> None:
    run = runs.paused()
    run.kill()
    run.communicate()
    assert len(runs.left()) == 1
    assert runs.worktrees() == 2
    if locked:
        tree = runs.left()[0] / "repo"
        git(tmp_path / "repo", "worktree", "lock", str(tree))
    done = runs.finish()
    assert done.returncode == 0, done.stderr
    assert runs.left() == []
    assert runs.worktrees() == 1


def test_the_next_run_leaves_a_live_run_alone(runs: _Runs) -> None:
    run = runs.paused()
    held = runs.left()
    assert runs.finish().returncode == 0
    assert run.poll() is None
    assert runs.left() == held
    assert (held[0] / "repo/pkg/model.py").read_text() == "value = 1\n"
    assert runs.worktrees() == 2


def test_a_work_tree_no_run_made_is_never_removed(runs: _Runs, tmp_path: Path) -> None:
    mine = tmp_path / "scratch/oo-scratch-mine/repo"
    git(tmp_path / "repo", "worktree", "add", "-q", "--detach", str(mine), "base")
    assert runs.finish().returncode == 0
    assert (mine / "pkg/model.py").is_file()
    assert runs.worktrees() == 2


def test_a_handler_the_caller_installed_is_still_there_after_a_stop() -> None:
    def mine(_number: int, _frame: object) -> None:
        """Stand for a program that calls ``main`` and handles hang-ups itself."""

    before = signal.signal(signal.SIGHUP, mine)
    try:
        with pytest.raises(SystemExit) as stop, stop_signals():
            signal.raise_signal(signal.SIGTERM)
        assert stop.value.code == 128 + signal.SIGTERM
        assert signal.getsignal(signal.SIGHUP) is mine
        assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL
    finally:
        signal.signal(signal.SIGHUP, before)
