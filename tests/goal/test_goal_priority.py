"""Fixes are ordered by priority: size, weighted by how much the tier shapes.

A tier that always beat a size listed two dozen functions with one parameter
too many ahead of a module three times over its complexity limit.
"""

from __future__ import annotations

from oo_ratchet.core.domain.causes import Cause
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.mode import Mode
from oo_ratchet.core.domain.ranking import Ranker
from oo_ratchet.core.domain.remedies import Remedies


def _cause(name: str, tier: int, size: float, check: str = "design") -> Cause:
    return Cause(name, (Gap(check, "size-cap", name, "f", tier, "", size),))


def _order(*causes: Cause, modes: dict[str, Mode] | None = None) -> list[str]:
    return [c.id for c in Ranker(modes or {}).rank(causes).causes]


def test_a_large_file_problem_outranks_a_tiny_overrun_in_a_lower_tier() -> None:
    assert _order(_cause("tiny", 0, 0.2), _cause("large", 2, 2.6)) == ["large", "tiny"]


def test_at_equal_size_the_lower_tier_comes_first() -> None:
    causes = [_cause("file", 2, 1), _cause("import", 0, 1), _cause("class", 1, 1)]
    assert _order(*causes) == ["import", "class", "file"]


def test_a_tier_weighs_four_two_and_one() -> None:
    assert [_cause("a", tier, 1.5).priority for tier in (0, 1, 2)] == [6, 3, 1.5]


def test_equal_priority_puts_the_lower_tier_first() -> None:
    assert _order(_cause("a_file", 2, 4), _cause("b_import", 0, 1)) == [
        "b_import",
        "a_file",
    ]


def test_an_enforced_check_still_comes_before_an_advisory_one() -> None:
    small, large = _cause("small", 2, 0.2, "oo"), _cause("large", 0, 9)
    assert _order(small, large, modes={"oo": Mode.ENFORCE}) == ["small", "large"]


def test_a_cause_in_several_modules_names_the_symbols_found() -> None:
    gaps = tuple(
        Gap("design-advisory", "data-clump", m, f"{m}.f", 1, "shares a, b, c, d")
        for m in ("one", "two")
    )
    why = Remedies().why(Cause("clump", gaps))
    assert "in 2 modules: one, two: `one.f` (shares a, b, c, d); `two.f`" in why
