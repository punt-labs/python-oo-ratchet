"""The OO defaults fit the size of the file and the longest signature.

Complexity excess is counted per 100 code lines, so a module near the size
limit is not held to the allowance of a small one. The parameter target is
the longest signature, which an average of many short ones cannot hide.
"""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.oo.metrics import module_metrics
from oo_ratchet.oo.thresholds import OO_METRICS

HEAD = "from __future__ import annotations\n\n"


def _branches(name: str, count: int) -> str:
    """Return a function of complexity ``count + 1``, ``2 * count + 2`` lines."""
    tests = "".join(f"    if a == {i}:\n        return {i}\n" for i in range(count))
    return f"def {name}(a):\n{tests}    return -1\n\n"


def _padded(source: str, lines: int) -> str:
    """Return ``source`` with plain assignments added up to ``lines`` code lines."""
    have = int(module_metrics(source, ast.parse(source))["module_size"])
    return source + "".join(f"N{n} = {n}\n" for n in range(lines - have))


def _scores(source: str) -> dict[str, float | int]:
    return module_metrics(source, ast.parse(source))


class TestComplexityExcessFitsTheFileSize:
    def test_a_module_of_100_lines_or_fewer_scores_the_plain_sum(self) -> None:
        source = _padded(HEAD + _branches("a", 8) + _branches("b", 8), 100)
        assert _scores(source)["complexity_excess"] == 8

    def test_a_module_of_200_lines_scores_half_the_sum(self) -> None:
        source = _padded(HEAD + _branches("a", 9) + _branches("b", 9), 200)
        scores = _scores(source)
        assert scores["module_size"] == 200
        assert scores["complexity_excess"] == 5
        assert OO_METRICS.metric("complexity_excess").meets(scores["complexity_excess"])

    def test_the_same_functions_in_a_small_module_miss_the_target(self) -> None:
        source = HEAD + _branches("a", 9) + _branches("b", 9)
        scores = _scores(source)
        assert scores["complexity_excess"] == 10
        assert not OO_METRICS.metric("complexity_excess").meets(10)

    @pytest.mark.parametrize(("lines", "allowed"), [(300, 15), (400, 20)])
    def test_the_allowance_is_five_per_100_lines(
        self, lines: int, allowed: int
    ) -> None:
        metric = OO_METRICS.metric("complexity_excess")
        within = "".join(_branches(f"f{n}", 9) for n in range(allowed // 5))
        scores = _scores(_padded(HEAD + within, lines))
        assert metric.meets(scores["complexity_excess"])
        over = _padded(HEAD + within + _branches("more", 6), lines)
        assert not metric.meets(_scores(over)["complexity_excess"])


def _function(name: str, params: int) -> str:
    names = ", ".join(f"p{n}" for n in range(params))
    return f"def {name}({names}):\n    return 1\n\n"


class TestTheLongestSignatureIsTheParameterTarget:
    def test_the_average_is_not_a_target(self) -> None:
        assert "avg_params" not in OO_METRICS.names
        assert OO_METRICS.metric("max_params").describe() == "<= 5"
        assert "max_params" in OO_METRICS.ceilings

    def test_short_signatures_do_not_hide_a_long_one(self) -> None:
        short = "".join(_function(f"s{n}", 0) for n in range(20))
        scores = _scores(HEAD + _function("long", 8) + short)
        assert scores["avg_params"] < 1
        assert scores["max_params"] == 8
        assert not OO_METRICS.metric("max_params").meets(scores["max_params"])

    def test_five_parameters_meet_it_and_the_receiver_is_not_counted(self) -> None:
        method = "class Box:\n    def put(self, a, b, c, d, e):\n        return a\n\n"
        scores = _scores(HEAD + method)
        assert scores["max_params"] == 5
        assert OO_METRICS.metric("max_params").meets(5)

    def test_a_module_without_functions_scores_zero(self) -> None:
        assert _scores(HEAD)["max_params"] == 0
