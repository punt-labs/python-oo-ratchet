"""A gate reads its own repository's policy, never an enclosing project's.

The scanned package sits in a git checkout nested inside a project whose
``pyproject.toml`` declares ``[tool.oo-ratchet.layers]``; the checkout has no
``pyproject.toml`` of its own. An independent repository (a ``.git``
directory, a ``--separate-git-dir`` checkout, a linked worktree) is a boundary:
the outer layer table is never applied to it. A submodule, as git identifies
it, belongs to the project above it and takes that project's table. A ``.git``
entry that cannot be classified fails the run, naming its path.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Self

import pytest

from oo_ratchet.core.adapters.checkoutroot import CheckoutRoot
from oo_ratchet.core.adapters.layertablefile import LayerTableFile
from oo_ratchet.core.domain.errors import BoundaryError
from oo_ratchet.telemetry_settings import TelemetrySettings
from tests.conftest import GitSandbox
from tests.programs import program

pytestmark = pytest.mark.slow

_TIMEOUT_S = 120
OUTER_POLICY = """[tool.oo-ratchet.layers]
domain = ["elsewhere", "elsewhere.*"]
"""
OUTER_RULE = "layer 'domain' matches no module"


def _fill(checkout: Path) -> None:
    for name in ("__init__", "core"):
        path = checkout / "pkg" / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("from __future__ import annotations\n")


@pytest.fixture
def independent(tmp_path: Path) -> Path:
    """Return a committed repository with no pyproject, inside a configured dir."""
    (tmp_path / "pyproject.toml").write_text(OUTER_POLICY)
    (tmp_path / "inner").mkdir()
    box = GitSandbox(tmp_path / "inner")
    _fill(box.root)
    box.commit("init")
    assert (box.root / ".git").is_dir()
    return box.root


@pytest.fixture
def submodule(tmp_path: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Return a real submodule (``git submodule add``) of a configured project."""
    origin = GitSandbox(tmp_path_factory.mktemp("origin"))
    _fill(origin.root)
    origin.commit("init")
    outer = GitSandbox(tmp_path)
    outer.write("pyproject.toml", OUTER_POLICY)
    outer.commit("outer")
    inner = outer.add_submodule(origin, "inner")
    assert (inner / ".git").is_file()
    return inner


@pytest.fixture
def separate(tmp_path: Path) -> Path:
    """Return an independent repository whose gitdir lives apart (a ``.git`` file)."""
    (tmp_path / "pyproject.toml").write_text(OUTER_POLICY)
    inner = tmp_path / "inner"
    subprocess.run(
        [
            program("git"),
            "init",
            "-q",
            "--separate-git-dir",
            str(tmp_path / "inner.git"),
            str(inner),
        ],
        check=True,
    )
    _fill(inner)
    assert (inner / ".git").is_file()
    return inner


@pytest.fixture
def worktree(tmp_path: Path) -> Path:
    """Return a linked worktree (a ``.git`` file) placed inside a configured dir."""
    (tmp_path / "origin").mkdir()
    box = GitSandbox(tmp_path / "origin")
    _fill(box.root)
    box.commit("init")
    project = tmp_path / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text(OUTER_POLICY)
    tree = project / "tree"
    box.run_git("worktree", "add", "--quiet", "--detach", str(tree))
    assert (tree / ".git").is_file()
    return tree


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "oo_ratchet", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=dict(os.environ),
        timeout=_TIMEOUT_S,
        check=False,
    )


def _design_rules(cwd: Path) -> set[str]:
    result = _run(cwd, "design", "list", "pkg", "--json")
    assert result.returncode == 0, result.stderr
    return {f["rule"] for f in json.loads(result.stdout)["findings"]}


def test_design_ignores_the_enclosing_projects_layer_table(independent: Path) -> None:
    assert "unlayered-module" not in _design_rules(independent)


def test_layers_does_not_read_the_enclosing_pyproject(independent: Path) -> None:
    result = _run(independent, "layers", "check", "pkg")
    output = result.stdout + result.stderr
    assert OUTER_RULE not in output, output
    assert str(independent.parent / "pyproject.toml") not in output, output


