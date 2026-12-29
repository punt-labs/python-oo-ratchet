"""The suppression count reads every ruff config file of the repository.

A count that reads the root ``pyproject.toml`` alone lets a per-file ignore
written anywhere else raise nothing, so the gate passes when it should fail.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.suppression.gateinput import suppression_report
from oo_ratchet.suppression.pyproject import PyprojectError

if TYPE_CHECKING:
    from oo_ratchet.suppression.report import SuppressionReport
    from tests.conftest import GitSandbox

ONE = '[lint.per-file-ignores]\n"tests/*" = ["S101"]\n'
TWO = '[lint.per-file-ignores]\n"tests/*" = ["S101", "D"]\n'
ROOT_PYPROJECT = '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101"]\n'


def _report(sandbox: GitSandbox) -> SuppressionReport:
    sandbox.write("pkg/__init__.py", "")
    return suppression_report(sandbox.root / "pkg", sandbox.root)


def _count(sandbox: GitSandbox) -> int:
    return _report(sandbox).by_category["per_file_ignores"]


class TestConfigFiles:
    def test_a_root_ruff_toml_is_counted(self, git_sandbox: GitSandbox) -> None:
        git_sandbox.write("ruff.toml", TWO)
        report = _report(git_sandbox)
        assert report.by_category["per_file_ignores"] == 2
        assert report.by_file == {"ruff.toml:tests/*": {"per_file_ignores": 2}}

    @pytest.mark.parametrize(
        ("name", "text"),
        [
            (".ruff.toml", ONE),
            ("pkg/ruff.toml", ONE),
            ("pkg/pyproject.toml", ROOT_PYPROJECT),
            ("ruff.toml", '[per-file-ignores]\n"tests/*" = ["S101"]\n'),
        ],
    )
    def test_each_ignore_is_named_with_its_config(
        self, git_sandbox: GitSandbox, name: str, text: str
    ) -> None:
        git_sandbox.write(name, text)
        assert _report(git_sandbox).by_file == {
            f"{name}:tests/*": {"per_file_ignores": 1}
        }

    @pytest.mark.parametrize(
        ("name", "text"),
        [
            ("ruff.toml", '[lint.extend-per-file-ignores]\n"a/*" = ["D"]\n'),
            ("ruff.toml", '[extend-per-file-ignores]\n"a/*" = ["D"]\n'),
            ("pyproject.toml", '[tool.ruff.lint.extend-per-file-ignores]\na = ["D"]\n'),
        ],
    )
    def test_extend_per_file_ignores_are_counted(
        self, git_sandbox: GitSandbox, name: str, text: str
    ) -> None:
        git_sandbox.write(name, text)
        assert _count(git_sandbox) == 1

    @pytest.mark.parametrize("key", ["per-file-ignores", "extend-per-file-ignores"])
    def test_the_tables_above_lint_in_pyproject_are_counted(
        self, git_sandbox: GitSandbox, key: str
    ) -> None:
        git_sandbox.write("pyproject.toml", f'[tool.ruff.{key}]\n"a/*" = ["D"]\n')
        assert _report(git_sandbox).by_file == {"a/*": {"per_file_ignores": 1}}

    def test_one_pattern_in_both_tables_adds_up(self, git_sandbox: GitSandbox) -> None:
        extra = '[lint.extend-per-file-ignores]\n"tests/*" = ["E501"]\n'
        git_sandbox.write("ruff.toml", ONE + extra)
        assert _count(git_sandbox) == 2

    def test_the_root_pyproject_keeps_its_bare_pattern(
        self, git_sandbox: GitSandbox
    ) -> None:
        git_sandbox.write("pyproject.toml", ROOT_PYPROJECT)
        assert _report(git_sandbox).by_file == {"tests/*": {"per_file_ignores": 1}}

    def test_an_ignored_directory_is_not_read(self, git_sandbox: GitSandbox) -> None:
        git_sandbox.write(".gitignore", ".venv/\n")
        git_sandbox.write(".venv/lib/x/ruff.toml", ONE)
        assert _count(git_sandbox) == 0

    def test_a_virtual_environment_is_not_read_without_git(
        self, git_sandbox: GitSandbox
    ) -> None:
        project = git_sandbox.root / "plain"
        git_sandbox.write("plain/pkg/__init__.py", "")
        git_sandbox.write("plain/env/pyvenv.cfg", "")
        git_sandbox.write("plain/env/ruff.toml", TWO)
        git_sandbox.write("plain/sub/ruff.toml", ONE)
        report = suppression_report(project / "pkg", project)
        assert report.by_category["per_file_ignores"] == 1


class TestExtend:
    def test_an_extended_file_is_counted_once(self, git_sandbox: GitSandbox) -> None:
        git_sandbox.write("lint/base.toml", TWO)
        git_sandbox.write("ruff.toml", 'extend = "lint/base.toml"\n')
        git_sandbox.write("pkg/ruff.toml", 'extend = "../lint/base.toml"\n')
        assert _report(git_sandbox).by_file == {
            "lint/base.toml:tests/*": {"per_file_ignores": 2}
        }

    def test_extending_a_listed_config_does_not_count_it_twice(
        self, git_sandbox: GitSandbox
    ) -> None:
        git_sandbox.write("ruff.toml", TWO)
        git_sandbox.write("pkg/ruff.toml", 'extend = "../ruff.toml"\n')
        assert _count(git_sandbox) == 2

    def test_a_pyproject_extend_and_a_cycle_end(self, git_sandbox: GitSandbox) -> None:
        git_sandbox.write("pyproject.toml", '[tool.ruff]\nextend = "base.toml"\n')
        git_sandbox.write("base.toml", 'extend = "pyproject.toml"\n' + ONE)
        assert _count(git_sandbox) == 1

    def test_a_file_outside_the_repository_is_not_read(
        self, git_sandbox: GitSandbox
    ) -> None:
        project = git_sandbox.root / "plain"
        git_sandbox.write("outside.toml", TWO)
        git_sandbox.write("plain/pkg/__init__.py", "")
        git_sandbox.write("plain/ruff.toml", 'extend = "../outside.toml"\n')
        report = suppression_report(project / "pkg", project)
        assert report.by_category["per_file_ignores"] == 0


class TestFailClosed:
    @pytest.mark.parametrize(
        "text",
        [
            "not toml =",
            '[lint]\nper-file-ignores = "oops"\n',
            '[lint.extend-per-file-ignores]\n"a.py" = "E501"\n',
            "extend = 3\n",
        ],
    )
    def test_a_broken_config_raises(self, git_sandbox: GitSandbox, text: str) -> None:
        git_sandbox.write("pkg/ruff.toml", text)
        with pytest.raises(PyprojectError, match="ruff"):
            _report(git_sandbox)


class TestCheckAgainstBase:
    """The base commit is read by the same rule as the work tree."""

    def _check(
        self,
        sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        base: str,
    ) -> int:
        monkeypatch.chdir(sandbox.root)
        argv = ["suppressions", "check", "pkg", "--base-ref", base]
        return dispatch(argv)

    def _base(self, sandbox: GitSandbox) -> str:
        sandbox.write("pkg/__init__.py", "")
        sandbox.write("ruff.toml", 'extend = "lint/base.toml"\n' + ONE)
        sandbox.write("lint/base.toml", ONE)
        sandbox.write("pkg/sub/.ruff.toml", ONE)
        return sandbox.commit("base")

    def test_the_same_count_on_both_sides_passes(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = self._base(git_sandbox)
        code = self._check(git_sandbox, monkeypatch, base)
        assert code == 0, capsys.readouterr()

    def test_one_more_ignore_fails_naming_the_config(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        base = self._base(git_sandbox)
        git_sandbox.write("lint/base.toml", TWO)
        code = self._check(git_sandbox, monkeypatch, base)
        assert code == 1
        assert "lint/base.toml:tests/*" in capsys.readouterr().out

    def test_a_namespace_scan_reads_the_base_configs_too(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        git_sandbox.write("a/ns/one.py", "")
        git_sandbox.write("b/ns/two.py", "")
        git_sandbox.write("tools/ruff.toml", TWO)
        base = git_sandbox.commit("base")
        monkeypatch.chdir(git_sandbox.root)
        argv = ["suppressions", "check", "a/ns", "b/ns", "--namespace", "ns"]
        assert dispatch([*argv, "--base-ref", base]) == 0, capsys.readouterr()
        assert "Current total:  2" in capsys.readouterr().out
