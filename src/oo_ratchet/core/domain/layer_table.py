"""Find and read ``[tool.oo-ratchet.layers]``, choosing the fixed or declared form."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from typing import Self

from .declared_layers import DeclaredLayers
from .layer_config import LayerConfig, LayerConfigError
from .parsed import is_table


class LayerTable:
    """One parsed pyproject and the layers table it may hold."""

    @dataclass(frozen=True, slots=True)
    class Text:
        """A pyproject's text and the name it goes by in error messages."""

        body: str
        label: str

    _document: object
    _label: str
    _strict: bool

    def __new__(cls, document: object, label: str, *, strict: bool = False) -> Self:
        """Hold the parsed pyproject ``document``, named ``label`` in errors.

        With ``strict``, ``config`` raises when the document has no layers
        table instead of returning ``None``.
        """
        self = super().__new__(cls)
        self._document = document
        self._label = label
        self._strict = strict
        return self

    @classmethod
    def from_text(cls, text: LayerTable.Text) -> Self:
        """Read the pyproject ``text``, which may hold no layers table."""
        try:
            document: object = tomllib.loads(text.body)
        except tomllib.TOMLDecodeError as exc:
            raise LayerConfigError(f"cannot read {text.label}: {exc}") from exc
        return cls(document, text.label)

    def config(self) -> LayerConfig | None:
        """Return the config the table describes; ``None`` when it has none."""
        table: object = self._document
        for key in ("tool", "oo-ratchet", "layers"):
            table = self._step(table, key)
            if table is None:
                return None
        if not is_table(table):
            raise LayerConfigError(f"{self._label}: layers must be a table")
        return self.build(table)

    def _step(self, table: object, key: str) -> object | None:
        if not is_table(table):
            raise LayerConfigError(
                f"{self._label}: layer configuration must be a table"
            )
        if key in table:
            return table[key]
        if self._strict:
            raise LayerConfigError(f"{self._label}: missing [tool.oo-ratchet.layers]")
        return None

    @staticmethod
    def fixed_form(config: LayerConfig | None) -> LayerConfig | None:
        """Return ``config`` in the fixed form; declared layers shape no data rules."""
        return config if config is not None and config.ORDERED else None

    @staticmethod
    def build(table: dict[str, object]) -> LayerConfig:
        """Return the declared form when any layer is a table, else the fixed form.

        A scalar ``mode`` is the gate's advise/enforce setting, not a layer; a table
        named ``mode`` is a layer.
        """
        layers = LayerTable._without_mode(table)
        if any(isinstance(value, dict) for value in layers.values()):
            return DeclaredLayers(layers)
        return LayerConfig(layers)

    @staticmethod
    def _without_mode(table: dict[str, object]) -> dict[str, object]:
        return {
            key: value
            for key, value in table.items()
            if not (key == "mode" and not isinstance(value, dict))
        }
