"""One entry of a declared layer's ``prefixes``: its spelling and what it claims."""

from __future__ import annotations

from typing import Self

from .layer_config import LayerConfigError


class LayerPrefix:
    """A ``name`` (with what is under it), ``name*`` or ``=name`` (that module only)."""

    _name: str
    _precision: int

    def __new__(cls, layer: str, text: str) -> Self:
        """Read the prefix ``text`` of ``layer``.

        Raises:
            LayerConfigError: ``*`` is anywhere but the end, the text ends in
                ``.``, or ``=`` is not a single leading one before a name
                without ``*``.
        """
        if "*" in text.removesuffix("*") or text.endswith("."):
            raise LayerConfigError(
                f"layer {layer!r}: prefix {text!r} may only end in * and not in ."
            )
        exact = text.removeprefix("=")
        if "=" in exact or (exact != text and (not exact or "*" in exact)):
            raise LayerConfigError(
                f"layer {layer!r}: prefix {text!r} may hold = only at the start,"
                " before a module name without *"
            )
        self = super().__new__(cls)
        self._name = exact.removesuffix("*")
        # At equal length "=" beats a plain prefix, which beats a "*" one.
        self._precision = 2 if exact != text else 0 if text.endswith("*") else 1
        return self

    def rank(self, relative: str) -> tuple[int, int] | None:
        """Return ``(length, precision)`` if ``relative`` is claimed, else ``None``."""
        below = "" if self._precision == 0 else "."
        claimed = relative == self._name or (
            self._precision < 2 and relative.startswith(self._name + below)
        )
        return (len(self._name), self._precision) if claimed else None