def test_a_namespace_run_from_the_project_does_not_claim_a_nested_repo(
    independent: Path,
) -> None:
    result = _run(
        independent.parent, "layers", "check", "inner/pkg", "--namespace", "pkg"
    )
    output = result.stdout + result.stderr
    assert OUTER_RULE not in output, output


def test_design_ignores_the_enclosing_layer_table_in_a_linked_worktree(
    worktree: Path,
) -> None:
    assert "unlayered-module" not in _design_rules(worktree)


def test_design_applies_the_projects_layer_table_to_a_submodule(
    submodule: Path,
) -> None:
    assert "unlayered-module" in _design_rules(submodule)


def test_layers_reads_the_projects_pyproject_for_a_submodule(submodule: Path) -> None:
    result = _run(submodule, "layers", "check", "pkg")
    assert result.returncode == 1
    assert OUTER_RULE in result.stdout + result.stderr, result.stdout + result.stderr


SELECTION = '[tool.oo-ratchet]\nnamespace = "pkg"\nroots = ["inner/pkg"]\n'
TELEMETRY_OFF = "[tool.oo-ratchet]\ntelemetry = false\n"


def _project(root: Path, policy: str) -> None:
    (root / "pyproject.toml").write_text(policy)


def test_source_selection_comes_from_the_projects_pyproject_for_a_submodule(
    submodule: Path,
) -> None:
    _project(submodule.parent, SELECTION)
    result = _run(submodule, "suppressions", "show")
    assert result.returncode == 0, result.stderr


def test_source_selection_is_not_read_above_an_independent_repo(
    independent: Path,
) -> None:
    _project(independent.parent, SELECTION)
    result = _run(independent, "suppressions", "show")
    assert result.returncode == 2
    assert "required: src" in result.stderr, result.stderr


def _spans(home: Path) -> int:
    db = home / ".punt-labs" / "oo-ratchet" / "telemetry.db"
    if not db.exists():
        return 0
    conn = sqlite3.connect(db)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM spans").fetchone()[0])
    finally:
        conn.close()


