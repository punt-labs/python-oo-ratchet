"""Repo-named layers with prefix matching and an explicit allowed-imports table.

Each layer is a table with ``prefixes`` (relative to the scanned package) and
the layers it may ``imports``::

    [tool.oo-ratchet.layers.kernel]
    prefixes = ["paths", "log_*"]
    imports = []

    [tool.oo-ratchet.layers.service]
    prefixes = ["service", "hooks"]
    imports = ["kernel"]

A prefix ``"hooks"`` matches ``pkg.hooks`` and everything under it; a trailing
``*`` makes it a plain string prefix, and ``"=hooks"`` matches ``pkg.hooks``
alone. The longest prefix wins; at equal length ``=`` beats a plain prefix,
which beats a ``*`` one. The package root is exempt.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from .io_libraries import IoLibraries
from .layer_config import LayerConfig, LayerConfigError
from .layer_prefix import LayerPrefix
from .parsed import is_table

if TYPE_CHECKING:
    from collections.abc import Iterable


class DeclaredLayers(LayerConfig):
    """A layer config whose layer names, prefixes and import rules are the repo's.

    It has no ``domain``, so no library counts as IO.
    """

    ORDERED: ClassVar[bool] = False
    EXEMPTS_ROOT: ClassVar[bool] = True
    _imports: dict[str, frozenset[str]]
    _claims: tuple[tuple[str, LayerPrefix], ...]

    def __new__(cls, table: dict[str, object]) -> Self:
        """Read the declared layers from the ``layers`` ``table``.

        Raises:
            LayerConfigError: A layer is not a table of only ``prefixes`` and
                ``imports``, lists something other than nonempty module globs,
                has no prefixes, claims a prefix another layer
                claims, has a prefix with ``*`` anywhere but the end, one
                ending in ``.``, or a malformed ``=`` one, or imports a layer
                that is not declared.
        """
        self = object.__new__(cls)
        self._patterns, self._imports = cls._declared(table)
        self._claims = tuple(
            (layer, LayerPrefix(layer, prefix))
            for layer, prefixes in self._patterns.items()
            for prefix in prefixes
        )
        self._io = IoLibraries(())
        return self

    def layer(self, module: str) -> str | None:
        """Return the layer with the longest matching prefix, if any."""
        if "." not in module:
            return None
        relative = module.split(".", 1)[1]
        ranked = [
            (*rank, layer)
            for layer, prefix in self._claims
            if (rank := prefix.rank(relative)) is not None
        ]
        return max(ranked)[2] if ranked else None

    def unclaimed(self, modules: Iterable[str]) -> tuple[tuple[str, str, str], ...]:
        """Add each ``=`` prefix naming no module to the layers claiming none."""
        scanned = tuple(modules)
        names = tuple(m.split(".", 1)[1] for m in scanned if "." in m)
        return super().unclaimed(scanned) + tuple(
            (layer, prefix.text, f"layer {layer!r}: {prefix.text!r} matches no module")
            for layer, prefix in self._claims
            if prefix.is_idle(names)
        )

    def allowed(self, source: str) -> frozenset[str]:
        """Return ``source`` itself plus the layers it lists in ``imports``."""
        return self._imports[source] | {source}

    @classmethod
    def _declared(
        cls, table: dict[str, object]
    ) -> tuple[dict[str, list[str]], dict[str, frozenset[str]]]:
        patterns: dict[str, list[str]] = {}
        imports: dict[str, frozenset[str]] = {}
        owner: dict[str, str] = {}
        for name, spec in table.items():
            if not is_table(spec) or set(spec) - {"prefixes", "imports"}:
                raise LayerConfigError(
                    f"layer {name!r} must be a table of prefixes and imports"
                )
            patterns[name] = cls._prefixes(name, spec.get("prefixes"))
            for prefix in patterns[name]:
                other = owner.setdefault(prefix, name)
                if other != name:
                    raise LayerConfigError(
                        f"prefix {prefix!r} is in both {other!r} and {name!r}"
                    )
            imports[name] = frozenset(cls._globs(spec.get("imports", [])))
        for name, targets in imports.items():
            if not targets <= set(table):
                raise LayerConfigError(f"layer {name!r} imports an undeclared layer")
        return patterns, imports

    @classmethod
    def _prefixes(cls, name: str, value: object) -> list[str]:
        prefixes = cls._globs(value if value is not None else [])
        if not prefixes:
            raise LayerConfigError(f"layer {name!r} needs a non-empty prefixes list")
        return prefixes
