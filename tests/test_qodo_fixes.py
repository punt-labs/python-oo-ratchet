"""Regressions for the Qodo review findings on PR #1."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.adapters.formats import AuditFormat
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.snapshot import Snapshot
from oo_ratchet.core.adapters.statefiles import (
    OO_AUDIT,
    OO_BASELINE,
    SUPPRESSION_AUDIT,
    SUPPRESSION_BASELINE,
    SUPPRESSION_RELAX,
)
from oo_ratchet.core.adapters.tallyrepo import TallyRepo
from oo_ratchet.core.domain.errors import GitError, IncompleteScanError, StateError
from oo_ratchet.core.domain.tallies import Tally
from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.packagemodules import PackageModules
from oo_ratchet.oo.tree import Scorer
from oo_ratchet.source_set import Source
from oo_ratchet.suppression.gateinput import suppression_report
from oo_ratchet.suppression.patterns import FileSuppressions

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

_SRC = (
    "from __future__ import annotations\n\n\n"
    "class Thing:\n"
    "    def name(self) -> str:\n"
    '        return "thing"\n'
)


def _imports(source: str, own: str, *, is_package: bool = False) -> set[str]:
    modules = frozenset({"sub", "sub.x", "other"})
    resolver = ImportResolver(
        own, PackageModules(modules, "pkg", flat=False), is_package=is_package
    )
    return resolver.internal_imports(ast.parse(source))


class TestImportResolution:
    def test_absolute_from_import_resolves_the_imported_module(self) -> None:
        assert _imports("from pkg.sub import x\n", "other") == {"sub", "sub.x"}
        assert _imports("from pkg import sub\n", "other") == {"sub"}

    def test_relative_imports_in_package_init_resolve_against_the_package(
        self,
    ) -> None:
        assert _imports("from . import x\n", "sub", is_package=True) == {"sub.x"}
        assert _imports("from .x import y\n", "sub", is_package=True) == {"sub.x"}


def test_scanner_honors_a_coding_cookie(tmp_path: Path) -> None:
    src = tmp_path / "latin.py"
    src.write_bytes(b"# -*- coding: latin-1 -*-\nx = '\xe9'  # noqa\n")
    assert suppression_report(src, tmp_path).total == 1


@pytest.mark.parametrize(
    ("parse", "error"),
    [(AuditFormat.decode, StateError)],
)
def test_non_object_audit_line_is_a_controlled_audit_error(
    parse: object, error: type[Exception]
) -> None:
    assert callable(parse)
    with pytest.raises(error):
        parse("[]")


def test_single_file_target_records_an_error_row(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text("def broken(:\n")
    results = Scorer(bad, tmp_path).results
    assert len(results) == 1
    assert "error" in results[0]


def test_undecodable_single_file_target_stops_the_scan(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_bytes(b"\xff\xfe x = 1\n")
    with pytest.raises(IncompleteScanError, match="not UTF-8"):
        Scorer(bad, tmp_path)


@pytest.mark.parametrize(
    ("source", "category", "count"),
    [
        ("# type: ignore\nx = 1\n", "file_level", 1),
        ("# ruff: noqa\nx = 1\n", "file_level", 1),
        ('"""Doc."""\n# mypy: ignore-errors\n', "file_level", 1),
        ("x = 1  # type: ignore\n", "file_level", 0),
        ("x = 1  # type: ignore\n", "type_ignore", 1),
        ("# pylint: skip-file\nx = 1\n", "file_level", 1),
        ("x = 1\n# pylint: disable=invalid-name\ny = 2\n", "file_level", 1),
        ("# pyright: reportAny=false\nx = 1\n", "file_level", 1),
        ("x = 1  # type: ignore  # noqa  # ruff: noqa\n", "type_ignore", 1),
        ("x = 1  # type: ignore  # noqa  # ruff: noqa\n", "noqa", 1),
        ("x = 1  # type: ignore  # noqa  # ruff: noqa\n", "file_level", 1),
    ],
)
def test_file_level_suppressions_are_counted(
    source: str, category: str, count: int
) -> None:
    assert FileSuppressions("m.py", source).count(category) == count


@pytest.mark.parametrize(
    ("gate", "extra"),
    [
        ("oo", ["--allow-no-improvement"]),
        ("coupling", []),
        ("suppressions", []),
    ],
)
def test_tripwire_fails_when_main_has_no_baseline(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    gate: str,
    extra: list[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("README.md", "x\n")
    pre = git_sandbox.commit("pre")
    git_sandbox.write("src/pkg/__init__.py", "")
    git_sandbox.write("src/pkg/thing.py", _SRC)
    git_sandbox.commit("source without baselines")
    args = ["src/pkg", "--base-ref", pre, "--require-base", "--tripwire"]
    assert main([gate, "check", *args, *extra]) == 1


def test_diff_keeps_non_ascii_python_paths(git_sandbox: GitSandbox) -> None:
    git_sandbox.write("README.md", "x\n")
    base = git_sandbox.commit("base")
    git_sandbox.write("src/pkg/\u00f1.py", _SRC)
    git_sandbox.commit("non-ascii module")
    touched = (
        GitRepo(Path(git_sandbox.root), OO_BASELINE, OO_AUDIT)
        .changes_since(base)
        .python_files()
    )
    assert "src/pkg/\u00f1.py" in touched


def test_coupling_update_audits_removed_paths(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("src/pkg/__init__.py", "")
    git_sandbox.write("src/pkg/a.py", _SRC)
    git_sandbox.write("src/pkg/b.py", _SRC)
    args = ["rebaseline", "src/pkg", "--reason", "seed", "--allow-ci-write"]
    assert main(["coupling", *args]) == 0
    base = git_sandbox.commit("base")
    (Path(git_sandbox.root) / "src/pkg/b.py").unlink()
    main(["coupling", "update", "src/pkg", "--base-ref", base, "--allow-ci-write"])
    audit = Path(git_sandbox.root) / ".punt-labs/oo-ratchet/coupling-audit.jsonl"
    last = json.loads(audit.read_text().splitlines()[-1])
    assert last["removed"] == ["src/pkg/b.py"]


def test_suppression_rescan_of_dot_target_keys_like_the_live_scan(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("pkg/a.py", "x = 1  # noqa\n")
    base = git_sandbox.commit("base")

    def scan(target: Source, project: Path, configs: Snapshot) -> Tally:
        report = suppression_report(target, project, configs)
        return Tally(report.by_category, report.by_file)

    git = GitRepo(Path(), SUPPRESSION_BASELINE, SUPPRESSION_AUDIT)
    history = TallyRepo(git, Path(), Path(), scan, SUPPRESSION_RELAX)
    rescanned = history.tally_at(base)
    assert rescanned is not None
    assert set(rescanned.by_file) == set(suppression_report(Path(), Path()).by_file)


def test_root_init_relative_import_keeps_the_submodule_edge() -> None:
    modules = frozenset({"__init__", "sub", "sub.mod"})
    resolver = ImportResolver(
        "__init__", PackageModules(modules, "pkg", flat=False), is_package=True
    )
    tree = ast.parse("from .sub.mod import X\n")
    assert resolver.internal_imports(tree) == {"sub.mod"}


def test_scanner_counts_non_latin_cookie_files(tmp_path: Path) -> None:
    src = tmp_path / "sjis.py"
    src.write_bytes(
        "# -*- coding: shift_jis -*-\nx = '\u8868'  # noqa\n".encode("shift_jis")
    )
    counts = suppression_report(src, tmp_path)
    assert counts.total == 1


def test_unscorable_single_file_fails_instead_of_viewing_clean(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("src/pkg/thing.py", _SRC)
    assert (
        main(["oo", "rebaseline", "src/pkg", "--reason", "seed", "--allow-ci-write"])
        == 0
    )
    git_sandbox.write("src/pkg/thing.py", "def broken(:\n")
    target = "src/pkg/thing.py"
    # The view reports the incomplete scan (exit 2); the action refuses the
    # incomplete scan (exit 2) before writing, as for a directory source.
    assert main(["oo", "show", target]) == 2
    capsys.readouterr()
    argv = ["oo", "rebaseline", target, "--reason", "seed", "--allow-ci-write"]
    assert main(argv) == 2
    assert (
        "oo-ratchet oo rebaseline: error: incomplete scan: src/pkg/thing.py"
        " could not be parsed" in capsys.readouterr().err
    )
    assert (
        "src/pkg/thing.py"
        in (
            Path(git_sandbox.root) / ".punt-labs/oo-ratchet/oo-baseline.json"
        ).read_text()
    )


def test_non_utf8_git_output_raises_instead_of_reading_as_absent(
    tmp_path: Path,
) -> None:
    emit = "import sys; sys.stdout.buffer.write(b'src/\\xff.py')"
    with pytest.raises(GitError, match="not valid UTF-8"):
        GitRepo._run([sys.executable, "-c", emit], cwd=tmp_path)


def test_unscorable_single_file_still_shows_log_and_json(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("src/pkg/thing.py", "def broken(:\n")
    assert main(["oo", "log", "src/pkg/thing.py"]) == 0
    capsys.readouterr()
    assert (
        main(["oo", "show", "src/pkg/thing.py", "--json"]) == 2
    )  # unparsed: incomplete
    assert '"error"' in capsys.readouterr().out
