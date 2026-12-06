"""The ``mode`` setting: ``advise`` reports without failing, ``enforce`` is today."""

from __future__ import annotations

import os
from collections.abc import Callable

import pytest

from oo_ratchet.core.domain import goalspec, mode
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.coupling.cli import main as coupling_main
from oo_ratchet.layers.cli import main as layers_main
from oo_ratchet.oo.cli import main as oo_main
from oo_ratchet.suppression.cli import main as suppression_main
from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

GATES: dict[str, Callable[[list[str] | None], int]] = {
    "oo": oo_main,
    "coupling": coupling_main,
    "suppressions": suppression_main,
    "layers": layers_main,
}
HEADER = "from __future__ import annotations\n\n"
# One regression per gate, made after a committed baseline.
BEFORE = {
    "oo": HEADER + "\n\nclass A:\n    def f(self) -> int:\n        return 1\n",
    "coupling": HEADER + '__all__ = ["x"]\n\nx = 1\n',
    "suppressions": HEADER + "x = 1\n",
}
AFTER = {
    "oo": HEADER
    + "\n\nclass A:\n    def f(self) -> int:\n        return 1\n\n"
    + "    def g(self, a: int, b: int, c: int, d: int, e: int, f: int) -> int:\n"
    + "        return a + b + c + d + e + f\n",
    "coupling": HEADER + '__all__ = ["x", "y", "z"]\n\nx = 1\ny = 2\nz = 3\n',
    "suppressions": HEADER + "x = 1  # noqa: E501\n",
}


def _pyproject(gate: str, mode: str | None) -> str:
    """Return a pyproject whose ``[tool.oo-ratchet.<gate>]`` carries ``mode``."""
    ring = 'domain = ["pkg.a"]\nentry = ["pkg.b"]\n' if gate == "layers" else ""
    set_mode = f"mode = {mode}\n" if mode is not None else ""
    return f"[tool.oo-ratchet.{gate}]\n{ring}{set_mode}"


def _argv(gate: str, base: str) -> list[str]:
    if gate == "layers":
        return ["src/pkg", "--check", "--base-ref", base]
    return ["src/pkg", "--check", "--base-ref", base, "--require-base"]


BASELINES = {
    "oo": ".punt-labs/oo-ratchet/oo-baseline.json",
    "coupling": ".punt-labs/oo-ratchet/coupling-baseline.json",
    "suppressions": ".punt-labs/oo-ratchet/suppression-baseline.json",
    "layers": ".punt-labs/oo-ratchet/layers-baseline.json",
}


