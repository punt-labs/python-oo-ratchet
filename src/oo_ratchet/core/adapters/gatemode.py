"""Read a gate's ``mode`` from ``[tool.oo-ratchet.<gate>]`` in pyproject.toml."""

from __future__ import annotations

import tomllib
from pathlib import Path

from oo_ratchet.core.domain.mode import Mode

from .layertablefile import LayerTableFile


class GateMode:
    """The mode a project sets for one gate; enforce when it sets none."""

    @staticmethod
    def read(anchor: Path, gate: str) -> Mode:
        """Return ``gate``'s mode, from the pyproject nearest ``anchor``.

        An unreadable pyproject sets no mode: the gate itself reports it.
        A ``mode`` that is not ``advise`` or ``enforce`` raises ``ModeError``.
        """
        table = GateMode._table(anchor, gate)
        if "mode" not in table:
            return Mode.ENFORCE
        return Mode.parse(table["mode"], f"[tool.oo-ratchet.{gate}]")

    @staticmethod
    def _table(anchor: Path, gate: str) -> dict[str, object]:
        try:
            path = LayerTableFile.nearest(anchor)
            if path is None:
                return {}
            node: object = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError):
            return {}
        for key in ("tool", "oo-ratchet", gate):
            if not isinstance(node, dict) or key not in node:
                return {}
            node = node[key]
        return node if isinstance(node, dict) else {}
