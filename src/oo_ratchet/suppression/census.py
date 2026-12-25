"""Count suppression comments over source text that has already been read."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .patterns import FileSuppressions

if TYPE_CHECKING:
    from collections.abc import Mapping


def suppression_census(texts: Mapping[str, str]) -> list[FileSuppressions]:
    """Count the suppressions of each file text, keyed by file name, in order."""
    return [FileSuppressions(name, text) for name, text in texts.items()]
