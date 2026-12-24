"""Unit tests for the scorer's file enumeration and path normalization."""

from __future__ import annotations

from pathlib import Path

import pytest

from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.oo.tree import Scorer

GOOD = '''from __future__ import annotations


class Widget:
    """A widget."""

    _n: int

    def __new__(cls, n: int) -> "Widget":
        self = super().__new__(cls)
        self._n = n
        return self

    def label(self) -> str:
        return "pos"
'''

BROKEN = "def oops(:\n    pass\n"


class TestEnumeration:
    """The scorer's own file set drives completeness (S6)."""

    def test_dotfiles_and_parse_errors_excluded_from_files(
        self, tmp_path: Path
    ) -> None:
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "good.py").write_text(GOOD)
        (sub / ".hidden.py").write_text(GOOD)
        (sub / "broken.py").write_text(BROKEN)
        scorer = Scorer(sub, tmp_path)
        assert scorer.files == {"sub/good.py"}

    def test_parse_error_recorded_in_results(self, tmp_path: Path) -> None:
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "broken.py").write_text(BROKEN)
        scorer = Scorer(sub, tmp_path)
        errors = [r for r in scorer.results if "error" in r]
        assert len(errors) == 1

    def test_parse_errors_property_lists_unparseable(self, tmp_path: Path) -> None:
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "good.py").write_text(GOOD)
        (sub / "broken.py").write_text(BROKEN)
        scorer = Scorer(sub, tmp_path)
        assert scorer.parse_errors == {"sub/broken.py"}
        assert scorer.files == {"sub/good.py"}


class TestNormalization:
    """Keys are repo-relative POSIX paths regardless of target spelling."""

    def test_keys_relative_to_repo_root(self, tmp_path: Path) -> None:
        pkg = tmp_path / "src" / "pkg"
        pkg.mkdir(parents=True)
        (pkg / "mod.py").write_text(GOOD)
        scorer = Scorer(pkg, tmp_path)
        assert scorer.files == {"src/pkg/mod.py"}

    def test_single_file_target(self, tmp_path: Path) -> None:
        mod = tmp_path / "mod.py"
        mod.write_text(GOOD)
        scorer = Scorer(mod, tmp_path)
        assert scorer.files == {"mod.py"}


def test_undecodable_file_stops_the_scan(tmp_path: Path) -> None:
    """A non-UTF-8 file was not measured: the scan is incomplete, named."""
    (tmp_path / "good.py").write_text("from __future__ import annotations\n")
    (tmp_path / "bad.py").write_bytes(b"x = '\xff\xfe'\n")
    with pytest.raises(IncompleteScanError, match=r"bad\.py: not UTF-8"):
        Scorer(tmp_path, tmp_path)


def test_a_syntax_error_raised_while_counting_is_an_error_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line counter tokenizes the source; a SyntaxError there is a row too."""

    def refuse(*_: object) -> dict[str, float | int]:
        raise SyntaxError("cannot tokenize")

    monkeypatch.setattr("oo_ratchet.oo.tree.module_metrics", refuse)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "good.py").write_text(GOOD, encoding="utf-8")
    scorer = Scorer(tmp_path / "pkg", tmp_path)
    assert scorer.results == [{"file": "pkg/good.py", "error": "cannot tokenize"}]
