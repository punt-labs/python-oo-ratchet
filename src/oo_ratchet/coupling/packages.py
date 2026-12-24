"""Package-level coupling metrics: fan-out, interface width, density, cohesion."""

from __future__ import annotations

from dataclasses import dataclass

from .graph import ImportGraph
from .packageinit import PackageInit


@dataclass(frozen=True, slots=True)
class PackageMetrics:
    """One sub-package's coupling profile."""

    package: str
    modules: int
    pkg_efferent_coupling: int
    pkg_interface_width: int
    pkg_intra_density: float
    pkg_cohesion: float

    def as_dict(self) -> dict[str, float | int | str]:
        """Return the metrics as a JSON-serializable row."""
        return {
            "package": self.package,
            "modules": self.modules,
            "pkg_efferent_coupling": self.pkg_efferent_coupling,
            "pkg_interface_width": self.pkg_interface_width,
            "pkg_intra_density": self.pkg_intra_density,
            "pkg_cohesion": self.pkg_cohesion,
        }


def score_packages(
    inits: tuple[PackageInit, ...], graph: ImportGraph
) -> list[PackageMetrics]:
    """Score each sub-package of a tree against the shared import graph.

    ``inits`` are the sub-package ``__init__`` files: return metrics for every
    sub-package (dirs with ``__init__.py``).
    """
    return [_score_one(init, graph) for init in inits]


def _score_one(init: PackageInit, graph: ImportGraph) -> PackageMetrics:
    pkg_name = init.name
    keys = _module_keys(graph, pkg_name)
    return PackageMetrics(
        package=pkg_name,
        modules=len(keys),
        pkg_efferent_coupling=_efferent(graph, pkg_name, keys),
        pkg_interface_width=init.interface_width(),
        pkg_intra_density=_intra_density(graph, keys, pkg_name),
        pkg_cohesion=_cohesion(graph, keys),
    )


def _module_keys(graph: ImportGraph, pkg_name: str) -> set[str]:
    prefix = f"{pkg_name}."
    return {k for k in graph.edges if k == pkg_name or k.startswith(prefix)}


def _efferent(graph: ImportGraph, pkg_name: str, keys: set[str]) -> int:
    siblings: set[str] = set()
    prefix = f"{pkg_name}."
    depth = pkg_name.count(".") + 1
    for key in keys:
        for dep in graph.neighbors(key):
            if dep == pkg_name or dep.startswith(prefix) or dep in keys:
                continue
            siblings.add(".".join(dep.split(".")[:depth]))
    return len(siblings)


def _intra_density(graph: ImportGraph, keys: set[str], pkg_name: str) -> float:
    intra = sum(
        1
        for key in keys
        for dep in graph.neighbors(key)
        if dep in keys or dep == pkg_name
    )
    n = len(keys)
    max_edges = n * (n - 1) if n > 1 else 1
    return round(intra / max_edges, 3) if max_edges > 0 else 0.0


def _cohesion(graph: ImportGraph, keys: set[str]) -> float:
    n = len(keys)
    if n == 0:
        return 0.0
    with_dep = sum(
        1
        for key in keys
        if any(dep in keys and dep != key for dep in graph.neighbors(key))
    )
    return round(with_dep / n, 3)
