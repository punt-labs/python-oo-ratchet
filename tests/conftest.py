"""Shared fixtures: a real throwaway git repository for the ratchet tests."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Self

import pytest

from tests.layers_repo import LayersRepo
from tests.programs import program

# Settings given through the environment override a repository's own. A shell that
# turns on commit signing this way made git sign every throwaway commit and leave
# a key file in TMPDIR for each.
_GIT_SETTINGS = (
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_KEY_",
    "GIT_CONFIG_VALUE_",
    "GIT_CONFIG_PARAMETERS",
)
for _name in list(os.environ):
    if _name.startswith(_GIT_SETTINGS):
        del os.environ[_name]


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Delete a ``--basetemp`` folder after a passing run; pytest keeps those."""
    given = session.config.getoption("basetemp")
    if given and exitstatus == 0:
        shutil.rmtree(given, ignore_errors=True)


class GitSandbox:
    """A throwaway git repository the ratchet tests drive end-to-end.

    The merge-base ratchets (``tools/oo_ratchet``, ``tools/coupling``,
    ``tools/suppression``) read the *base-commit* baseline blob via
    ``git show <base>:<file>``, so they can only be exercised faithfully against
    a real commit graph — a mocked ``GitRepo`` drifts from the code it stands in
    for (the recurring remote/local-divergence bug class). This sandbox commits
    real trees so the tests score against genuine base blobs.
    """

    _root: Path

    def __new__(cls, root: Path) -> Self:
        self = super().__new__(cls)
        self._root = root
        self._git("init", "-q")
        self._git("config", "user.email", "ratchet@test.local")
        self._git("config", "user.name", "Ratchet Test")
        self._git("config", "commit.gpgsign", "false")
        return self

    @property
    def root(self) -> Path:
        """Return the repository root directory."""
        return self._root

    def write(self, relpath: str, text: str) -> Path:
        """Write ``text`` to ``relpath`` under the repo, creating parents."""
        path = self._root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def commit(self, message: str) -> str:
        """Stage everything and commit, returning the full commit hash."""
        self._git("add", "-A")
        self._git("commit", "-q", "-m", message)
        return self._git("rev-parse", "HEAD").strip()

    def run_git(self, *args: str) -> str:
        """Run an arbitrary git command in the repo and return its stdout.

        Lets a test seed refs the ratchets read — e.g. an
        ``refs/remotes/origin/main`` pointer for the coupling adoption-tripwire
        path — without a real remote.
        """
        return self._git(*args)

    def add_submodule(self, origin: GitSandbox, relpath: str) -> Path:
        """Add ``origin``'s committed tree as a real submodule at ``relpath``."""
        self._git(
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            "-q",
            str(origin.root),
            relpath,
        )
        return self._root / relpath

    def _git(self, *args: str) -> str:
        result = subprocess.run(
            [program("git"), *args],
            cwd=self._root,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout


@pytest.fixture
def git_sandbox(tmp_path: Path) -> GitSandbox:
    """Return a fresh :class:`GitSandbox` rooted at ``tmp_path``."""
    return GitSandbox(tmp_path)


@pytest.fixture(scope="session", autouse=True)
def separate_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Make the scratch root its own repository when it lies inside another one.

    A gate reads the policy of the repository that holds its source. A test
    package under ``tmp_path`` stands for a project of its own; when ``TMPDIR``
    is inside a checkout (the workspace ``.envrc`` sets ``TMPDIR=$PWD/.tmp``),
    that checkout would otherwise hold it, and its ``pyproject.toml`` would be
    the test package's policy. Outside any repository nothing is changed.

    Returns:
        The scratch root.
    """
    base = tmp_path_factory.getbasetemp()
    inside = subprocess.run(
        [program("git"), "rev-parse", "--is-inside-work-tree"],
        cwd=base,
        capture_output=True,
        text=True,
        check=False,
    )
    if inside.stdout.strip() == "true":
        subprocess.run([program("git"), "init", "-q"], cwd=base, check=True)
    return base


@pytest.fixture(autouse=True)
def private_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """Point ``HOME`` at a scratch directory and undo any entry-point logging.

    The ``oo-ratchet`` entry point configures diagnostics and opens usage
    capture under ``~/.punt-labs/oo-ratchet``; without this, every in-process
    dispatcher test would write the real log and telemetry store and leave the
    root logger pointed at it for the rest of the run.

    Yields:
        The scratch home directory.
    """
    home = tmp_path_factory.mktemp("home")  # never inside a test's repository
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("PUNT_TELEMETRY", raising=False)
    monkeypatch.delenv("OO_RATCHET_TELEMETRY", raising=False)
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield home
    for handler in root.handlers:
        if handler not in handlers:
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.fixture
def repo(
    git_sandbox: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> LayersRepo:
    """Return a repo whose ``app.kernel`` imports ``app.service`` (a violation)."""
    return LayersRepo(git_sandbox, capsys, monkeypatch)


_STUB = """#!PYTHON
import json, os, sys
from pathlib import Path

stub = Path(os.environ["CLAUDE_STUB"])
with (stub / "calls").open("a") as calls:
    calls.write(os.getcwd() + "|" + " ".join(sys.argv[1:]) + "\\n")


def held(name, otherwise):
    file = stub / name
    return file.read_text() if file.exists() else otherwise


verb = sys.argv[2]
if verb == "list":
    sys.stdout.write(held("list", "[]"))
    sys.exit(int(held("list-code", "0")))
if (stub / "says").exists() or (stub / "code").exists():
    sys.stdout.write(held("says", ""))
    sys.exit(int(held("code", "0")))
plugin, scope, want = sys.argv[3], sys.argv[5], verb == "enable"
file = Path(".claude/settings.json")
if scope == "local":
    file = Path(".claude/settings.local.json")
settings = json.loads(file.read_text()) if file.exists() else {}
user = any(
    e.get("scope") == "user" and e.get("enabled") is True
    for e in json.loads(held("list", "[]"))
)
own = Path(".claude/settings.local.json")
held_locally = json.loads(own.read_text()) if own.exists() else {}
if (
    scope == "project"
    and plugin in held_locally.get("enabledPlugins", {})
    and plugin not in settings.get("enabledPlugins", {})
):
    sys.stderr.write(f'Plugin "{plugin}" is installed at local scope, not project.\\n')
    sys.exit(1)
# A write over the opposite entry fails as many times as "fails" says.
left = int(held("fails", "0"))
if left and settings.get("enabledPlugins", {}).get(plugin) is (not want):
    (stub / "fails").write_text(str(left - 1))
    sys.stderr.write("network is down\\n")
    sys.exit(1)
# Claude Code judges "already" by the effective state, not by this file.
if (stub / "stubborn").exists() or settings.get("enabledPlugins", {}).get(
    plugin, user
) is want:
    sys.stdout.write(f'Plugin "{plugin}" is already {verb}d at {scope} scope\\n')
    sys.exit(1)
settings.setdefault("enabledPlugins", {})[plugin] = want
file.parent.mkdir(exist_ok=True)
file.write_text(json.dumps(settings, indent=2) + "\\n")
"""


@pytest.fixture(autouse=True)
def claude_stub(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Put a scripted ``claude`` first on PATH; return the directory that drives it.

    ``list``, ``says`` and ``code`` there set what it lists, prints and exits
    with; ``calls`` records each run's directory and arguments.
    """
    stub = tmp_path_factory.mktemp("claude")
    program = stub / "claude"
    program.write_text(_STUB.replace("PYTHON", sys.executable, 1))
    program.chmod(0o755)
    monkeypatch.setenv("CLAUDE_STUB", str(stub))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(stub / "config"))
    monkeypatch.setenv("PATH", f"{stub}{os.pathsep}{os.environ['PATH']}")
    return stub
