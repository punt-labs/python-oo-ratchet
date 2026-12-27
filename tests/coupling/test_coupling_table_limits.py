"""The coupling table shows a value beside the limit of the file that has it."""

from __future__ import annotations

from oo_ratchet.coupling.report import CouplingReport
from oo_ratchet.coupling.scorer import CouplingScorer

type _Row = dict[str, float | int | str]


def _line(rows: list[_Row], metric: str) -> list[str]:
    table = CouplingReport(CouplingScorer(rows, ())).render_table()
    return next(line for line in table if line.startswith(metric)).split()


def _row(path: str, imports: int) -> _Row:
    return {"file": path, "efferent_coupling": imports}


def test_a_main_module_is_shown_beside_its_own_limit() -> None:
    rows = [_row("src/pkg/__main__.py", 13), _row("src/pkg/a.py", 4)]
    assert _line(rows, "efferent_coupling") == [
        "efferent_coupling",
        "13.00",
        "<=",
        "20",
        "PASS",
    ]


def test_a_failing_file_is_shown_before_a_larger_one_that_passes() -> None:
    rows = [_row("src/pkg/__main__.py", 13), _row("src/pkg/a.py", 11)]
    assert _line(rows, "efferent_coupling") == [
        "efferent_coupling",
        "11.00",
        "<=",
        "10",
        "FAIL",
        "*",
    ]


def test_an_ordinary_tree_reads_as_before() -> None:
    rows = [_row("src/pkg/a.py", 4), _row("src/pkg/b.py", 9)]
    assert _line(rows, "efferent_coupling") == [
        "efferent_coupling",
        "9.00",
        "<=",
        "10",
        "PASS",
    ]
