"""Strict, optional layer declarations for the advisory design scan."""

from __future__ import annotations

from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, ClassVar, Self

from .io_libraries import DOMAIN_IO, IoLibraries
from .parsed import as_strings

if TYPE_CHECKING:
    from collections.abc import Iterable


class LayerConfigError(ValueError):
    """A layer configuration could not be read or validated."""


class LayerConfig:
    """Match dotted modules, with outer layers taking precedence on overlap.

    ``io`` is the list of IO libraries a ``domain`` module may not import.
    """

    ORDER: ClassVar[tuple[str, ...]] = ("entry", "adapters", "application", "domain")
    ORDERED: ClassVar[bool] = True
    EXEMPTS_ROOT: ClassVar[bool] = False
    _patterns: dict[str, list[str]]
    _io: IoLibraries

    def __new__(cls, table: dict[str, object], io: IoLibraries = DOMAIN_IO) -> Self:
        """Read the four rings' module globs from the ``layers`` ``table``.

        Raises:
            LayerConfigError: A key is not a ring, or a ring is not a list of
                nonempty module globs.
        """
        self = super().__new__(cls)
        unknown = set(table) - set(cls.ORDER)
        if unknown:
            raise LayerConfigError(f"unknown layer keys: {sorted(unknown)}")
        self._patterns = {key: cls._globs(table.get(key, [])) for key in cls.ORDER}
        self._io = io
        return self

    @property
    def io(self) -> IoLibraries:
        """Return the IO libraries a ``domain`` module may not import."""
        return self._io

    def layer(self, module: str) -> str | None:
        """Return the first matching layer in outer-to-inner order."""
        return next(
            (
                key
                for key, globs in self._patterns.items()
                if any(fnmatchcase(module, glob) for glob in globs)
            ),
            None,
        )

    def allowed(self, source: str) -> frozenset[str]:
        """Return the layers ``source`` may import: itself and every inner one."""
        names = list(self._patterns)
        return frozenset(names[names.index(source) :])

    def same_as(self, other: LayerConfig) -> bool:
        """Return whether ``other`` has the same patterns, import rules and IO."""
        return (
            type(self) is type(other)
            and self._patterns == other._patterns
            and self._io == other._io
            and all(self.allowed(n) == other.allowed(n) for n in self._patterns)
        )

    def layer_names(self) -> tuple[str, ...]:
        """Return the layers that name at least one pattern."""
        return tuple(name for name, globs in self._patterns.items() if globs)

    def unclaimed(self, modules: Iterable[str]) -> tuple[tuple[str, str, str], ...]:
        """Return ``(layer, prefix, message)`` for each declaration claiming nothing.

        ``prefix`` is empty when the whole layer matches no module.
        """
        used = {self.layer(module) for module in modules}
        return tuple(
            (name, "", f"layer {name!r} matches no module")
            for name in self.layer_names()
            if name not in used
        )

    @staticmethod
    def _globs(value: object) -> list[str]:
        globs = as_strings(value)
        if globs is not None and all(globs):
            return globs
        raise LayerConfigError("each layer must be a list of nonempty module globs")
