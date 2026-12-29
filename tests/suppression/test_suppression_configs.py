"""The suppression count reads every ruff config file of the repository.

A count that reads the root ``pyproject.toml`` alone lets a per-file ignore
written anywhere else raise nothing, so the gate passes when it should fail.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.suppression.gateinput import suppression_report
from oo_ratchet.suppression.pyproject import PyprojectError
from tests.programs import program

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
        git_sandbox.write("pkg/.venv/lib/x/ruff.toml", ONE)
        assert _count(git_sandbox) == 0

    def test_a_virtual_environment_is_not_read_without_git(
        self, git_sandbox: GitSandbox
    ) -> None:
        project = git_sandbox.root / "plain"
        git_sandbox.write("plain/pkg/__init__.py", "")
        git_sandbox.write("plain/pkg/env/pyvenv.cfg", "")
        git_sandbox.write("plain/pkg/env/ruff.toml", TWO)
        git_sandbox.write("plain/pkg/sub/ruff.toml", ONE)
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


class TestExtendRefusals:
    """An ``extend`` the base could not be read the same way fails the gate."""

    @pytest.mark.parametrize(
        ("written", "target"),
        [
            ("nope.toml", "nope.toml"),
            ("ignored/base.toml", "ignored/base.toml"),
            ("nested/base.toml", "nested/base.toml"),
            ("../outside.toml", "../outside.toml"),
            ("$OO_UNSET_VAR/base.toml", "$OO_UNSET_VAR/base.toml"),
            ("${OO_UNSET_VAR}/base.toml", "${OO_UNSET_VAR}/base.toml"),
            ("${OO_UNSET_VAR:-$HOME}/base.toml", "${OO_UNSET_VAR:-$HOME}/base.toml"),
        ],
    )
    def test_a_target_git_does_not_list_is_named(
        self, git_sandbox: GitSandbox, written: str, target: str
    ) -> None:
        git_sandbox.write(".gitignore", "ignored/\n")
        git_sandbox.write("ignored/base.toml", ONE)
        git_sandbox.write("nested/base.toml", ONE)
        subprocess.run(
            [program("git"), "init", "-q", "nested"], check=True, cwd=git_sandbox.root
        )
        git_sandbox.write("ruff.toml", f'extend = "{written}"\n')
        with pytest.raises(PyprojectError) as caught:
            _report(git_sandbox)
        assert "ruff.toml" in str(caught.value)
        assert target in str(caught.value)


class TestExtendExpansion:
    """``extend`` expands variables as ruff does."""

    @pytest.mark.parametrize(
        ("written", "value"),
        [
            ("${OO_DIR:-lint}/base.toml", None),
            ("${OO_DIR:-nope}/base.toml", "lint"),
            ("$OO_DIR/base.toml", "lint"),
            ("${OO_DIR}/base.toml", "lint"),
        ],
    )
    def test_the_named_file_is_counted(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        written: str,
        value: str | None,
    ) -> None:
        monkeypatch.delenv("OO_DIR", raising=False)
        if value is not None:
            monkeypatch.setenv("OO_DIR", value)
        git_sandbox.write("lint/base.toml", ONE)
        git_sandbox.write("ruff.toml", f'extend = "{written}"\n')
        assert _count(git_sandbox) == 1


class TestUnparseable:
    """Ruff cannot honour a file it cannot parse, so below the root it counts 0."""

    @pytest.mark.parametrize("data", [b"name = {{ name }}\n", b"\xff\xfe\n"])
    def test_below_the_root_it_counts_nothing_and_is_named(
        self,
        git_sandbox: GitSandbox,
        caplog: pytest.LogCaptureFixture,
        data: bytes,
    ) -> None:
        path = git_sandbox.write("pkg/{{name}}/pyproject.toml", "")
        path.write_bytes(data)
        assert _count(git_sandbox) == 0
        [warning] = [r for r in caplog.records if r.levelname == "WARNING"]
        assert "pkg/{{name}}/pyproject.toml" in warning.getMessage()

    @pytest.mark.parametrize("name", ["pyproject.toml", "ruff.toml", ".ruff.toml"])
    def test_at_the_root_it_fails(self, git_sandbox: GitSandbox, name: str) -> None:
        git_sandbox.write(name, "not toml =")
        with pytest.raises(PyprojectError, match=name):
            _report(git_sandbox)


class TestRuffReadsWhatTomllibRefuses:
    """A file that may carry an ignore is never counted as 0."""

    def test_a_byte_order_mark_is_counted(self, git_sandbox: GitSandbox) -> None:
        git_sandbox.write("pkg/ruff.toml", "").write_bytes(
            b"\xef\xbb\xbf" + ONE.encode()
        )
        assert _count(git_sandbox) == 1

    @pytest.mark.parametrize(
        ("name", "text"),
        [
            (
                "pkg/ruff.toml",
                '[lint]\nper-file-ignores = {\n  "a" = ["D"],\n}\n',
            ),
            ("pkg/{{n}}/pyproject.toml", "name = {{ n }}\n# per-file-ignores\n"),
            ("pkg/ruff.toml", 'extend = "a.toml"\nname = {{ n }}\n'),
        ],
    )
    def test_an_unparsed_config_that_may_carry_an_ignore_fails(
        self, git_sandbox: GitSandbox, name: str, text: str
    ) -> None:
        git_sandbox.write(name, text)
        with pytest.raises(PyprojectError) as caught:
            _report(git_sandbox)
        assert name in str(caught.value)
        assert "ruff may read it" in str(caught.value)


class TestSparseCheckout:
    """A committed config that is not checked out still counts."""

    @pytest.mark.parametrize("kind", ["file", "symlink"])
    def test_the_index_is_read(self, git_sandbox: GitSandbox, kind: str) -> None:
        git_sandbox.write("pkg/__init__.py", "")
        if kind == "symlink":
            git_sandbox.write("pkg/other/real.toml", TWO)
            (git_sandbox.root / "pkg/other/ruff.toml").symlink_to("real.toml")
        else:
            git_sandbox.write("pkg/other/ruff.toml", TWO)
        git_sandbox.commit("base")
        git_sandbox.run_git("sparse-checkout", "set", "--no-cone", "/*", "!/pkg/other/")
        assert not (git_sandbox.root / "pkg/other").exists()
        assert _count(git_sandbox) == 2


def test_a_skip_worktree_config_on_disk_is_read_from_disk(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git_sandbox.write("pkg/__init__.py", "")
    git_sandbox.write("pkg/ruff.toml", ONE)
    base = git_sandbox.commit("base")
    git_sandbox.run_git("update-index", "--skip-worktree", "pkg/ruff.toml")
    more = '[lint.per-file-ignores]\n"tests/*" = ["S101", "D", "T20"]\n'
    git_sandbox.write("pkg/ruff.toml", more)
    assert git_sandbox.run_git("ls-files", "-t", "pkg/ruff.toml").startswith("S ")
    monkeypatch.chdir(git_sandbox.root)
    code = dispatch(["suppressions", "check", "pkg", "--base-ref", base])
    out = capsys.readouterr()
    assert code == 1, out
    assert "increased by 2" in out.out


@pytest.mark.parametrize("kind", ["file", "symlink"])
def test_an_ignored_root_pyproject_is_still_read(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str,
) -> None:
    git_sandbox.write("pkg/__init__.py", "")
    git_sandbox.write(".gitignore", "pyproject.toml\nlocal/\n")
    base = git_sandbox.commit("base")
    if kind == "symlink":
        git_sandbox.write("local/real.toml", ROOT_PYPROJECT)
        (git_sandbox.root / "pyproject.toml").symlink_to("local/real.toml")
    else:
        git_sandbox.write("pyproject.toml", ROOT_PYPROJECT)
    monkeypatch.chdir(git_sandbox.root)
    code = dispatch(["suppressions", "check", "pkg", "--base-ref", base])
    out = capsys.readouterr()
    assert code == 1, out
    assert "increased by 1" in out.out


def test_an_extended_file_a_config_links_to_still_counts(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git_sandbox.write("pkg/__init__.py", "")
    git_sandbox.write("base.toml", ONE)
    git_sandbox.write("ruff.toml", 'extend = "base.toml"\n')
    (git_sandbox.root / "pkg/ruff.toml").symlink_to("../base.toml")
    base = git_sandbox.commit("base")
    git_sandbox.write("base.toml", TWO)
    monkeypatch.chdir(git_sandbox.root)
    code = dispatch(["suppressions", "check", "pkg", "--base-ref", base])
    out = capsys.readouterr()
    assert code == 1, out
    assert "Baseline total: 1" in out.out
    assert "Current total:  2" in out.out
    assert "increased by 1" in out.out


def test_colliding_names_add_up(git_sandbox: GitSandbox) -> None:
    git_sandbox.write(
        "pyproject.toml",
        '[tool.ruff.lint.per-file-ignores]\n"ruff.toml:tests/*" = ["E501"]\n',
    )
    git_sandbox.write("ruff.toml", TWO)
    assert _count(git_sandbox) == 3


class TestScope:
    """Only a config that can govern a file of the scanned source counts."""

    def _named(self, sandbox: GitSandbox, source: str) -> set[str]:
        sandbox.write("src/pkg/__init__.py", "")
        report = suppression_report(sandbox.root / source, sandbox.root)
        return set(report.by_file)

    @pytest.mark.parametrize("name", ["spikes/x/ruff.toml", "src/other/pyproject.toml"])
    def test_a_sibling_tree_is_neither_counted_nor_parsed(
        self, git_sandbox: GitSandbox, name: str
    ) -> None:
        git_sandbox.write(name, ROOT_PYPROJECT)
        assert self._named(git_sandbox, "src/pkg") == set()
        git_sandbox.write(name, "broken per-file-ignores")
        assert self._named(git_sandbox, "src/pkg") == set()

    @pytest.mark.parametrize(
        "name",
        ["ruff.toml", "src/ruff.toml", "src/pkg/ruff.toml", "src/pkg/a/b/ruff.toml"],
    )
    def test_an_ancestor_or_inner_config_counts(
        self, git_sandbox: GitSandbox, name: str
    ) -> None:
        git_sandbox.write(name, ONE)
        assert self._named(git_sandbox, "src/pkg") == {f"{name}:tests/*"}

    def test_a_single_file_is_governed_by_its_ancestors(
        self, git_sandbox: GitSandbox
    ) -> None:
        git_sandbox.write("src/pkg/ruff.toml", ONE)
        git_sandbox.write("src/pkg/a/ruff.toml", ONE)
        assert self._named(git_sandbox, "src/pkg/__init__.py") == {
            "src/pkg/ruff.toml:tests/*"
        }

    def test_an_extended_file_in_a_sibling_tree_counts(
        self, git_sandbox: GitSandbox
    ) -> None:
        git_sandbox.write("spikes/x/ruff.toml", ONE)
        git_sandbox.write("src/ruff.toml", 'extend = "../spikes/x/ruff.toml"\n')
        assert self._named(git_sandbox, "src/pkg") == {"spikes/x/ruff.toml:tests/*"}

    def test_a_sibling_config_may_change_between_base_and_tree(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        git_sandbox.write("src/pkg/__init__.py", "")
        git_sandbox.write("src/ruff.toml", ONE)
        base = git_sandbox.commit("base")
        git_sandbox.write("spikes/x/ruff.toml", TWO)
        monkeypatch.chdir(git_sandbox.root)
        argv = ["suppressions", "check", "src/pkg", "--base-ref", base]
        assert dispatch(argv) == 0, capsys.readouterr()
        assert "Current total:  1" in capsys.readouterr().out


@pytest.mark.parametrize("target", ["shared/ruff.toml", "pkg/a/ruff.toml"])
def test_each_listed_name_of_one_file_counts(
    git_sandbox: GitSandbox, target: str
) -> None:
    git_sandbox.write(target, ONE)
    git_sandbox.write("pkg/b/x.py", "")
    (git_sandbox.root / "pkg/b/ruff.toml").symlink_to(git_sandbox.root / target)
    (git_sandbox.root / "pkg/c").mkdir()
    (git_sandbox.root / "pkg/c/ruff.toml").symlink_to(git_sandbox.root / target)
    names = set(_report(git_sandbox).by_file)
    assert {"pkg/b/ruff.toml:tests/*", "pkg/c/ruff.toml:tests/*"} <= names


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
        git_sandbox.write("a/ruff.toml", TWO)
        base = git_sandbox.commit("base")
        monkeypatch.chdir(git_sandbox.root)
        argv = ["suppressions", "check", "a/ns", "b/ns", "--namespace", "ns"]
        assert dispatch([*argv, "--base-ref", base]) == 0, capsys.readouterr()
        assert "Current total:  2" in capsys.readouterr().out


LINKED = 'extend = "lk/base.toml"\n'


class TestUnchangedTree:
    """The base lists the same configs as the work tree, so nothing rises."""

    @pytest.mark.parametrize(
        ("files", "links"),
        [
            ({"ruff.toml": 'extend = "lint/base.cfg"\n', "lint/base.cfg": ONE}, {}),
            ({"ruff.toml": LINKED, "real/base.toml": ONE}, {"lk": "real"}),
            (
                {"ruff.toml": 'extend = "base.toml"\n', "real/base.toml": ONE},
                {"base.toml": "real/base.toml"},
            ),
            ({"cfg/ruffcfg": ONE}, {"pkg/ruff.toml": "../cfg/ruffcfg"}),
            ({"pkg/t/ruff.toml": ONE, ".gitattributes": "pkg/t/ export-ignore\n"}, {}),
            ({"ruff.toml": 'extend = "{root}/lint/x.cfg"\n', "lint/x.cfg": ONE}, {}),
            ({"pkg/env/pyvenv.cfg": "", "pkg/env/ruff.toml": ONE}, {}),
            ({":(x)y.toml": "", "pkg/a[b]/ruff.toml": ONE}, {}),
            (
                {
                    "pkg/{{n}}/pyproject.toml": "name = {{ n }}\n",
                    "ruff.toml": ONE,
                },
                {},
            ),
        ],
        ids=[
            "no-toml-suffix",
            "linked-directory",
            "linked-file",
            "linked-config",
            "export-ignore",
            "absolute-extend",
            "tracked-venv",
            "pathspec-magic",
            "unparseable-template",
        ],
    )
    def test_check_passes(
        self,
        git_sandbox: GitSandbox,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        files: dict[str, str],
        links: dict[str, str],
    ) -> None:
        git_sandbox.write("pkg/__init__.py", "")
        for name, text in files.items():
            git_sandbox.write(name, text.replace("{root}", str(git_sandbox.root)))
        for name, target in links.items():
            (git_sandbox.root / name).symlink_to(target)
        base = git_sandbox.commit("base")
        monkeypatch.chdir(git_sandbox.root)
        code = dispatch(["suppressions", "check", "pkg", "--base-ref", base])
        out = capsys.readouterr()
        assert code == 0, out
        assert "Current total:  1" in out.out
