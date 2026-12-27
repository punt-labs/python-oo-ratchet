"""How the scorer aggregates rows and grades them under per-file caps."""

from __future__ import annotations

import pytest

from oo_ratchet.coupling.scorer import CouplingScorer

type _Row = dict[str, float | int | str]


def _row(path: str, metric: str, value: float) -> _Row:
    return {"file": path, metric: value}


def _scorer(
    rows: list[_Row], caps: dict[str, dict[str, float]] | None = None
) -> CouplingScorer:
    return CouplingScorer(rows, (), caps)


def test_summary_takes_the_maximum_or_the_mean_of_clean_rows() -> None:
    rows: list[_Row] = [
        {"file": "a.py", "avg_lcom": 0.1, "max_lcom": 0.2},
        {"file": "b.py", "avg_lcom": 0.2, "max_lcom": 0.7},
        {"file": "c.py", "avg_lcom": 0.2},
        {"file": "bad.py", "error": "syntax", "avg_lcom": 9.0, "max_lcom": 9.0},
    ]
    assert _scorer(rows).summary == {"max_lcom": 0.7, "avg_lcom": 0.167}


def test_no_rows_have_no_summary_and_no_grades() -> None:
    assert _scorer([]).summary == {}
    assert _scorer([]).grades == {}


@pytest.mark.parametrize(
    ("metric", "capped", "rest", "cap", "grade"),
    [
        ("max_lcom", [0.9], [0.8], 0.9, "PASS"),
        ("max_lcom", [0.95], [0.8], 0.9, "FAIL"),
        ("max_lcom", [0.9], [0.8, 0.81], 0.9, "FAIL"),
        ("avg_lcom", [0.9], [], 0.9, "PASS"),
        ("avg_lcom", [0.9], [0.4, 0.6], 0.9, "PASS"),
        ("avg_lcom", [0.9], [0.8, 0.81], 0.9, "FAIL"),
        ("avg_lcom", [0.95], [0.1], 0.9, "FAIL"),
        ("avg_lcom", [], [0.4, 0.6], 0.9, "PASS"),
        ("avg_lcom", [], [0.8, 0.801], 0.9, "PASS"),
        ("avg_lcom", [], [0.8, 0.802], 0.9, "FAIL"),
    ],
)
def test_a_capped_file_answers_to_its_cap_and_the_rest_to_the_target(
    metric: str, capped: list[float], rest: list[float], cap: float, grade: str
) -> None:
    rows = [_row(f"capped{i}.py", metric, v) for i, v in enumerate(capped)]
    rows += [_row(f"rest{i}.py", metric, v) for i, v in enumerate(rest)]
    caps = {f"capped{i}.py": {metric: cap} for i in range(len(capped))}
    assert _scorer(rows, caps).grades == {metric: grade}
