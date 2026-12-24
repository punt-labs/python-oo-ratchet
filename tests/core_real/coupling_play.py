"""A scripted session against a real git repository, for the coupling gate.

A ``Play`` builds a repository step by step and runs the gate's CLI entry point
at chosen steps. It records, for every run, the exit code, the report lines and
the state files the run left behind, with the volatile parts (repository path,
commit hashes, timestamps) replaced. Two implementations that behave alike
leave equal transcripts.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from tests.programs import program

if TYPE_CHECKING:
    import pytest

Main = Callable[[list[str] | None], int]

STATE_FILES = (
    ".punt-labs/oo-ratchet/coupling-baseline.json",
    ".punt-labs/oo-ratchet/coupling-audit.jsonl",
)

# One shared body so git detects a rename across a small metric change.
BODY = (
    "from __future__ import annotations\n\n"
    "# shared body line one, present in every variant for rename detection\n"
    "# shared body line two, present in every variant for rename detection\n"
    "# shared body line three, present in every variant for rename detection\n\n"
)
LOW = BODY + '__all__ = ["x"]\n\nx = 1\n'  # public_names 1
HIGH = BODY + '__all__ = ["x", "y"]\n\nx = 1\ny = 2\n'  # public_names 2
HIGHER = BODY + '__all__ = ["x", "y", "z"]\n\nx = 1\ny = 2\nz = 3\n'


def _exports(count: int) -> str:
    """Return a module that exports ``count`` names through ``__all__``."""
    names = [f"x{i}" for i in range(count)]
    values = "".join(f"{name} = 1\n" for name in names)
    return f"{BODY}__all__ = {names!r}\n\n{values}"


# ``public_names`` is a ceiling at 15: a count regresses or improves only over
# it. LOW to HIGHER stay inside the limit; these three are over it.
WIDE = _exports(16)  # public_names 16
WIDER = _exports(17)  # public_names 17: a regression against WIDE
WIDEST = _exports(18)  # public_names 18: a regression against WIDER
BROKEN = "def oops(:\n    pass\n"
HEADER = "from __future__ import annotations\n\n"


class Play:
    """One repository, one gate entry point, one transcript."""

    _root: Path
    _main: Main
    _capsys: pytest.CaptureFixture[str]
    _monkeypatch: pytest.MonkeyPatch
    _steps: list[dict[str, Any]]

    def __new__(
        cls,
        root: Path,
        main: Main,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> Self:
        self = super().__new__(cls)
        self._root = root
        self._main = main
        self._capsys = capsys
        self._monkeypatch = monkeypatch
        self._steps = []
        root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "Tester")
        self.git("config", "commit.gpgsign", "false")
        self._root = Path(self.git("rev-parse", "--show-toplevel").strip())
        monkeypatch.chdir(self._root)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        return self

    @property
    def root(self) -> Path:
        """Return the repository root."""
        return self._root

    @property
    def steps(self) -> list[dict[str, Any]]:
        """Return the recorded runs."""
        return self._steps

    def git(self, *args: str) -> str:
        """Run a git command in the repository."""
        out = subprocess.run(
            [program("git"), *args],
            cwd=self._root,
            check=True,
            capture_output=True,
            text=True,
        )
        return out.stdout

    def write(self, rel: str, text: str) -> Self:
        """Write a file, creating parents."""
        path = self._root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return self

    def remove(self, rel: str) -> Self:
        """Delete a tracked or untracked file."""
        (self._root / rel).unlink()
        return self

    def leave_repository(self) -> Self:
        """Delete the git directory: later runs are outside any repository."""
        shutil.rmtree(self._root / ".git")
        self._monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(self._root.parent))
        return self

    def move(self, src: str, dst: str) -> Self:
        """Rename a file with ``git mv``."""
        (self._root / dst).parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", src, dst)
        return self

    def commit(self, message: str = "c") -> Self:
        """Stage everything and commit."""
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self

    def tag(self, name: str) -> Self:
        """Tag HEAD, so a run can name the commit identically in every repo."""
        self.git("tag", "-f", name)
        return self

    def origin_main(self, ref: str = "HEAD") -> Self:
        """Point ``refs/remotes/origin/main`` at ``ref``."""
        self.git(
            "update-ref", "refs/remotes/origin/main", self.git("rev-parse", ref).strip()
        )
        return self

    def checkout_new(self, branch: str) -> Self:
        """Create and switch to a branch."""
        self.git("checkout", "-q", "-b", branch)
        return self

    def env(self, name: str, value: str) -> Self:
        """Set an environment variable for later runs."""
        self._monkeypatch.setenv(name, value)
        return self

    def chdir(self, rel: str) -> Self:
        """Run later commands from a subdirectory."""
        self._monkeypatch.chdir(self._root / rel)
        return self

    def seed(self, target: str = "pkg") -> Self:
        """Write the baseline for ``target`` without recording the run."""
        self._invoke(["rebaseline", target, "--allow-ci-write", "--reason", "seed"])
        return self

    def setup(self, *argv: str) -> Self:
        """Run the gate without recording it."""
        self._invoke(list(argv))
        return self

    def run(self, *argv: str) -> Self:
        """Run the gate and record the result."""
        return self._record(argv, detail=True)

    def run_state_error(self, *argv: str) -> Self:
        """Run the gate and record that it failed on unreadable recorded state.

        The wording of a state error names the file format in use, which the
        core words once for every gate; the exit code, the single ``FAIL:`` line
        (or, under ``--json``, the single ``{"error": ...}`` object) and the
        untouched state files are what is compared.
        """
        return self._record(argv, detail=False)

    @staticmethod
    def _state_error(lines: list[str]) -> list[str]:
        assert len(lines) == 1, lines
        if lines[0].startswith("FAIL: "):
            return ["FAIL: <state error>"]
        assert set(json.loads(lines[0])) == {"error"}, lines
        return ['{"error": "<state error>"}']

    def _record(self, argv: tuple[str, ...], *, detail: bool) -> Self:
        code, lines, errors = self._invoke(list(argv))
        if not detail:
            lines = self._state_error(lines)
        self._steps.append(
            {
                "argv": [a.replace(str(self._root), "<root>") for a in argv],
                "code": code,
                "out": lines,
                "err": errors,
                "state": self._state(),
            }
        )
        return self

    def _invoke(self, argv: list[str]) -> tuple[int, list[str], list[str]]:
        """Run ``oo-ratchet coupling ARGV``: its code, stdout and error lines.

        The error lines are the stderr lines that report a usage or input
        error (``...: error: ...``); diagnostic logging is left out.
        """
        self._capsys.readouterr()
        code = self._main(["coupling", *argv])
        captured = self._capsys.readouterr()
        out = captured.out.replace(str(self._root), "<root>")
        err = captured.err.replace(str(self._root), "<root>")
        errors = [line for line in err.splitlines() if ": error: " in line]
        return code, [self._volatile(line) for line in out.splitlines()], errors

    @staticmethod
    def _volatile(line: str) -> str:
        """Replace the timestamps and short commit hashes a run printed."""
        line = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "<ts>", line)
        return re.sub(r"\b[0-9a-f]{7}\b", "<commit>", line)

    def _state(self) -> dict[str, Any]:
        state: dict[str, Any] = {}
        for name in STATE_FILES:
            path = self._root / name
            if not path.exists():
                state[name] = None
            elif name.endswith(".jsonl"):
                state[name] = [
                    self._audit_line(ln) for ln in path.read_text().splitlines()
                ]
            else:
                state[name] = path.read_text()
        return state

    @staticmethod
    def _audit_line(line: str) -> str:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            return line
        if not isinstance(entry, dict):
            return line
        entry["ts"] = "<ts>"
        if entry.get("commit") is not None:
            entry["commit"] = "<commit>"
        return json.dumps(entry, separators=(",", ":"))
