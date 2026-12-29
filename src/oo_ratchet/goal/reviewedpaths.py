"""Where the files of reviewed records are: relative to the project folder."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.sparse import SparseCheckout

if TYPE_CHECKING:
    from oo_ratchet.core.domain.reviewed import Reviews
    from oo_ratchet.source_set import SourceSelection


class ReviewedPaths:
    """The project folder a record's ``path`` is relative to, and the scan."""

    _home: Path
    _files: tuple[Path, ...]

    def __new__(cls, selection: SourceSelection) -> Self:
        """Bind the folder of the selection's ``pyproject.toml`` and its files.

        With no ``pyproject.toml`` the folder is the selection's own.
        """
        self = super().__new__(cls)
        found = selection.layer_settings(parse=False).path
        home = selection.config_anchor if found is None else found.parent
        self._home = home.resolve()
        self._files = tuple(selection.files())
        return self

    def relative(self, path: Path) -> str:
        """Return ``path`` as a record spells it, or ``""`` outside the folder."""
        real = path.resolve()
        if not real.is_relative_to(self._home):
            return ""
        return real.relative_to(self._home).as_posix()

    def scanned(self) -> frozenset[str]:
        """Return every scanned file, as a record spells it."""
        return frozenset(self.relative(path) for path in self._files)

    def missing(self, reviews: Reviews) -> list[str]:
        """Return the paths of ``reviews`` that are no file of the project.

        A path is one only as ``relative`` spells it: an absolute path, or one
        with ``..`` in it, matches no scanned file and would never be checked.
        """
        paths = sorted({record.path for record in reviews.records})
        return [p for p in paths if not self._names_a_file(p)]

    def fault(self, reviews: Reviews) -> str | None:
        """Return what is wrong when a record of ``reviews`` names no file."""
        gone = self.missing(reviews)
        if not gone:
            return None
        return f"reviewed names {gone[0]}, which is no file of the project; remove it"

    def _names_a_file(self, path: str) -> bool:
        there = self._home / path
        held = there.is_file() or SparseCheckout(there).contents() is not None
        return held and self.relative(there) == path
