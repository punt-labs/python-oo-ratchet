"""A gate refuses a source or a named file outside its repository (PL-1903)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple, Self

import pytest

from oo_ratchet.__main__ import main
from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

_INIT = '"""Package."""\n\nfrom __future__ import annotations\n'
_MODULE = (
    '"""Module."""\n\nfrom __future__ import annotations\n\n\n'
    'def f() -> int:\n    """Return one."""\n    return 1\n'
)
_STATE = ".punt-labs/oo-ratchet"
_METRIC = ("oo", "coupling")
_EVERY = (*_METRIC, "suppressions")


class Ran(NamedTuple):
    """One command's exit code and output."""

    code: int
    out: str
    err: str


class Workspace:
    """Repository ``A`` as the working directory, and a package outside it."""

    _repo: GitSandbox
    _outside: Path
    _capsys: pytest.CaptureFixture[str]

    def __new__(
        cls,
        base: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> Self:
        self = super().__new__(cls)
        (base / "A").mkdir()
        self._repo = GitSandbox(base / "A")
        self._repo.write("src/pkg/__init__.py", _INIT)
        self._repo.write("src/pkg/own.py", _MODULE)
        self._repo.commit("one")
        self._outside = base / "elsewhere" / "pkg"
        self._outside.mkdir(parents=True)
        (self._outside / "__init__.py").write_text(_INIT)
        (self._outside / "stranger.py").write_text(_MODULE)
        self._capsys = capsys
        monkeypatch.chdir(self._repo.root)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        return self

    @property
    def repo(self) -> GitSandbox:
        """Return repository ``A``."""
        return self._repo

    @property
    def outside(self) -> Path:
        """Return the package outside ``A``."""
        return self._outside

    @property
    def stranger(self) -> str:
        """Return the absolute path of the outside module."""
        return str(self._outside / "stranger.py")

    def run(self, *argv: str) -> Ran:
        """Run one ``oo-ratchet`` command."""
        self._capsys.readouterr()
        try:
            code = main(list(argv))
        except SystemExit as exc:
            code = int(str(exc.code))
        captured = self._capsys.readouterr()
        return Ran(code, captured.out, captured.err)

    def seed(self) -> None:
        """Write and commit every gate's first baseline for ``src/pkg``."""
        for gate in _METRIC:
            assert self.run(gate, "src/pkg", "--rebaseline", "--reason", "s").code == 0
        assert self.run("suppressions", "src/pkg", "--update").code == 0
        self._repo.commit("seed")

    def state(self) -> dict[str, str]:
        """Return every state file's text."""
        directory = self._repo.root / _STATE
        return {p.name: p.read_text() for p in sorted(directory.glob("*"))}

    def refused(self, argv: Sequence[str], named: str) -> None:
        """Assert ``argv`` is a usage error naming ``named`` that writes nothing."""
        before = self.state()
        ran = self.run(*argv)
        assert ran.code == 2, ran
        assert named in ran.err, ran
        assert "outside the repository" in ran.err, ran
        assert self.state() == before


@pytest.fixture
def space(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Workspace:
    """Return a workspace with the current directory in repository ``A``."""
    return Workspace(tmp_path, capsys, monkeypatch)


_SOURCE_ACTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    *((g, ("--check", "--base-ref", "HEAD")) for g in _EVERY),
    *((g, ("--update",)) for g in _EVERY),
    *((g, ("--rebaseline", "--reason", "r")) for g in _EVERY),
    ("oo", ("--reconcile",)),
    ("oo", ("--audit-completeness",)),
)


class TestOutsideSource:
    """A source outside the repository is refused before anything is written."""

    @pytest.mark.parametrize("seeded", [False, True])
    @pytest.mark.parametrize(("gate", "action"), _SOURCE_ACTIONS)
    def test_action_refuses(
        self, space: Workspace, gate: str, action: tuple[str, ...], seeded: bool
    ) -> None:
        if seeded:
            space.seed()
        source = str(space.outside)
        space.refused((gate, source, *action), source)

    @pytest.mark.parametrize("gate", _METRIC)
    def test_bless_of_an_outside_file_refuses(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        argv = (gate, str(space.outside), "--rebaseline-files", space.stranger)
        space.refused((*argv, "--reason", "repro"), str(space.outside))

    @pytest.mark.parametrize("gate", _EVERY)
    def test_dot_dot_source_refuses(self, space: Workspace, gate: str) -> None:
        space.refused((gate, "../elsewhere/pkg", "--update"), "../elsewhere/pkg")

    @pytest.mark.parametrize("gate", _EVERY)
    def test_single_outside_file_refuses(self, space: Workspace, gate: str) -> None:
        argv = (gate, space.stranger, "--update", "--base-ref", "HEAD")
        space.refused(argv, space.stranger)

    def test_namespace_portion_outside_refuses(self, space: Workspace) -> None:
        space.repo.write("src/ns/a.py", _MODULE)
        other = space.outside.parent / "ns"
        other.mkdir()
        (other / "b.py").write_text(_MODULE)
        argv = ("oo", "--namespace", "ns", "src/ns", str(other), "--update")
        space.refused(argv, str(other))


class TestOutsideNamedFile:
    """A named file outside the repository refuses the whole command."""

    @pytest.mark.parametrize("gate", _METRIC)
    def test_bless_writes_nothing_even_for_the_inside_file(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        space.repo.write("src/pkg/own.py", _MODULE + "\nX = 1\n")
        named = f"src/pkg/own.py,{space.stranger}"
        argv = (gate, "src/pkg", "--rebaseline-files", named, "--reason", "r")
        space.refused(argv, space.stranger)

    @pytest.mark.parametrize("gate", _EVERY)
    def test_relax_refuses(self, space: Workspace, gate: str) -> None:
        space.seed()
        argv = (gate, "src/pkg", "--relax", "../elsewhere/pkg/stranger.py")
        space.refused((*argv, "--justify", "r"), "../elsewhere/pkg/stranger.py")


class TestSymlinks:
    """A link that leads out of the repository is outside it."""

    @pytest.mark.parametrize("gate", _EVERY)
    def test_linked_source_directory_refuses(self, space: Workspace, gate: str) -> None:
        (space.repo.root / "src/link").symlink_to(space.outside)
        space.refused((gate, "src/link", "--update"), "src/link")

    @pytest.mark.parametrize("gate", _EVERY)
    def test_linked_module_in_the_package_refuses(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        (space.repo.root / "src/pkg/linked.py").symlink_to(space.stranger)
        argv = (gate, "src/pkg", "--rebaseline", "--reason", "r")
        space.refused(argv, "src/pkg/linked.py")

    @pytest.mark.parametrize("action", ["--check", "--update"])
    def test_layers_refuses_a_linked_module(
        self, space: Workspace, action: str
    ) -> None:
        space.repo.write(
            "pyproject.toml",
            "[tool.oo-ratchet.layers]\nentry = []\nadapters = []\n"
            'application = []\ndomain = ["pkg", "pkg.own", "pkg.linked"]\n',
        )
        (space.repo.root / "src/pkg/linked.py").symlink_to(space.stranger)
        space.refused(("layers", "src/pkg", action), "src/pkg/linked.py")


class TestLegitimateUses:
    """Inside paths keep working, however they are spelled."""

    @pytest.mark.parametrize("gate", _EVERY)
    def test_from_a_subdirectory(
        self, space: Workspace, gate: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        space.seed()
        monkeypatch.chdir(space.repo.root / "src")
        assert space.run(gate, "pkg", "--check", "--base-ref", "HEAD").code == 0
        assert space.run(gate, "../src/pkg", "--update", "--base-ref", "HEAD").code == 0

    @pytest.mark.parametrize("gate", _METRIC)
    def test_bless_from_a_subdirectory(
        self, space: Workspace, gate: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        space.seed()
        monkeypatch.chdir(space.repo.root / "src")
        argv = (gate, "pkg", "--rebaseline-files", "pkg/own.py", "--reason", "r")
        ran = space.run(*argv)
        assert ran.code == 0, ran
        assert "src/pkg/own.py" in ran.out

    @pytest.mark.parametrize("gate", _EVERY)
    def test_linked_worktree(
        self, space: Workspace, gate: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        space.seed()
        tree = space.repo.root.parent / "tree"
        space.repo.run_git("worktree", "add", "-q", str(tree))
        monkeypatch.chdir(tree)
        ran = space.run(gate, str(tree / "src/pkg"), "--update", "--base-ref", "HEAD")
        assert ran.code == 0, ran
        space.refused(
            (gate, str(space.repo.root / "src/pkg"), "--update"), str(space.repo.root)
        )

    @pytest.mark.parametrize("gate", _EVERY)
    def test_link_that_stays_inside(self, space: Workspace, gate: str) -> None:
        (space.repo.root / "src/pkg/alias.py").symlink_to("own.py")
        assert space.run(gate, "src/pkg", "--update").code == 0

    @pytest.mark.parametrize("gate", _EVERY)
    def test_views_of_an_outside_source(self, space: Workspace, gate: str) -> None:
        ran = space.run(gate, str(space.outside), "--json")
        assert "outside the repository" not in ran.err, ran
        assert space.state() == {}


class TestRepair:
    """A baseline that already holds an outside row can still be repaired."""

    @pytest.mark.parametrize(
        "action",
        [("--update", "--base-ref", "HEAD"), ("--rebaseline", "--reason", "r")],
    )
    @pytest.mark.parametrize("key", ["{absolute}", "../elsewhere/pkg/stranger.py"])
    @pytest.mark.parametrize("gate", _METRIC)
    def test_inside_source_drops_the_outside_row(
        self, space: Workspace, gate: str, action: tuple[str, ...], key: str
    ) -> None:
        space.seed()
        baseline = space.repo.root / _STATE / f"{gate}-baseline.json"
        row = f'{{\n  "{key.format(absolute=space.stranger)}": {{}},'
        baseline.write_text(baseline.read_text().replace("{", row, 1))
        space.repo.commit("polluted")
        ran = space.run(gate, "src/pkg", *action)
        assert ran.code == 0, ran
        assert "stranger" not in baseline.read_text()

    @pytest.mark.parametrize("gate", _METRIC)
    def test_removing_a_recorded_link_drops_its_row(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        baseline = space.repo.root / _STATE / f"{gate}-baseline.json"
        row = '{\n  "src/pkg/linked.py": {},'
        baseline.write_text(baseline.read_text().replace("{", row, 1))
        space.repo.commit("polluted")
        ran = space.run(gate, "src/pkg", "--update", "--base-ref", "HEAD")
        assert ran.code == 0, ran
        assert "linked" not in baseline.read_text()
