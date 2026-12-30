"""Advisory dependency direction, domain purity and entry thinness checks."""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import replace
from typing import ClassVar, Self

from oo_ratchet.core.domain.complexity import cyclomatic_complexity
from oo_ratchet.core.domain.domain_io import DomainIO
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.io_libraries import IoLibraries
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.layer_violations import LayerViolations
from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.core.domain.modules import Module, ModuleIndex


class LayerCheck:
    """Apply optional layer declarations without changing existing design rules."""

    EXEMPT: ClassVar[dict[str, frozenset[str]]] = {
        Rules.STATELESS_SINGLE: frozenset({"adapters", "entry"}),
        Rules.STATELESS_BAG: frozenset({"adapters", "entry"}),
        Rules.CONCRETE_IMPORT: frozenset({"entry"}),
    }

    SHARED: ClassVar[frozenset[str]] = frozenset({"domain", "adapters"})

    _index: ModuleIndex
    _config: LayerConfig
    _found: LayerViolations
    _io: IoLibraries

    def __new__(cls, index: ModuleIndex, config: LayerConfig) -> Self:
        """Hold the module index and the layer table to check it against."""
        self = super().__new__(cls)
        self._index = index
        self._config = config
        self._found = LayerViolations(index, config)
        self._io = config.io.outside(LayerImports(index).names)
        return self

    def findings(self) -> list[Finding]:
        """Return all configured layer findings in the scanned tree."""
        out: list[Finding] = []
        for module in self._index.modules():
            name = self._found.name(module)
            layer = self._config.layer(name)
            if layer is None:
                out.extend(self._unlayered(module, name))
                continue
            out.extend(self._dependencies(module, layer))
            out.extend(self._shape(module, layer))
        return out

    @classmethod
    def skipper(
        cls, index: ModuleIndex, config: LayerConfig | None
    ) -> Callable[[Module, str], bool]:
        """Return ``skips`` of a check on ``config``; with none, skip nothing."""
        if config is None:
            return lambda _module, _rule: False
        return cls(index, config).skips

    @classmethod
    def configured(
        cls, index: ModuleIndex, config: LayerConfig | None
    ) -> list[Finding]:
        """Return the layer findings of ``config``; with none, there are none."""
        return [] if config is None else cls(index, config).findings()

    @classmethod
    def inward(
        cls, index: ModuleIndex, config: LayerConfig | None
    ) -> Callable[[Module, str], bool]:
        """Return the test of an import the rings allow; with no rings: never."""
        if config is None:
            return lambda _module, _target: False
        return cls(index, config).points_inward

    def points_inward(self, module: Module, target: str) -> bool:
        """Return whether ``module`` may import the class of ``target`` by ring.

        The Dependency Rule lets an outer ring depend on the entities of an
        inner one, so an import from a strictly inner ring is not a
        concrete-class leak. Domain entities also import each other across
        packages and adapters compose each other (building a sibling adapter is
        wiring), so a same-ring import is allowed in those two. Application
        same-ring, outward and unlayered targets are not; neither is a config
        without ordered rings.
        """
        found = self._index.get(target)
        if not self._config.ORDERED or found is None:
            return False
        return self._allows(self._ring(module), self._ring(found))

    def _allows(self, source: str | None, inner: str | None) -> bool:
        if source is None or inner is None:
            return False
        return self._within(self._config.ORDER, source, inner)

    @classmethod
    def _within(cls, order: tuple[str, ...], source: str, inner: str) -> bool:
        if inner == source:
            return source in cls.SHARED
        return order.index(inner) > order.index(source)

    def _ring(self, module: Module) -> str | None:
        return self._config.layer(self._found.name(module))

    def skips(self, module: Module, rule: str) -> bool:
        """Return whether ``rule`` is not reported for ``module``'s ring.

        Adapters and the entry ring translate and wire: a stateless codec class
        handed around as an object there is boundary code, not a function-object
        strategy (the class rules leave out a class the tree names only to
        call ``Name.method(...)``), and the entry ring is the composition
        root, where importing a concrete adapter is the wiring. Only the fixed
        four-ring form has rings to exempt.
        """
        if not self._config.ORDERED:
            return False
        layer = self._config.layer(self._found.name(module))
        return layer in self.EXEMPT.get(rule, frozenset())

    def _unlayered(self, module: Module, name: str) -> list[Finding]:
        if self._config.EXEMPTS_ROOT and "." not in name:
            return []
        detail = "module matches no layer glob"
        return [
            module.finding(Rules.UNLAYERED_MODULE, Finding.Site(1, "<module>"), detail)
        ]

    def _shape(self, module: Module, layer: str) -> list[Finding]:
        if layer == "domain" and self._config.ORDERED:
            return DomainIO(module, self._io).findings()
        return self._outer(module, layer)

    def _outer(self, module: Module, layer: str) -> list[Finding]:
        entry = layer == "entry" and self._config.ORDERED
        return self._entry(module, module.tree, "") if entry else []

    def _dependencies(self, module: Module, layer: str) -> list[Finding]:
        way = "outer " if self._config.ORDERED else ""
        return [
            replace(
                module.finding(
                    Rules.LAYER_IMPORT,
                    Finding.Site(node.lineno, symbol),
                    f"{layer} imports {way}{imported} module {target}",
                ),
                target=target if self._found.names_module(module, node, target) else "",
            )
            for node, symbol, target, imported in self._found.refused(module, layer)
        ]

    @staticmethod
    def _scope(node: ast.AST, prefix: str) -> str:
        defined = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        return prefix + node.name + "." if isinstance(node, defined) else prefix

    def _entry(self, module: Module, scope: ast.AST, prefix: str) -> list[Finding]:
        out: list[Finding] = []
        for node in ast.iter_child_nodes(scope):
            name = self._scope(node, prefix)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.extend(_thick(module, node, name))
            out.extend(self._entry(module, node, name))
        return out


_ENTRY = Metric("entry_complexity", "<=", 4)


def _thick(
    module: Module, node: ast.FunctionDef | ast.AsyncFunctionDef, name: str
) -> list[Finding]:
    complexity = cyclomatic_complexity(node)
    if _ENTRY.meets(complexity):
        return []
    site = Finding.Site(node.lineno, name[:-1])
    detail = f"entry complexity {complexity} > {_ENTRY.target}"
    finding = module.finding(Rules.THICK_ENTRY, site, detail)
    return [finding.sized(_ENTRY.over(complexity))]
