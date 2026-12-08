"""A gate refuses a source or a named file outside its repository (PL-1903)."""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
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


def _update_base(gate: str) -> tuple[str, ...]:
    """Return ``update``'s base flags; ``suppressions update`` takes no base."""
    return () if gate == "suppressions" else ("--base-ref", "HEAD")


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
        code = main(list(argv))
        captured = self._capsys.readouterr()
        return Ran(code, captured.out, captured.err)

    def seed(self) -> None:
        """Write and commit every gate's first baseline for ``src/pkg``."""
        for gate in _METRIC:
            assert self.run(gate, "rebaseline", "src/pkg", "--reason", "s").code == 0
        assert self.run("suppressions", "update", "src/pkg").code == 0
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
    *((g, ("check", "--base-ref", "HEAD")) for g in _EVERY),
    *((g, ("update",)) for g in _EVERY),
    *((g, ("rebaseline", "--reason", "r")) for g in _EVERY),
    ("oo", ("reconcile",)),
    ("oo", ("audit",)),
)


class TestOutsideSource:
    """A source outside the repository is refused before anything is written."""

    @pytest.mark.parametrize("seeded", [False, True])
    @pytest.mark.parametrize(("gate", "action"), _SOURCE_ACTIONS)
    def test_action_refuses(
        self, space: Workspace, gate: str, action: tuple[str, ...], *, seeded: bool
    ) -> None:
        if seeded:
            space.seed()
        source = str(space.outside)
        space.refused((gate, action[0], source, *action[1:]), source)

    @pytest.mark.parametrize("gate", _METRIC)
    def test_bless_of_an_outside_file_refuses(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        argv = (gate, "rebaseline", str(space.outside), "--file", space.stranger)
        space.refused((*argv, "--reason", "repro"), str(space.outside))

    @pytest.mark.parametrize("gate", _EVERY)
    def test_dot_dot_source_refuses(self, space: Workspace, gate: str) -> None:
        space.refused((gate, "update", "../elsewhere/pkg"), "../elsewhere/pkg")

    @pytest.mark.parametrize("gate", _EVERY)
    def test_single_outside_file_refuses(self, space: Workspace, gate: str) -> None:
        argv = (gate, "update", space.stranger, *_update_base(gate))
        space.refused(argv, space.stranger)

    def test_namespace_portion_outside_refuses(self, space: Workspace) -> None:
        space.repo.write("src/ns/a.py", _MODULE)
        other = space.outside.parent / "ns"
        other.mkdir()
        (other / "b.py").write_text(_MODULE)
        argv = ("oo", "update", "--namespace", "ns", "src/ns", str(other))
        space.refused(argv, str(other))


class TestOutsideNamedFile:
    """A named file outside the repository refuses the whole command."""

    @pytest.mark.parametrize("gate", _METRIC)
    def test_bless_writes_nothing_even_for_the_inside_file(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        space.repo.write("src/pkg/own.py", _MODULE + "\nX = 1\n")
        named = ("--file", "src/pkg/own.py", "--file", space.stranger)
        argv = (gate, "rebaseline", "src/pkg", *named, "--reason", "r")
        space.refused(argv, space.stranger)

    @pytest.mark.parametrize("gate", _EVERY)
    def test_relax_refuses(self, space: Workspace, gate: str) -> None:
        space.seed()
        argv = (gate, "relax", "src/pkg", "--file", "../elsewhere/pkg/stranger.py")
        space.refused((*argv, "--justify", "r"), "../elsewhere/pkg/stranger.py")


class TestSymlinks:
    """A link that leads out of the repository is outside it."""

    @pytest.mark.parametrize("gate", _EVERY)
    def test_linked_source_directory_refuses(self, space: Workspace, gate: str) -> None:
        (space.repo.root / "src/link").symlink_to(space.outside)
        space.refused((gate, "update", "src/link"), "src/link")

    @pytest.mark.parametrize("gate", _EVERY)
    def test_linked_module_in_the_package_refuses(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        (space.repo.root / "src/pkg/linked.py").symlink_to(space.stranger)
        argv = (gate, "rebaseline", "src/pkg", "--reason", "r")
        space.refused(argv, "src/pkg/linked.py")

    @pytest.mark.parametrize(
        "action",
        [("check",), ("update",), ("update", "--allow-config-change")],
    )
    def test_layers_refuses_a_linked_module(
        self, space: Workspace, action: tuple[str, ...]
    ) -> None:
        space.repo.write(
            "pyproject.toml",
            "[tool.oo-ratchet.layers]\nentry = []\nadapters = []\n"
            'application = []\ndomain = ["pkg", "pkg.own", "pkg.linked"]\n',
        )
        (space.repo.root / "src/pkg/linked.py").symlink_to(space.stranger)
        space.refused(
            ("layers", action[0], "src/pkg", *action[1:]), "src/pkg/linked.py"
        )


class TestLegitimateUses:
    """Inside paths keep working, however they are spelled."""

    @pytest.mark.parametrize("gate", _EVERY)
    def test_from_a_subdirectory(
        self, space: Workspace, gate: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        space.seed()
        monkeypatch.chdir(space.repo.root / "src")
        assert space.run(gate, "check", "pkg", "--base-ref", "HEAD").code == 0
        update = (gate, "update", "../src/pkg", *_update_base(gate))
        assert space.run(*update).code == 0

    @pytest.mark.parametrize("gate", _METRIC)
    def test_bless_from_a_subdirectory(
        self, space: Workspace, gate: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        space.seed()
        monkeypatch.chdir(space.repo.root / "src")
        argv = (gate, "rebaseline", "pkg", "--file", "pkg/own.py", "--reason", "r")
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
        ran = space.run(gate, "update", str(tree / "src/pkg"), *_update_base(gate))
        assert ran.code == 0, ran
        space.refused(
            (gate, "update", str(space.repo.root / "src/pkg")), str(space.repo.root)
        )

    @pytest.mark.parametrize("gate", _EVERY)
    def test_link_that_stays_inside(self, space: Workspace, gate: str) -> None:
        (space.repo.root / "src/pkg/alias.py").symlink_to("own.py")
        assert space.run(gate, "update", "src/pkg").code == 0

    @pytest.mark.parametrize("gate", _EVERY)
    def test_views_of_an_outside_source(self, space: Workspace, gate: str) -> None:
        ran = space.run(gate, "show", str(space.outside), "--json")
        assert "outside the repository" not in ran.err, ran
        assert space.state() == {}


class TestRepair:
    """A baseline that already holds an outside row can still be repaired."""

    @pytest.mark.parametrize(
        "action",
        [("update", "--base-ref", "HEAD"), ("rebaseline", "--reason", "r")],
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
        ran = space.run(gate, action[0], "src/pkg", *action[1:])
        assert ran.code == 0, ran
        assert "stranger" not in baseline.read_text()

    @pytest.mark.parametrize("key", ["{absolute}", "../elsewhere/pkg/stranger.py"])
    @pytest.mark.parametrize("gate", _METRIC)
    def test_check_fails_on_an_outside_row_until_it_is_dropped(
        self, space: Workspace, gate: str, key: str
    ) -> None:
        space.seed()
        baseline = space.repo.root / _STATE / f"{gate}-baseline.json"
        named = key.format(absolute=space.stranger)
        row = f'{{\n  "{named}": {{}},'
        baseline.write_text(baseline.read_text().replace("{", row, 1))
        space.repo.commit("polluted")
        check = (gate, "check", "src/pkg", "--base-ref", "HEAD")
        ran = space.run(*check)
        assert ran.code == 1, ran
        assert named in ran.out, ran
        assert f"`{gate} update --base-ref REF`" in ran.out, ran
        assert space.run(gate, "update", "src/pkg", "--base-ref", "HEAD").code == 0
        assert space.run(*check).code == 0

    @pytest.mark.parametrize("gate", _METRIC)
    def test_removing_a_recorded_link_drops_its_row(
        self, space: Workspace, gate: str
    ) -> None:
        space.seed()
        baseline = space.repo.root / _STATE / f"{gate}-baseline.json"
        row = '{\n  "src/pkg/linked.py": {},'
        baseline.write_text(baseline.read_text().replace("{", row, 1))
        space.repo.commit("polluted")
        ran = space.run(gate, "update", "src/pkg", "--base-ref", "HEAD")
        assert ran.code == 0, ran
        assert "linked" not in baseline.read_text()


class TestLetterCase:
    """A path to an inside file typed in another case is refused, saying why."""

    @pytest.mark.parametrize("gate", _METRIC)
    def test_the_refusal_names_the_spelling(self, space: Workspace, gate: str) -> None:
        typed = space.repo.root.parent / "a" / "src" / "pkg"
        if not typed.exists():
            pytest.skip("the file system tells letter cases apart")
        ran = space.run(gate, "update", str(typed))
        assert ran.code == 2, ran
        assert "spelled differently" in ran.err, ran

    @pytest.mark.parametrize("action", [("check", "--base-ref", "HEAD"), ("update",)])
    @pytest.mark.parametrize("gate", _METRIC)
    def test_a_respelled_directory_below_the_root_is_refused(
        self, space: Workspace, gate: str, action: tuple[str, ...]
    ) -> None:
        """Its keys would match nothing git reports, so nothing would be judged."""
        if not (space.repo.root / "src" / "PKG").exists():
            pytest.skip("the file system tells letter cases apart")
        space.seed()
        before = space.state()
        ran = space.run(gate, action[0], "src/PKG", *action[1:])
        assert ran.code == 2, ran
        assert "spelled differently" in ran.err, ran
        assert space.state() == before

    @pytest.mark.parametrize("typed", ["src/Alias", "src/alias"])
    @pytest.mark.parametrize("gate", _METRIC)
    def test_a_link_is_keyed_by_the_directory_it_leads_to(
        self, space: Workspace, gate: str, typed: str
    ) -> None:
        """A link is followed before keys are made, so its own case cannot hide."""
        (space.repo.root / "src" / "Alias").symlink_to("pkg")
        if not (space.repo.root / typed).exists():
            pytest.skip("the file system tells letter cases apart")
        space.repo.write("src/pkg/own.py", _MODULE + "\n\nimport os\n\nx = os.sep\n")
        space.seed()
        space.repo.write("src/pkg/own.py", _MODULE)  # an improvement to record
        ran = space.run(gate, "update", typed, "--base-ref", "HEAD")
        assert ran.code == 0, ran
        baseline = space.repo.root / _STATE / f"{gate}-baseline.json"
        assert "src/pkg/own.py" in baseline.read_text(), ran
        assert "alias" not in baseline.read_text().lower()
        ran = space.run(gate, "check", typed, "--base-ref", "HEAD")
        assert ran.code == 0, ran
        assert "src/pkg/own.py" in ran.out, ran

    def test_the_note_without_a_case_insensitive_file_system(
        self, space: Workspace, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Stand in for such a file system, so that CI exercises the note too."""
        typed = space.repo.root.parent / "a" / "src" / "pkg"
        typed.mkdir(parents=True, exist_ok=True)
        (typed / "__init__.py").write_text(_INIT)

        def same(one: Path, other: Path) -> bool:
            return str(one).casefold() == str(other).casefold()

        monkeypatch.setattr(Path, "samefile", same)
        ran = space.run("oo", "update", str(typed))
        assert ran.code == 2, ran
        assert "spelled differently" in ran.err, ran


_LAYOUTS = ("repository", "submodule", "worktree")
_NESTED = "src/pkg/sub"
_NOTE = "is a repository of its own"


class Nested:
    """A repository of its own at ``src/pkg/sub`` inside repository ``A``."""

    _space: Workspace

    def __new__(cls, space: Workspace, layout: str) -> Self:
        self = super().__new__(cls)
        self._space = space
        space.seed()
        if layout == "repository":
            self._plain()
        elif layout == "submodule":
            self._submodule()
        else:
            space.repo.run_git("worktree", "add", "-q", _NESTED)
        return self

    @property
    def root(self) -> Path:
        """Return the nested repository's root."""
        return self._space.repo.root / _NESTED

    @property
    def module(self) -> str:
        """Return a module of the nested repository, as typed from ``A``."""
        found = sorted(self.root.rglob("own.py"))[0]
        return found.relative_to(self._space.repo.root).as_posix()

    def commit(self) -> None:
        """Commit everything in the nested repository."""
        git = ("-C", _NESTED, "-c", "user.name=N", "-c", "user.email=n@test.local")
        self._space.repo.run_git(*git, "add", "-A")
        self._space.repo.run_git(
            *git, "-c", "commit.gpgsign=false", "commit", "-qm", "s"
        )

    def _plain(self) -> None:
        self.root.mkdir(parents=True)
        self._package(GitSandbox(self.root))

    def _submodule(self) -> None:
        origin = self._space.repo.root.parent / "origin"
        origin.mkdir()
        sandbox = GitSandbox(origin)
        self._package(sandbox)
        self._space.repo.add_submodule(sandbox, _NESTED)

    @staticmethod
    def _package(sandbox: GitSandbox) -> None:
        sandbox.write("__init__.py", _INIT)
        sandbox.write("own.py", _MODULE)
        sandbox.commit("nested")


class TestNestedRepository:
    """A repository inside the repository is not part of it."""

    @pytest.mark.parametrize("action", [("update",), ("rebaseline", "--reason", "r")])
    @pytest.mark.parametrize("gate", _EVERY)
    @pytest.mark.parametrize("layout", _LAYOUTS)
    def test_source_inside_it_refuses(
        self, space: Workspace, layout: str, gate: str, action: tuple[str, ...]
    ) -> None:
        nested = Nested(space, layout)
        source = Path(nested.module).parent.as_posix()
        space.refused((gate, action[0], source, *action[1:]), source)

    @pytest.mark.parametrize("gate", _EVERY)
    @pytest.mark.parametrize("layout", _LAYOUTS)
    def test_source_holding_it_refuses(
        self, space: Workspace, layout: str, gate: str
    ) -> None:
        nested = Nested(space, layout)
        space.refused((gate, "update", "src/pkg"), nested.module)

    @pytest.mark.parametrize("gate", _EVERY)
    @pytest.mark.parametrize("layout", _LAYOUTS)
    def test_named_file_inside_it_refuses(
        self, space: Workspace, layout: str, gate: str
    ) -> None:
        nested = Nested(space, layout)
        (space.repo.root / "other").mkdir()
        space.repo.write("other/__init__.py", _INIT)
        argv = (gate, "relax", "other", "--file", nested.module, "--justify", "r")
        space.refused(argv, nested.module)

    @pytest.mark.parametrize("gate", _EVERY)
    @pytest.mark.parametrize("layout", _LAYOUTS)
    def test_runs_from_inside_it(
        self,
        space: Workspace,
        layout: str,
        gate: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        nested = Nested(space, layout)
        before = space.state()
        monkeypatch.chdir(nested.root)
        source = "src/pkg" if layout == "worktree" else "."
        ran = space.run(gate, "rebaseline", source, "--reason", "r")
        assert ran.code == 0, ran
        nested.commit()
        ran = space.run(gate, "check", source, "--base-ref", "HEAD")
        assert ran.code == 0, ran
        monkeypatch.chdir(space.repo.root)
        assert space.state() == before

    @pytest.mark.parametrize("gate", _EVERY)
    def test_the_refusal_says_it_is_nested(self, space: Workspace, gate: str) -> None:
        nested = Nested(space, "repository")
        source = Path(nested.module).parent.as_posix()
        assert _NOTE in space.run(gate, "update", source).err

    @pytest.mark.parametrize("gate", _EVERY)
    def test_a_plain_outside_refusal_does_not(
        self, space: Workspace, gate: str
    ) -> None:
        ran = space.run(gate, "update", str(space.outside))
        assert ran.code == 2, ran
        assert _NOTE not in ran.err, ran

    def test_an_empty_git_directory_is_no_repository(self, space: Workspace) -> None:
        (space.repo.root / "src/pkg/.git").mkdir()
        assert space.run("oo", "update", "src/pkg").code == 0


@pytest.fixture
def locked(space: Workspace) -> Iterator[Path]:
    """Yield an outside file under a directory that cannot be searched."""
    directory = space.outside.parent / "locked"
    directory.mkdir()
    (directory / "x.py").write_text(_MODULE)
    directory.chmod(0)
    yield directory / "x.py"
    directory.chmod(0o755)


class TestUnanswerablePaths:
    """A path the file system will not answer for stops the run by name."""

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can search any directory")
    @pytest.mark.parametrize("gate", _EVERY)
    def test_unstatable_named_file_from_a_subdirectory(
        self,
        space: Workspace,
        locked: Path,
        gate: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        space.seed()
        (space.repo.root / "src/links").mkdir()
        (space.repo.root / "src/links/x.py").symlink_to(locked)
        monkeypatch.chdir(space.repo.root / "src")
        relax = ("relax", "pkg", "--file", "links/x.py", "--justify", "r")
        self._stops(space, (gate, *relax))
        if gate in _METRIC:
            named = ("--file", "pkg/own.py", "--file", "links/x.py")
            argv = (gate, "rebaseline", "pkg", *named, "--reason", "r")
            self._stops(space, argv)

    @pytest.mark.parametrize("gate", _EVERY)
    def test_named_file_that_is_a_link_loop(self, space: Workspace, gate: str) -> None:
        space.seed()
        (space.repo.root / "loop").symlink_to("loop")
        relax = ("relax", "src/pkg", "--file", "loop", "--justify", "r")
        self._stops(space, (gate, *relax))

    @pytest.mark.parametrize("gate", (*_EVERY, "layers"))
    def test_source_that_is_a_link_loop(self, space: Workspace, gate: str) -> None:
        (space.repo.root / "src/loop").symlink_to("loop")
        self._stops(space, (gate, "update", "src/loop"))

    @staticmethod
    def _stops(space: Workspace, argv: tuple[str, ...]) -> None:
        before = space.state()
        ran = space.run(*argv)
        assert ran.code == 2, ran
        assert "incomplete scan: cannot tell whether" in ran.err, ran
        assert space.state() == before


class TestAbsentName:
    """A name not on disk is inside only if every reading of it is."""

    @pytest.mark.parametrize("gate", _METRIC)
    def test_outside_under_one_reading_refuses(
        self, space: Workspace, gate: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        space.seed()
        monkeypatch.chdir(space.repo.root / "src")
        named = ("--file", "pkg/own.py", "--file", "../elsewhere/pkg/gone.py")
        argv = (gate, "rebaseline", "pkg", *named, "--reason", "r")
        space.refused(argv, "../elsewhere/pkg/gone.py")


@pytest.fixture
def bare(space: Workspace, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    """Return the workspace seen from the directory above ``A``, in no repository."""
    above = space.repo.root.parent
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(above.parent))
    monkeypatch.chdir(above)
    return space


class TestNoRepository:
    """In no repository the working directory bounds the run, checkouts included."""

    @pytest.mark.parametrize("gate", _EVERY)
    def test_source_in_a_checkout_below(self, bare: Workspace, gate: str) -> None:
        ran = bare.run(gate, "update", "A/src/pkg")
        assert ran.code == 0, ran

    @pytest.mark.parametrize("gate", _METRIC)
    def test_named_file_in_a_checkout_below(self, bare: Workspace, gate: str) -> None:
        named = "A/src/pkg/own.py"
        argv = (gate, "rebaseline", "A/src/pkg", "--file", named, "--reason", "r")
        ran = bare.run(*argv)
        assert ran.code == 0, ran

    @pytest.mark.parametrize("gate", _EVERY)
    def test_source_above_is_still_refused(
        self, bare: Workspace, gate: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        inner = bare.outside.parent / "w"
        inner.mkdir()
        monkeypatch.chdir(inner)
        ran = bare.run(gate, "update", "../pkg")
        assert ran.code == 2, ran
        assert "outside the repository" in ran.err, ran
        assert _NOTE not in ran.err, ran