def _regressed(
    sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    gate: str,
    mode: str | None,
    *,
    in_base: bool = True,
) -> str:
    """Commit a baseline, then a regression ``gate --check`` fails; return the base."""
    monkeypatch.chdir(sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    sandbox.write("src/pkg/__init__.py", "")
    if gate == "layers":
        sandbox.write("pyproject.toml", _pyproject(gate, mode))
        sandbox.write("src/pkg/a.py", "import pkg.b\n")
        sandbox.write("src/pkg/b.py", "")
        return sandbox.commit("violation")
    sandbox.write("pyproject.toml", _pyproject(gate, mode if in_base else None))
    sandbox.write("src/pkg/m.py", BEFORE[gate])
    sandbox.commit("source")
    assert GATES[gate](["src/pkg", "--update"]) == 0
    base = sandbox.commit("baseline")
    sandbox.write("pyproject.toml", _pyproject(gate, mode))
    sandbox.write("src/pkg/m.py", AFTER[gate])
    sandbox.commit("regress")
    return base


@pytest.mark.parametrize("gate", list(GATES))
class TestMode:
    """Every gate reads ``[tool.oo-ratchet.<gate>] mode``."""

    def test_default_still_fails(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, None)
        assert GATES[gate](_argv(gate, base)) == 1

    def test_enforce_fails(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"enforce"')
        assert GATES[gate](_argv(gate, base)) == 1

    def test_advise_prints_the_report_and_exits_zero(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"advise"')
        capsys.readouterr()
        assert GATES[gate](_argv(gate, base)) == 0
        assert "FAIL" in capsys.readouterr().out

    @pytest.mark.parametrize("bad", ['"warn"', "true", '""', "1"])
    def test_bad_value_exits_two(
        self,
        gate: str,
        bad: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, bad, in_base=False)
        capsys.readouterr()
        assert GATES[gate](_argv(gate, base)) == 2
        assert "mode" in capsys.readouterr().err


def test_advise_does_not_soften_a_refused_write(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused write still exits 1: advise only softens a ``--check`` verdict."""
    _regressed(git_sandbox, monkeypatch, "suppressions", '"advise"')
    assert suppression_main(["src/pkg", "--update"]) == 1


@pytest.mark.parametrize("gate", list(GATES))
class TestAdviseNeverHidesAMissingAnswer:
    """Advise softens a measured verdict, never a run that could not decide."""

    def test_corrupt_baseline_still_fails(
        self, gate: str, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"advise"')
        git_sandbox.write(BASELINES[gate], "{not json")
        git_sandbox.commit("corrupt")
        assert GATES[gate](_argv(gate, base)) == 1

    def test_unresolvable_required_base_still_fails(
        self, gate: str, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _regressed(git_sandbox, monkeypatch, gate, '"advise"')
        argv = ["src/pkg", "--check", "--base-ref", "nope", "--require-base"]
        assert GATES[gate](argv) == 1


@pytest.mark.parametrize("gate", list(GATES))
class TestAChangeCannotSwitchItsOwnGateOff:
    """The mode of the base commit binds; the head's advise waits for the merge."""

    def test_advise_added_with_the_regression_still_fails(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        if gate == "layers":
            monkeypatch.chdir(git_sandbox.root)
            git_sandbox.write("src/pkg/__init__.py", "")
            git_sandbox.write("src/pkg/a.py", "")
            git_sandbox.write("src/pkg/b.py", "")
            git_sandbox.write("pyproject.toml", _pyproject(gate, None))
            base = git_sandbox.commit("base")
            git_sandbox.write("src/pkg/a.py", "import pkg.b\n")
            git_sandbox.write("pyproject.toml", _pyproject(gate, '"advise"'))
            git_sandbox.commit("head")
            argv = ["src/pkg", "--check", "--base-ref", base]
        else:
            base = _regressed(git_sandbox, monkeypatch, gate, '"advise"', in_base=False)
            argv = _argv(gate, base)
        capsys.readouterr()
        assert GATES[gate](argv) == 1
        assert "not effective until it is on the base" in capsys.readouterr().out


@pytest.mark.parametrize("gate", ["oo", "suppressions"])
@pytest.mark.parametrize("key", ["mdoe", "Mode", "modes"])
def test_a_misspelled_mode_key_is_an_error(
    gate: str,
    key: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("pyproject.toml", f'[tool.oo-ratchet.{gate}]\n{key} = "advise"\n')
    git_sandbox.write("src/pkg/__init__.py", "")
    git_sandbox.commit("init")
    assert GATES[gate](["src/pkg", "--check"]) == 2
    assert key in capsys.readouterr().err


@pytest.mark.parametrize("gate", list(GATES))
def test_mode_under_the_top_level_table_is_an_error(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("pyproject.toml", '[tool.oo-ratchet]\nmode = "advise"\n')
    git_sandbox.write("src/pkg/__init__.py", "")
    git_sandbox.commit("init")
    assert GATES[gate](["src/pkg", "--check"]) == 2
    assert f"[tool.oo-ratchet.{gate}]" in capsys.readouterr().err


def test_goal_and_the_gates_share_one_mode() -> None:
    assert goalspec.parse_mode("advise", "x") is mode.Mode.ADVISE
    with pytest.raises(goalspec.GoalConfigError, match="mode must be"):
        goalspec.parse_mode("warn", "[tool.oo-ratchet.goal]")


@pytest.mark.parametrize("base_mode", [None, '"advise"'])
@pytest.mark.parametrize("gate", list(GATES))
def test_a_symlinked_pyproject_cannot_switch_the_gate_off(
    gate: str,
    base_mode: str | None,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """A head pyproject that links outside the repo is enforced, not trusted.

    With an advisory base, only the trust check keeps the exit code at 1.
    """
    base = _regressed(git_sandbox, monkeypatch, gate, base_mode)
    outside = tmp_path_factory.mktemp("outside") / "pyproject.toml"
    outside.write_text(_pyproject(gate, '"advise"'))
    (git_sandbox.root / "pyproject.toml").unlink()
    (git_sandbox.root / "pyproject.toml").symlink_to(outside)
    git_sandbox.commit("link")
    assert GATES[gate](_argv(gate, base)) == 1


def _subdir_repo(
    sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch, base_sub: str
) -> str:
    """Commit a baseline for ``sub/pkg``; return the base. The root says advise."""
    monkeypatch.chdir(sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    advise = _pyproject("oo", '"advise"')
    sandbox.write("pyproject.toml", advise)
    if base_sub:
        sandbox.write("sub/pyproject.toml", base_sub)
    sandbox.write("sub/pkg/__init__.py", "")
    sandbox.write("sub/pkg/m.py", BEFORE["oo"])
    sandbox.commit("source")
    assert oo_main(["sub/pkg", "--update"]) == 0
    base = sandbox.commit("baseline")
    sandbox.write("sub/pyproject.toml", advise)
    sandbox.write("sub/pkg/m.py", AFTER["oo"])
    sandbox.commit("regress")
    return base


def test_base_mode_is_found_by_walking_up_the_base_tree(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No pyproject in the base's subdirectory: the base's root one (advise) binds."""
    base = _subdir_repo(git_sandbox, monkeypatch, "")
    code = oo_main(["sub/pkg", "--check", "--base-ref", base, "--require-base"])
    assert code == 0


ADVISED = "advise mode: exit 0; enforce mode would exit 1"
HELD = "not effective until it is on the base"


def _layers_head_advises(sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    """Base: no mode. Head: mode = advise and a layer violation."""
    monkeypatch.chdir(sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    sandbox.write("src/pkg/__init__.py", "")
    sandbox.write("src/pkg/a.py", "")
    sandbox.write("src/pkg/b.py", "")
    sandbox.write("pyproject.toml", _pyproject("layers", None))
    sandbox.commit("base")
    sandbox.write("src/pkg/a.py", "import pkg.b\n")
    sandbox.write("pyproject.toml", _pyproject("layers", '"advise"'))
    sandbox.commit("head")


@pytest.mark.parametrize("flags", [[], ["--base-ref", "nope"]])
def test_an_unresolvable_base_cannot_vouch_for_advise(
    flags: list[str],
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _layers_head_advises(git_sandbox, monkeypatch)
    capsys.readouterr()
    assert layers_main(["src/pkg", "--check", *flags]) == 1
    assert HELD in capsys.readouterr().out


@pytest.mark.parametrize("gate", list(GATES))
class TestTheReportSaysWhenItWasSoftened:
    def test_a_softened_failure_is_marked(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"advise"')
        capsys.readouterr()
        assert GATES[gate](_argv(gate, base)) == 0
        assert ADVISED in capsys.readouterr().out

    def test_enforce_is_not_marked(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"enforce"')
        capsys.readouterr()
        assert GATES[gate](_argv(gate, base)) == 1
        assert ADVISED not in capsys.readouterr().out


@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
def test_a_pass_under_advise_is_not_marked(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _regressed(git_sandbox, monkeypatch, gate, '"advise"')
    head = git_sandbox.run_git("rev-parse", "HEAD").strip()
    capsys.readouterr()
    assert GATES[gate](_argv(gate, head)) == 0
    assert ADVISED not in capsys.readouterr().out


def _nested(
    sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    gate: str,
    root_mode: str | None,
    sub_mode: str | None,
) -> str:
    """A package in ``sub/`` with its own pyproject under a root pyproject.

    Both say what they say in the base and in the head. Returns the base.
    """
    monkeypatch.chdir(sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    sandbox.write("sub/pkg/__init__.py", "")
    if gate == "layers":
        sandbox.write("pyproject.toml", f"[tool.oo-ratchet.layers]\n{_set(root_mode)}")
        sandbox.write("sub/pyproject.toml", _pyproject(gate, sub_mode))
        sandbox.write("sub/pkg/a.py", "import pkg.b\n")
        sandbox.write("sub/pkg/b.py", "")
        return sandbox.commit("violation")
    sandbox.write("pyproject.toml", _pyproject(gate, root_mode))
    sandbox.write("sub/pyproject.toml", _pyproject(gate, sub_mode))
    sandbox.write("sub/pkg/m.py", BEFORE[gate])
    sandbox.commit("source")
    assert GATES[gate](["sub/pkg", "--update"]) == 0
    base = sandbox.commit("baseline")
    sandbox.write("sub/pkg/m.py", AFTER[gate])
    sandbox.commit("regress")
    return base


def _set(mode: str | None) -> str:
    return f"mode = {mode}\n" if mode is not None else ""


def _nested_argv(base: str) -> list[str]:
    return ["sub/pkg", "--check", "--base-ref", base, "--require-base"]


@pytest.mark.parametrize("gate", list(GATES))
class TestTheModeComesFromTheFileTheGateReads:
    """oo, coupling and suppressions read the repository root's pyproject;
    layers reads the nearest one above its source."""

    def test_the_other_files_advise_does_not_count(
        self, gate: str, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Advise sits where the gate does not read: the gate stays enforced.
        advise_at_root = gate == "layers"
        base = _nested(
            git_sandbox,
            monkeypatch,
            gate,
            '"advise"' if advise_at_root else None,
            None if advise_at_root else '"advise"',
        )
        assert GATES[gate](_nested_argv(base)) == 1

    def test_the_read_files_advise_counts(
        self, gate: str, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        advise_at_root = gate != "layers"
        base = _nested(
            git_sandbox,
            monkeypatch,
            gate,
            '"advise"' if advise_at_root else None,
            None if advise_at_root else '"advise"',
        )
        assert GATES[gate](_nested_argv(base)) == 0


LAYER_NAMED_MODE = """\
[tool.oo-ratchet.layers.mode]
prefixes = ["a"]
imports = []

[tool.oo-ratchet.layers.other]
prefixes = ["b"]
imports = ["mode"]
"""


class TestALayerNamedMode:
    """A table called ``mode`` under layers is a layer, not the setting."""

    def test_the_layers_gate_runs_it(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(git_sandbox.root)
        git_sandbox.write("pyproject.toml", LAYER_NAMED_MODE)
        git_sandbox.write("src/pkg/__init__.py", "")
        git_sandbox.write("src/pkg/a.py", "")
        git_sandbox.write("src/pkg/b.py", "import pkg.a\n")
        base = git_sandbox.commit("layers")
        capsys.readouterr()
        assert layers_main(["src/pkg", "--check", "--base-ref", base]) == 0
        assert "mode" not in capsys.readouterr().err

    def test_design_and_goal_read_it(self) -> None:
        text = LayerTable.Text(LAYER_NAMED_MODE, "pyproject.toml")
        config = LayerTable.from_text(text).config()
        assert config is not None
        assert "mode" in config.layer_names()


@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
class TestASingleFileTarget:
    """``--check`` on one Python file reads the mode like a directory does."""

    def test_advise_on_base_and_head_softens(
        self,
        gate: str,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"advise"')
        capsys.readouterr()
        argv = ["src/pkg/m.py", "--check", "--base-ref", base, "--require-base"]
        assert GATES[gate](argv) == 0
        assert ADVISED in capsys.readouterr().out

    def test_advise_only_in_the_head_stays_enforced(
        self, gate: str, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        base = _regressed(git_sandbox, monkeypatch, gate, '"advise"', in_base=False)
        argv = ["src/pkg/m.py", "--check", "--base-ref", base, "--require-base"]
        assert GATES[gate](argv) == 1


def _passing(
    sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch, gate: str, mode: str | None
) -> str:
    """Commit a package whose ``--check`` passes; return the base to check against."""
    monkeypatch.chdir(sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    sandbox.write("pyproject.toml", _pyproject(gate, mode))
    sandbox.write("src/pkg/__init__.py", "")
    if gate == "layers":
        sandbox.write("src/pkg/a.py", "")
        sandbox.write("src/pkg/b.py", "import pkg.a\n")
        return sandbox.commit("clean")
    sandbox.write("src/pkg/m.py", BEFORE[gate])
    sandbox.commit("source")
    assert GATES[gate](["src/pkg", "--update"]) == 0
    return sandbox.commit("baseline")


@pytest.mark.parametrize("base_mode", [None, '"advise"'])
@pytest.mark.parametrize("gate", list(GATES))
class TestAnUnreadableConfigIsReported:
    """A pyproject that cannot be read fails the check, in enforce and advise.

    ``oo`` reads no pyproject itself, so the mode lookup reports it (exit 2).
    The other gates read it too and report it themselves (exit 1)."""

    def test_malformed_pyproject_exits_two_naming_the_file(
        self,
        gate: str,
        base_mode: str | None,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = _passing(git_sandbox, monkeypatch, gate, base_mode)
        assert GATES[gate](_argv(gate, base)) == 0
        git_sandbox.write("pyproject.toml", "[[[ not toml")
        git_sandbox.commit("break")
        capsys.readouterr()
        assert GATES[gate](_argv(gate, base)) == (2 if gate == "oo" else 1)
        out = capsys.readouterr()
        assert "pyproject.toml" in out.err + out.out

    def test_unreadable_pyproject_exits_two(
        self,
        gate: str,
        base_mode: str | None,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        if os.geteuid() == 0:
            pytest.skip("root reads every file")
        base = _passing(git_sandbox, monkeypatch, gate, base_mode)
        path = git_sandbox.root / "pyproject.toml"
        path.chmod(0)
        try:
            capsys.readouterr()
            assert GATES[gate](_argv(gate, base)) == (2 if gate == "oo" else 1)
            out = capsys.readouterr()
            assert "pyproject.toml" in out.err + out.out
        finally:
            path.chmod(0o644)


@pytest.mark.parametrize("gate", ["oo", "coupling", "suppressions"])
def test_a_nested_pyproject_the_gate_does_not_read_is_not_an_error(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """These gates read the root's pyproject; a broken nested one is not theirs."""
    base = _passing(git_sandbox, monkeypatch, gate, None)
    git_sandbox.write("src/pkg/pyproject.toml", "[[[ not toml")
    git_sandbox.commit("nested")
    assert GATES[gate](_argv(gate, base)) == 0


NS_RINGS = 'domain = ["ns.a1"]\nentry = ["ns.b1"]\n'


def _namespace_repo(
    sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    *,
    root: tuple[str | None, str | None],
    pkgs: str | None,
) -> list[str]:
    """A configured namespace whose source anchor differs from its config anchor.

    The project (config anchor) is the repository root; the roots' common
    ancestor, the source anchor, is ``pkgs/``. Both hold a pyproject with the
    same rings and a ``mode`` of their own. ``root`` is the root's mode in the
    base and in the head. Returns the layers argv with the base to check.
    """
    monkeypatch.chdir(sandbox.root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    config = '[tool.oo-ratchet]\nnamespace = "ns"\nroots = ["pkgs/a/ns", "pkgs/b/ns"]\n'

    def table(mode: str | None) -> str:
        return f"[tool.oo-ratchet.layers]\n{NS_RINGS}{_set(mode)}"

    sandbox.write("pyproject.toml", config + table(root[0]))
    sandbox.write("pkgs/pyproject.toml", table(pkgs))
    sandbox.write("pkgs/a/ns/a1.py", "import ns.b1\n")
    sandbox.write("pkgs/b/ns/b1.py", "")
    base = sandbox.commit("base")
    sandbox.write("pyproject.toml", config + table(root[1]))
    sandbox.write("NOTES.md", "head\n")
    sandbox.commit("head")
    return ["--namespace", "ns", "--check", "--base-ref", base]


@pytest.mark.parametrize("flag_roots", [True, False])
class TestANamespaceReadsItsConfigAnchor:
    """The layers mode comes from the project (config anchor), not the source anchor."""

    @staticmethod
    def _run(argv: list[str], *, flag_roots: bool) -> int:
        roots = ["pkgs/a/ns", "pkgs/b/ns"] if flag_roots else []
        return layers_main([*roots, *argv])

    def test_the_project_advises_and_the_source_anchor_does_not(
        self,
        *,
        flag_roots: bool,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        argv = _namespace_repo(
            git_sandbox, monkeypatch, root=('"advise"', '"advise"'), pkgs=None
        )
        assert self._run(argv, flag_roots=flag_roots) == 0

    def test_the_source_anchor_advises_and_the_project_does_not(
        self,
        *,
        flag_roots: bool,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        argv = _namespace_repo(
            git_sandbox, monkeypatch, root=(None, None), pkgs='"advise"'
        )
        assert self._run(argv, flag_roots=flag_roots) == 1

    def test_the_projects_advise_waits_for_the_base(
        self,
        *,
        flag_roots: bool,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        argv = _namespace_repo(
            git_sandbox, monkeypatch, root=(None, '"advise"'), pkgs=None
        )
        capsys.readouterr()
        assert self._run(argv, flag_roots=flag_roots) == 1
        assert HELD in capsys.readouterr().out
