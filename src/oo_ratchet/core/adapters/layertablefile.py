"""Find and read the pyproject.toml that holds ``[tool.oo-ratchet.layers]``."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from oo_ratchet.core.domain.layer_config import LayerConfigError
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.coupling.config import CouplingConfig, CouplingConfigError

from .checkoutroot import CheckoutRoot
from .presence import Presence


@dataclass(frozen=True)
class LayerRead:
    """A layers table and the pyproject it came from (``None`` when there is none)."""

    table: LayerTable
    path: Path | None
    explicit: bool = False

    def import_caps(self) -> dict[str, float]:
        """Return, by the absolute path of a file, the import cap it is granted.

        These are the ``efferent_coupling`` caps of
        ``[tool.oo-ratchet.coupling.caps]`` in the pyproject. An explicit
        layers file holds none.

        Raises:
            LayerConfigError: the coupling settings are invalid.
        """
        if self.path is None or self.explicit:
            return {}
        try:
            caps = CouplingConfig.load(self.path.parent).caps
        except CouplingConfigError as exc:
            raise LayerConfigError(str(exc)) from exc
        granted = {path: cap.get("efferent_coupling") for path, cap in caps.items()}
        root = self.path.parent.resolve()
        files = {(root / path).as_posix(): cap for path, cap in granted.items()}
        return {file: cap for file, cap in files.items() if cap is not None}


class LayerTableFile:
    """The file-system side of ``LayerTable``: locate and read a pyproject."""

    @staticmethod
    def nearest(anchor: Path) -> Path | None:
        """Return the pyproject of ``anchor`` or its nearest ancestor, if any.

        The search stops at a checkout root (``CheckoutRoot``): a repository's
        policy is never read from a directory enclosing it, while a submodule
        reads the project above it. An unreadable pyproject raises
        (``Presence``) rather than reading as absent.
        """
        start = anchor.resolve()
        for parent in (start, *start.parents):
            if Presence(parent / "pyproject.toml").is_file():
                return parent / "pyproject.toml"
            if CheckoutRoot.ends_search(parent):
                return None
        return None

    @classmethod
    def read(
        cls, anchor: Path, override: Path | None = None, *, parse: bool = True
    ) -> LayerRead:
        """Read an explicit file or the nearest ancestor pyproject, if any.

        With ``parse=False`` the file is located but not read: the table is
        empty, so a malformed pyproject cannot raise.
        """
        path = override or cls.nearest(anchor)
        explicit = override is not None
        if path is None or not parse:
            source = "no pyproject" if path is None else "unread"
            return LayerRead(LayerTable({}, source), path, explicit)
        table = LayerTable(cls._read(path), str(path), strict=explicit)
        return LayerRead(table, path, explicit)

    @staticmethod
    def _read(path: Path) -> object:
        try:
            return tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise LayerConfigError(f"cannot read {path}: {exc}") from exc
