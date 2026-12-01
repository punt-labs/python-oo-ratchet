"""The OO gate's in-tree baseline file."""

from __future__ import annotations

from oo_ratchet.core.domain.scores import Rows

from .formats import BaselineFormat
from .jsonstore import JsonBaselineStore


class OoBaselineStore(JsonBaselineStore):
    """The baseline file, whose errors name the file as ``baseline file <path>``."""

    def rows(self) -> Rows:
        """Return the recorded rows, ``{}`` when there is no file."""
        text = self._file.text()
        if text is None:
            return {}
        return BaselineFormat.decode(text, f"file {self.path}")
