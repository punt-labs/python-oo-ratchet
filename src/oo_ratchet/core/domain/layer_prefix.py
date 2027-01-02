"""One entry of a declared layer's ``prefixes``: its spelling and what it claims."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from .layer_config import LayerConfigError

if TYPE_CHECKING:
    from collections.abc import Iterable


class LayerPrefix:
    """A ``name`` (with what is under it), ``name*`` or ``=name`` (that module only)."""

    # At equal length the higher precision wins.
    _STEM: ClassVar[int] = 0
    _TREE: ClassVar[int] = 1
    _MODULE: ClassVar[int] = 2

    _text: str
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
        one_module = text.startswith("=")
        if "=" in exact or (one_module and (not exact or "*" in exact)):
            raise LayerConfigError(
                f"layer {layer!r}: prefix {text!r} may hold = only at the start,"
                " before a module name without *"
            )
        self = super().__new__(cls)
        self._text = text
        self._name = exact.removesuffix("*")
        if one_module:
            self._precision = cls._MODULE
        else:
            self._precision = cls._STEM if text.endswith("*") else cls._TREE
        return self

    @property
    def text(self) -> str:
        """Return the prefix as the config spells it."""
        return self._text

    def rank(self, relative: str) -> tuple[int, int] | None:
        """Return ``(length, precision)`` if ``relative`` is claimed, else ``None``."""
        if not self._claims(relative):
            return None
        return (len(self._name), self._precision)

    def is_idle(self, modules: Iterable[str]) -> bool:
        """Return whether this is an ``=`` prefix and none of ``modules`` is it."""
        return self._precision == self._MODULE and self._name not in modules

    def _claims(self, relative: str) -> bool:
        if self._precision == self._STEM:
            return relative.startswith(self._name)
        if relative == self._name:
            return True
        return self._precision == self._TREE and relative.startswith(self._name + ".")
