"""What the survey says about a cause that groups several gaps."""

from __future__ import annotations

from oo_ratchet.core.domain.causes import Cause
from oo_ratchet.core.domain.gaps import Gap


def gap(rule: str, symbol: str, detail: str) -> Gap:
    """Return a design gap in module ``m`` for ``rule`` and ``symbol``."""
    return Gap("design", rule, "m", symbol, 1, detail)


def test_every_gap_of_a_grouped_cause_is_described() -> None:
    cause = Cause(
        "design:x:m",
        (
            gap("size-cap", "Big.method", "complexity=11 > 10"),
            gap("thick-entry", "Entry", "too much logic"),
        ),
    )
    problem = cause.facts()["problem"]
    assert "size-cap: Big.method: complexity=11 > 10" in problem
    assert "thick-entry: Entry: too much logic" in problem


def test_a_cause_with_many_gaps_says_how_many_were_left_out() -> None:
    gaps = tuple(gap("rule", f"S{i}", f"detail {i}") for i in range(9))
    problem = Cause("design:x:m", gaps).facts()["problem"]
    assert "S0" in problem
    assert "4 more" in problem  # five are described, four are counted
