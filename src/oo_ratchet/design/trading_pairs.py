"""Which two of a tree's classes or modules use each other, the tests left out."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["is_private", "is_private_import", "is_test_module", "mutual_pairs"]

_TEST_PART = re.compile(r"(^|[./])(tests?|test_\w+|\w+_test|conftest)([./]|$)")
"""A part of a module key that says the module belongs to the tests."""

_PRIVATE = re.compile(r"_[^_]")
"""The start of a private name: one underscore and then something else."""


def is_private(name: str) -> bool:
    """Return whether the attribute ``name`` is a private one.

    It starts with one underscore and has something else after it. A name with
    two is mangled by the class that writes it, so it is not another's field.
    """
    return _PRIVATE.match(name) is not None


def is_private_import(name: str) -> bool:
    """Return whether importing ``name`` takes a private name.

    Any leading underscore says so, except ``_`` alone and a dunder.
    """
    dunder = name.startswith("__") and name.endswith("__")
    return name.startswith("_") and name != "_" and not dunder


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