def _captured(cwd: Path, home: Path) -> int:
    env = {**os.environ, "HOME": str(home)}
    env.pop("PUNT_TELEMETRY", None)
    env.pop("OO_RATCHET_TELEMETRY", None)
    result = subprocess.run(
        [sys.executable, "-m", "oo_ratchet", "suppressions", "show", "pkg"],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
        timeout=_TIMEOUT_S,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return _spans(home)


def test_telemetry_setting_comes_from_the_project_for_a_submodule(
    submodule: Path, private_home: Path
) -> None:
    _project(submodule.parent, TELEMETRY_OFF)
    assert _captured(submodule, private_home) == 0


def test_telemetry_setting_is_not_read_above_an_independent_repo(
    independent: Path, private_home: Path
) -> None:
    _project(independent.parent, TELEMETRY_OFF)
    assert _captured(independent, private_home) == 1


def test_a_separate_git_dir_repository_does_not_inherit(separate: Path) -> None:
    assert "unlayered-module" not in _design_rules(separate)
    result = _run(separate, "layers", "check", "pkg")
    assert OUTER_RULE not in result.stdout + result.stderr


def _gitfile(inner: Path, text: str) -> Path:
    marker = inner / ".git"
    marker.write_text(text)
    return marker


def _missing_gitdir(inner: Path) -> Path:
    return _gitfile(inner, "gitdir: ../no-such-gitdir\n")


def _unreadable_gitdir(inner: Path) -> Path:
    gitdir = inner.parent / "locked.git"
    gitdir.mkdir()
    gitdir.chmod(0)
    return _gitfile(inner, f"gitdir: {gitdir}\n")


def _dangling_symlink(inner: Path) -> Path:
    marker = inner / ".git"
    marker.symlink_to(inner.parent / "no-such-target")
    return marker


def _fifo(inner: Path) -> Path:
    marker = inner / ".git"
    os.mkfifo(marker)
    return marker


def _gitdir_is_a_file(inner: Path) -> Path:
    (inner.parent / "plain.txt").write_text("x\n")
    return _gitfile(inner, "gitdir: ../plain.txt\n")


def _empty_gitdir(inner: Path) -> Path:
    return _gitfile(inner, "gitdir:\n")


BROKEN = {
    "missing-gitdir": _missing_gitdir,
    "unreadable-gitdir": _unreadable_gitdir,
    "dangling-symlink": _dangling_symlink,
    "fifo": _fifo,
    "gitdir-is-a-file": _gitdir_is_a_file,
    "empty-gitdir": _empty_gitdir,
}


@pytest.fixture(params=sorted(BROKEN))
def broken(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Path]:
    """Return a checkout under a configured dir whose ``.git`` is unclassifiable."""
    (tmp_path / "pyproject.toml").write_text(OUTER_POLICY)
    inner = tmp_path / "inner"
    _fill(inner)
    BROKEN[request.param](inner)
    yield inner
    locked = tmp_path / "locked.git"
    if locked.exists():
        locked.chmod(0o700)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory modes")
def test_an_unclassifiable_git_entry_fails_closed(broken: Path) -> None:
    marker = str(broken / ".git")
    with pytest.raises(BoundaryError, match=re.escape(marker)):
        LayerTableFile.nearest(broken / "pkg")
    # The run's own error line names the entry. The telemetry warning before it
    # names it too, but shortens a path under the home directory to `~`, so a
    # match anywhere in stderr would pass or fail by where the test runs.
    design = _run(broken, "design", "list", "pkg", "--json")
    assert design.returncode == 2, design.stdout + design.stderr
    assert marker in design.stderr.splitlines()[-1], design.stderr
    layers = _run(broken, "layers", "check", "pkg")
    assert layers.returncode == 2, layers.stdout + layers.stderr
    assert marker in layers.stderr.splitlines()[-1], layers.stderr


def test_telemetry_names_the_unclassifiable_entry_in_its_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    inner = tmp_path / "inner"
    _fill(inner)
    marker = _missing_gitdir(inner)
    with caplog.at_level(logging.WARNING, logger="oo_ratchet.telemetry_settings"):
        assert TelemetrySettings(inner / "pkg").config().enabled is False
    assert str(marker) in caplog.text


class _Recorder:
    """Stand in for ``subprocess.run``: record the call, answer "submodule"."""

    _calls: list[tuple[list[str], dict[str, str]]]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._calls = []
        return self

    def __call__(
        self, args: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        env = kwargs["env"]
        assert isinstance(env, dict)
        self._calls.append((args, env))
        return subprocess.CompletedProcess(args, 0, "/superproject\n", "")

    @property
    def calls(self) -> list[tuple[list[str], dict[str, str]]]:
        """Return the recorded ``(args, env)`` pairs."""
        return self._calls


def test_git_keeps_config_variables_and_drops_repository_redirects(
    separate: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "safe.directory",
        "GIT_CONFIG_VALUE_0": "*",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CEILING_DIRECTORIES": "/nowhere",
        "GIT_DIR": "/elsewhere/.git",
        "GIT_WORK_TREE": "/elsewhere",
        "GIT_INDEX_FILE": "/elsewhere/index",
        "GIT_COMMON_DIR": "/elsewhere/common",
        "GIT_OBJECT_DIRECTORY": "/elsewhere/objects",
        "GIT_DISCOVERY_ACROSS_FILESYSTEM": "1",
    }.items():
        monkeypatch.setenv(name, value)
    recorder = _Recorder()
    monkeypatch.setattr(subprocess, "run", recorder)
    assert CheckoutRoot.ends_search(separate) is False
    [(args, env)] = recorder.calls
    for kept in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0"):
        assert kept in env
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert env["GIT_CEILING_DIRECTORIES"] == "/nowhere"
    assert env["LC_ALL"] == "C"
    for dropped in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_DISCOVERY_ACROSS_FILESYSTEM",
    ):
        assert dropped not in env
    assert "core.fsmonitor=false" in args
    assert "core.hooksPath=/dev/null" in args


def test_a_linked_worktree_is_a_root_without_git(
    worktree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "no-git-here"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert CheckoutRoot.ends_search(worktree) is True
