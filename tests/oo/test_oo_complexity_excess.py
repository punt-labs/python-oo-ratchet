"""The complexity score of a module sizes the complexity it holds.

It is the sum, over the module's functions, of complexity above 5. Adding or
removing a trivial function does not change it; a class and the function it
wraps score the same.
"""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.oo.metrics import module_metrics
from oo_ratchet.oo.scoring import Scoring
from oo_ratchet.oo.thresholds import OO_METRICS

HEAD = "from __future__ import annotations\n\n"
TRIVIAL = "def noop():\n    return 1\n\n"


def _branches(name: str, count: int) -> str:
    """Return a function of complexity ``count + 1``."""
    tests = "".join(f"    if a == {i}:\n        return {i}\n" for i in range(count))
    return f"def {name}(a):\n{tests}    return -1\n\n"


def _excess(source: str) -> int:
    return int(module_metrics(source, ast.parse(source))["complexity_excess"])


def test_the_average_is_not_a_metric() -> None:
    scores = module_metrics(HEAD, ast.parse(HEAD))
    assert "avg_complexity" not in scores
    assert "avg_complexity" not in OO_METRICS.names


@pytest.mark.parametrize("complexity", [6, 8, 10])
def test_a_trivial_function_does_not_improve_the_score(complexity: int) -> None:
    alone = HEAD + _branches("pick", complexity - 1)
    assert _excess(alone) == complexity - 5
    assert _excess(alone + TRIVIAL * 5) == _excess(alone)


def test_functions_at_or_under_five_hold_no_excess() -> None:
    assert _excess(HEAD + _branches("a", 4) + _branches("b", 2) + TRIVIAL) == 0


def test_each_function_over_five_adds_what_it_holds_above_five() -> None:
    assert (
        _excess(HEAD + _branches("a", 8) + _branches("b", 8) + _branches("c", 5)) == 9
    )


def test_splitting_a_function_lowers_the_score() -> None:
    whole = HEAD + _branches("pick", 8)
    halves = HEAD + _branches("low", 4) + _branches("high", 4)
    assert _excess(halves) < _excess(whole)


def test_a_class_scores_as_the_function_it_wraps() -> None:
    function = HEAD + _branches("pick", 6)
    method = "\n".join("    " + line for line in _branches("pick", 6).splitlines())
    wrapped = (
        HEAD
        + "class Pick:\n    def __new__(cls):\n        return super().__new__(cls)\n\n"
        + method.replace("def pick(a)", "def pick(self, a)")
        + "\n"
    )
    assert _excess(wrapped) == _excess(function) == 2


def test_the_target_allows_one_function_at_the_complexity_limit() -> None:
    metric = OO_METRICS.metric("complexity_excess")
    assert metric.meets(5)
    assert not metric.meets(6)


def _row(file: str, excess: int) -> dict[str, float | int | str]:
    return {"file": file, "complexity_excess": excess}


def test_the_package_summary_shows_the_worst_module() -> None:
    """Empty modules beside a dense one do not lower the package's score."""
    empty = [_row(f"empty{i}.py", 0) for i in range(9)]
    scoring = Scoring([_row("dense.py", 10), *empty])
    assert scoring.summary["complexity_excess"] == 10
    assert scoring.grades["complexity_excess"] == "FAIL"
