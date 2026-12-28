"""Which two of a tree's classes or modules use each other, the tests left out."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["is_test_module", "mutual_pairs"]

_TEST_PART = re.compile(r"(^|[./])(tests?|test_\w+|conftest)([./]|$)")
"""A part of a module key that says the module belongs to the tests."""


def is_test_module(key: str) -> bool:
    """Return whether the module with ``key`` belongs to the tests."""
    return _TEST_PART.search(key) is not None


def mutual_pairs[K](
    uses: Mapping[tuple[K, K], object], place: Mapping[K, tuple[Path, int]]
) -> list[tuple[K, K]]:
    """Return each pair of ``uses`` that goes both ways, once, in file order.

    The one of the two that comes first by ``place``, its file and line, leads.
    """
    both = [(a, b) for a, b in uses if (b, a) in uses and place[a] < place[b]]
    return sorted(both, key=lambda pair: (place[pair[0]], place[pair[1]]))
