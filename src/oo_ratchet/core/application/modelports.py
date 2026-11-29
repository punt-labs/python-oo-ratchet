"""What the advisor needs from outside: a text model and the source files."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from oo_ratchet.core.domain.sourcetext import SourceRead


class TextModel(Protocol):
    """The advisor's whole need from a model: give it a prompt, get text back."""

    def complete(self, prompt: str) -> str:
        """Return the model's reply to ``prompt``; raise ModelError on failure."""
        ...


class SourceFiles(Protocol):
    """Reads the files a cause names, applying ``exclude`` globs and a byte cap."""

    def read(self, paths: Sequence[str], max_bytes: int) -> SourceRead:
        """Return the excerpts of ``paths``, at most ``max_bytes`` of text in all."""
        ...
