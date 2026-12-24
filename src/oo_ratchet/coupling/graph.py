"""Build the internal import graph and find the modules caught in cycles."""

from __future__ import annotations

from typing import Self

from .components import Components


class ImportGraph:
    """A directed graph of internal package imports, keyed by module.

    Nodes are the source's dotted module keys; an edge ``a -> b`` means module
    ``a`` imports module ``b`` from the same package. ``cycle_members`` returns
    every node on any directed cycle, which the scorer maps to the
    ``circular_imports`` metric. For cycles an import of ``x.y.z`` also reaches
    the ``__init__`` of ``x`` and of ``x.y``, which Python runs first.
    """

    _edges: dict[str, set[str]]

    def __new__(cls, edges: dict[str, set[str]]) -> Self:
        """Wrap ``edges``, a map of module key to the keys it imports."""
        self = super().__new__(cls)
        self._edges = edges
        return self

    @property
    def edges(self) -> dict[str, set[str]]:
        """Return the adjacency map of module key to imported keys."""
        return self._edges

    def neighbors(self, node: str) -> set[str]:
        """Return the modules imported by ``node`` (empty if unknown)."""
        return self._edges.get(node, set())

    def cycle_members(self) -> set[str]:
        """Return every node on any import cycle: its SCC has 2+ members or a self-loop.

        Strongly connected components do not depend on traversal order, so no
        cycle member is missed when the walk reaches it through an
        already-finished node.
        """
        loaded = {
            key: deps | self._initializers(key) for key, deps in self._edges.items()
        }
        in_cycle: set[str] = set()
        for component in Components(loaded).find():
            node = next(iter(component))
            if len(component) > 1 or node in loaded.get(node, set()):
                in_cycle.update(component)
        return in_cycle

    def _initializers(self, node: str) -> set[str]:
        """Return the package initializers Python runs for the imports of ``node``.

        These are the ``__init__`` modules above each imported module. The
        packages ``node`` is itself in are left out: Python has started them
        before ``node`` runs, so a re-exporting initializer is no cycle.
        """
        mine = {*_above(node), node}
        above = {key for dep in self._edges[node] for key in _above(dep)}
        return {key for key in above - mine if key in self._edges}


def _above(key: str) -> set[str]:
    """Return the keys of the packages that hold the module ``key``."""
    parts = key.split(".")
    return {".".join(parts[:i]) for i in range(1, len(parts))}
