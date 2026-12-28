"""One place in the source a model is asked to judge for a code smell."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from itertools import zip_longest
from typing import TYPE_CHECKING

if TYPE_CHECKING:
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

    @property
    def detail(self) -> str:
        """Return what a ``reviewed`` record may add to name this one place.

        A function can hold several comments, so a comment is named by its
        first line, up to a ``;``. The symbol names every other place.
        """
        if self.smell is not Smell.COMMENTS:
            return ""
        return self.excerpt.split("\n")[0].strip().partition(";")[0]

    def under(self, root: Path) -> Candidate:
        """Return this candidate with its path relative to ``root``.

        A file outside ``root`` raises ValueError.
        """
        return replace(self, path=self.path.absolute().relative_to(root))


type Skip = Callable[[Candidate], bool]
"""Says whether a candidate was reviewed already, so a shortlist leaves it out."""


def skip_none(_candidate: Candidate) -> bool:
    """Leave no candidate out."""
    return False


@dataclass(frozen=True, slots=True)
class Span:
    """The lines of a source file a candidate shows, counted from 1."""

    first: int
    last: int

    def excerpt(self, lines: Sequence[str], focus: int | None = None) -> str:
        """Return the lines of the span, cut to a window that holds ``focus``.

        A cut excerpt keeps the first line, which holds the signature of a
        function. ``focus`` defaults to the first line.
        """
        shown = list(lines[self.first - 1 : self.last])
        if len(shown) > EXCERPT_LINES:
            wanted = (focus or self.first) - self.first - 2
            start = max(1, min(wanted, len(shown) - EXCERPT_LINES + 1))
            shown = [shown[0], *shown[start : start + EXCERPT_LINES - 1]]
        return "\n".join(line[:_LINE_CHARS] for line in shown)


def interleaved(*groups: Sequence[Candidate]) -> tuple[Candidate, ...]:
    """Return one from each group in turn, so a cap drops no group whole."""
    rows = zip_longest(*groups)
    return tuple(c for row in rows for c in row if c is not None)
