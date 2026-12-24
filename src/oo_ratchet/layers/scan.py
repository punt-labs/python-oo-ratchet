"""Scan one package with the design gate's layer rules, for the layers gate."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.core.domain.layer_config import LayerConfig, LayerConfigError
from oo_ratchet.core.domain.layer_edges import Edge, Violation
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.core.domain.layer_widening import LayerWidening
from oo_ratchet.core.domain.modules import ModuleIndex

from .package_edges import PackageEdges

if TYPE_CHECKING:
    from oo_ratchet.core.application.sourceports import SourceTree


class LayersScanError(Exception):
    """The scanned directory is not a readable package with modules to check."""

    @classmethod
    def require_package(cls, src: SourceTree) -> None:
        """Raise when ``src`` is a flat folder, not a package.

        A root ``__init__.py`` or a declared namespace makes it a package.
        """
        if src.flat:
            raise cls(f"{src} is not a package: no __init__.py (pass src/<package>)")


@dataclass(frozen=True, slots=True)
class _Settings:
    """The layer config a scan runs under and the pyproject it was read from."""

    config: LayerConfig
    path: Path | None


class LayerScan:
    """The violating import edges of one package under a layer config.

    ``src`` is the package directory itself (``src/pkg``) and must hold an
    ``__init__.py`` and at least one module besides it. The config is read from
    the nearest ``pyproject.toml`` above it unless one is passed in; a missing
    ``[tool.oo-ratchet.layers]`` table is an error because the gate has nothing
    to enforce. Classification and import resolution are the design gate's, plus
    re-exports and literal dynamic imports. Like the design gate, imports under
    ``TYPE_CHECKING`` count as edges. A module the scan could not parse fails
    the scan instead of silently dropping its edges.

    ``problems`` lists what stops the scan vouching for the package: a module no
    layer claims, or a layer that claims no module.
    """

    _src: SourceTree
    _settings: _Settings
    _modules: tuple[str, ...]
    _violations: tuple[Violation, ...]
    _unassigned: tuple[str, ...]
    _unresolvable: tuple[tuple[str, str, str], ...]
    _package: str

    def __new__(cls, src: SourceTree, config: LayerConfig | None = None) -> Self:
        """Scan the package under ``src`` against ``config``.

        Raises:
            LayerConfigError: When ``config`` is ``None`` and no layers table is
                found above ``src``.
            IncompleteScanError: When a module cannot be parsed.
            LayersScanError: When ``src`` is not a package with modules to check.
        """
        self = super().__new__(cls)
        self._src = src
        if config is None:
            read = src.layer_settings()
            self._settings = _Settings(cls._config_of(read.table, src), read.path)
        else:
            path = src.layer_settings(parse=False).path
            self._settings = _Settings(config, path)
        LayersScanError.require_package(self._src)
        index = ModuleIndex(self._src)
        if index.skipped:
            names = ", ".join(sorted(str(p) for p in index.skipped))
            msg = f"{names} could not be parsed"
            raise IncompleteScanError(msg)
        edges = PackageEdges(index, self._settings.config)
        self._modules = tuple(edges.names())
        if all("." not in m for m in self._modules):
            msg = f"no modules to check under {src}"
            raise LayersScanError(msg)
        self._violations = tuple(edges.violations())
        self._unassigned = tuple(edges.unassigned())
        self._unresolvable = tuple(edges.unresolvable())
        self._package = index.package_name
        return self

    def held_edges(
        self, config: LayerConfig, shared: Iterable[str], exclude: Iterable[Edge]
    ) -> list[Edge]:
        """Return the sorted edges this package would violate under ``config``.

        Only edges whose source is in ``shared`` and that are not in
        ``exclude`` count.
        """
        scan = (
            self if config is self._settings.config else type(self)(self._src, config)
        )
        found = scan.edges - frozenset(exclude)
        sources = set(shared)
        return sorted(e for e in found if e.source in sources)

    def tightened_over(
        self,
        base: LayerConfig,
        scan_base: Callable[[Sequence[LayerConfig]], tuple[frozenset[Edge], ...]],
    ) -> frozenset[Edge]:
        """Return the violating edges the base code held and ``base`` allowed.

        ``scan_base`` scans the code at the base under each config it is given
        and returns nothing when it cannot, or when the two configs are alike.
        """
        found = scan_base((self._settings.config, base))
        if len(found) < 2:
            return frozenset()
        now, then = found
        condemned, scanned = now - then, set(self._modules)
        return frozenset(
            v.edge
            for v in self._violations
            if v.edge in condemned
            and v.edge.within(self._package)
            and v.edge.source in scanned
        )

    def widened_over(self, base: LayerConfig) -> list[str]:
        """Return each layer whose permitted imports grew over ``base``'s."""
        return LayerWidening(self._settings.config, base).lines()

    def relabelled_over(self, base: LayerConfig, shared: Iterable[str]) -> list[str]:
        """Return each new layer, then each ``shared`` module, loosening ``base``."""
        widening = LayerWidening(self._settings.config, base)
        modules = sorted(set(shared))
        return widening.newcomers(modules) + widening.moves(modules)

    def moved_over(
        self, base: LayerConfig, shared: Iterable[str]
    ) -> dict[str, tuple[str | None, str | None]]:
        """Map each ``shared`` module whose layer differs under ``base`` to both."""
        return LayerWidening(self._settings.config, base).moved(sorted(set(shared)))

    def rings(self) -> dict[str, str | None]:
        """Return each scanned module's layer, ``None`` when none claims it."""
        return {m: self._settings.config.layer(m) for m in self._modules}

    @property
    def modules(self) -> tuple[str, ...]:
        """Return the scanned module names, sorted."""
        return self._modules

    @property
    def violations(self) -> tuple[Violation, ...]:
        """Return the edges whose source layer may not import the target layer."""
        return self._violations

    @property
    def edges(self) -> frozenset[Edge]:
        """Return the violating edges."""
        return frozenset(v.edge for v in self._violations)

    @property
    def io_edges(self) -> frozenset[Edge]:
        """Return the domain-purity edges: edges that are only a domain IO import.

        Purity edges exist in the fixed four-layer form alone, where no layer is
        named ``io``. An edge that also breaks a layer rule is not one.
        """
        if not self._settings.config.ORDERED:
            return frozenset()
        other = {v.edge for v in self._violations if v.target_layer != "io"}
        return frozenset(v.edge for v in self._violations if v.edge not in other)

    @property
    def unassigned(self) -> tuple[str, ...]:
        """Return the non-root modules that match no layer."""
        return self._unassigned

    @property
    def src(self) -> Path:
        """Return the scanned package directory."""
        return self._src.anchor

    @property
    def package(self) -> str:
        """Return the scanned package's name, the prefix of its module names."""
        return self._package

    @property
    def config(self) -> LayerConfig:
        """Return the layer config the scan ran under."""
        return self._settings.config

    @property
    def config_path(self) -> Path | None:
        """Return the pyproject the scan's config was read from, if one was found."""
        return self._settings.path

    @property
    def problems(self) -> tuple[str, ...]:
        """Return why this scan cannot vouch for the package, if it cannot."""
        used = {self._settings.config.layer(m) for m in self._modules}
        return (
            *(f"unassigned module: {m}" for m in self._unassigned),
            *(f"unresolvable relative import: {at}" for _, at, _ in self._unresolvable),
            *(
                f"layer {name!r} matches no module"
                for name in self._settings.config.layer_names()
                if name not in used
            ),
        )

    @staticmethod
    def _config_of(table: LayerTable, src: SourceTree) -> LayerConfig:
        config = table.config()
        if config is None:
            msg = f"no [tool.oo-ratchet.layers] table above {src}"
            raise LayerConfigError(msg)
        return config
