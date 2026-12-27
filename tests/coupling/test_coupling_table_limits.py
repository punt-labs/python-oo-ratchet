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


def _mean(path: str, value: float) -> _Row:
    return {"file": path, "avg_lcom": value}


def _mean_line(rows: list[_Row], caps: dict[str, dict[str, float]]) -> list[str]:
    table = CouplingReport(CouplingScorer(rows, (), caps)).render_table()
    return next(line for line in table if line.startswith("avg_lcom")).split()


def test_the_mean_leaves_out_a_file_with_a_cap_of_its_own() -> None:
    rows = [_mean("capped.py", 0.9), _mean("a.py", 0.2), _mean("b.py", 0.4)]
    caps = {"capped.py": {"avg_lcom": 0.95}}
    assert _mean_line(rows, caps) == ["avg_lcom", "0.30", "<=", "0.8", "PASS"]


def test_a_file_over_its_cap_is_shown_beside_that_cap() -> None:
    rows = [_mean("capped.py", 0.97), _mean("a.py", 0.2)]
    caps = {"capped.py": {"avg_lcom": 0.95}}
    assert _mean_line(rows, caps) == ["avg_lcom", "0.97", "<=", "0.95", "FAIL", "*"]
