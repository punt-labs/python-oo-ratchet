"""Read ``[tool.oo-ratchet.layers]``, in either form, and ``[tool.oo-ratchet.suggest]``.

The ``io`` key of the second table names more IO libraries, for every check.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from typing import Self

from .declared_layers import DeclaredLayers
from .io_libraries import DOMAIN_IO, IoLibraries
from .layer_config import LayerConfig, LayerConfigError
from .parsed import as_strings, is_table

IO_KEY = "io"
SUGGEST = "[tool.oo-ratchet.suggest]"
SUGGEST_KEYS = ["domain", "application", "adapters", IO_KEY]


class LayerTable:
    """One parsed pyproject and the layer settings it may hold."""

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
        table = self._section("layers", strict=self._strict)
        if table is None:
            return None
        if not is_table(table):
            raise LayerConfigError(f"{self._label}: layers must be a table")
        return self.build(table, self.io_libraries())

    def io_libraries(self) -> IoLibraries:
        """Return the built-in IO libraries plus the ones the ``io`` key adds.

        Raises:
            LayerConfigError: ``io`` is not a list, an entry is not a dotted
                module name, or the table has an unknown key.
        """
        added = as_strings(self._suggest().get(IO_KEY, []))
        if added is None or not all(added):
            msg = f"{self._label}: {SUGGEST} {IO_KEY} must be a list of module names"
            raise LayerConfigError(msg)
        for name in added:
            # A name no import can spell would be listed as counted and match nothing.
            if not all(part.isidentifier() for part in name.split(".")):
                raise LayerConfigError(
                    f"{self._label}: {SUGGEST} {IO_KEY}: {name!r} is not a module name"
                )
        return DOMAIN_IO.extended(tuple(added))

    def ring_names(self) -> dict[str, object]:
        """Return the suggest table without ``io``, as written: package names by ring.

        Raises:
            LayerConfigError: the suggest table is not a table or has an
                unknown key.
        """
        return {key: value for key, value in self._suggest().items() if key != IO_KEY}

    def _suggest(self) -> dict[str, object]:
        table = self._section("suggest", strict=False)
        if table is None:
            return {}
        if not is_table(table):
            raise LayerConfigError(f"{self._label}: {SUGGEST} is not a table")
        for key in table:
            if key not in SUGGEST_KEYS:
                raise LayerConfigError(
                    f"{self._label}: {SUGGEST} unknown key {key!r}; use {SUGGEST_KEYS}"
                )
        return table

    def _section(self, name: str, *, strict: bool) -> object | None:
        """Return ``[tool.oo-ratchet.NAME]``; ``None``, or an error, when absent."""
        table: object = self._document
        for key in ("tool", "oo-ratchet", name):
            table = self._step(table, key, strict=strict)
            if table is None:
                return None
        return table

    def _step(self, table: object, key: str, *, strict: bool) -> object | None:
        if not is_table(table):
            raise LayerConfigError(
                f"{self._label}: layer configuration must be a table"
            )
        if key in table:
            return table[key]
        if strict:
            raise LayerConfigError(f"{self._label}: missing [tool.oo-ratchet.layers]")
        return None

    @staticmethod
    def fixed_form(config: LayerConfig | None) -> LayerConfig | None:
        """Return ``config`` in the fixed form; declared layers shape no data rules."""
        return config if config is not None and config.ORDERED else None

    @staticmethod
    def build(table: dict[str, object], io: IoLibraries = DOMAIN_IO) -> LayerConfig:
        """Return the declared form when any layer is a table, else the fixed form.

        A scalar ``mode`` is the gate's advise/enforce setting, not a layer; a table
        named ``mode`` is a layer. ``io`` is what a ``domain`` module may not import.
        """
        layers = LayerTable._without_mode(table)
        if any(isinstance(value, dict) for value in layers.values()):
            return DeclaredLayers(layers)
        return LayerConfig(layers, io)

    @staticmethod
    def _without_mode(table: dict[str, object]) -> dict[str, object]:
        return {
            key: value
            for key, value in table.items()
            if not (key == "mode" and not isinstance(value, dict))
        }
