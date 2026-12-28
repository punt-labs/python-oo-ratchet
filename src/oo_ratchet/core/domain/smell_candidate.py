"""One place in the source a model is asked to judge for a code smell."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from itertools import zip_longest
from pathlib import Path

EXCERPT_LINES = 20
"""The most source lines one candidate shows, so a request stays bounded."""
_LINE_CHARS = 160


class Smell(StrEnum):
    """The smells whose verdict needs a reader, by Fowler's names."""

    MYSTERIOUS_NAME = "Mysterious Name"
    COMMENTS = "Comments"
    ALTERNATIVE_CLASSES = "Alternative Classes with Different Interfaces"


@dataclass(frozen=True, slots=True)
class Candidate:
    """A shortlisted symbol: where it is, why it was picked and what to read."""

    smell: Smell
    path: Path
    line: int
    symbol: str
    hint: str
    excerpt: str

    def under(self, root: Path) -> Candidate:
        """Return this candidate with its path relative to ``root``.

        A file outside ``root`` raises ValueError.
        """
        return replace(self, path=self.path.absolute().relative_to(root))


def excerpt_of(lines: Sequence[str], first: int, last: int, focus: int) -> str:
    """Return lines ``first`` to ``last``, cut to a window that holds ``focus``.

    Line numbers count from 1. A cut excerpt keeps line ``first``, which holds
    the signature of a function.
    """
    shown = list(lines[first - 1 : last])
    if len(shown) > EXCERPT_LINES:
        start = max(1, min(focus - first - 2, len(shown) - EXCERPT_LINES + 1))
        shown = [shown[0], *shown[start : start + EXCERPT_LINES - 1]]
    return "\n".join(line[:_LINE_CHARS] for line in shown)


def interleaved(*groups: Sequence[Candidate]) -> tuple[Candidate, ...]:
    """Return one from each group in turn, so a cap drops no group whole."""
    rows = zip_longest(*groups)
    return tuple(c for row in rows for c in row if c is not None)
