"""Turn oo-ratchet on in one repository: guide, marker and import line."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.importline import ImportLine

if TYPE_CHECKING:
    from pathlib import Path

_HOME = ".punt-labs/oo-ratchet"
_LINE = f"@{_HOME}/CLAUDE.md"


class Enablement:
    """The files that record oo-ratchet as on in the repository at one root."""

    _root: Path

    def __new__(cls, root: Path) -> Self:
        """Act on the repository whose work tree is ``root``."""
        self = super().__new__(cls)
        self._root = root
        return self

    def enable(self, guide: bytes) -> None:
        """Deposit ``guide``, write the marker and import the guide."""
        home = self._root / _HOME
        home.mkdir(parents=True, exist_ok=True)
        (home / "CLAUDE.md").write_bytes(guide)
        (home / "enabled").write_bytes(b"")
        host = self._root / "CLAUDE.md"
        before = host.read_bytes() if host.exists() else b""
        host.write_bytes(ImportLine(_LINE).added(before))
