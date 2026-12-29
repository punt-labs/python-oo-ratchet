"""Assemble class, boundary and optional layer checks over a package tree."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.design_result import DesignResult
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.smallclasses import once_each

from .boundaries import BoundaryCheck
from .class_rules import class_findings
from .data_inventory import DataInventory
from .data_rules import data_findings
from .global_state import global_state_findings
from .layers import LayerCheck

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.sourceports import SourceTree
    from oo_ratchet.core.domain.cochange import CoChanges
    from oo_ratchet.core.domain.findings import Finding


class DesignScanner:
    """Index a package tree once and collect the findings of every rule."""

    _findings: tuple[Finding, ...]
    _index: ModuleIndex

    def __new__(
        cls,
        source: SourceTree,
        layers: Path | None = None,
        *,
        package_name: str | None = None,
        history: CoChanges | None = None,
    ) -> Self:
        """Scan ``source`` and keep the findings of every design rule.

        ``layers`` overrides the layer table file; ``package_name`` overrides
        the package name used to resolve imports. ``history`` holds the commits
        that touched each file; without it no rule reports on history.

        Raises:
            LayerConfigError: the layer table is invalid.
        """
        self = super().__new__(cls)
        index = ModuleIndex(source, package_name=package_name, history=history)
        self._index = index
        settings = source.layer_settings(layers)
        config = settings.table.config()
        skips = LayerCheck.skipper(index, config)
        declarations = DataInventory(index, None).declarations()
        findings = class_findings(declarations, index, skips)
        findings.extend(
            BoundaryCheck(index).findings(skips, LayerCheck.inward(index, config))
        )
        ordered = LayerTable.fixed_form(config)
        findings.extend(data_findings(index, ordered, config, settings.import_caps()))
        findings.extend(LayerCheck.configured(index, config))
        findings.extend(global_state_findings(index.modules()))
        self._findings = tuple(sorted(findings, key=lambda f: (f.rule, f.path, f.line)))
        return self

    @property
    def result(self) -> DesignResult:
        """Return the findings to report, a class by one small-class rule at most."""
        return DesignResult(
            tuple(once_each(self._findings)),
            tuple(self._index.skipped),
            len(self._index.modules()),
        )

    @property
    def findings(self) -> tuple[Finding, ...]:
        """Return the findings of every rule, for a comparison of two scans.

        A class can break several small-class rules. Left out here, one of them
        would read as added or removed when only the reported one changed.
        """
        return self._findings

    def classes(self) -> dict[tuple[str, str], ast.AST]:
        """Return every class outside a class or def, by module and name."""
        return {
            owner.key: owner.node
            for owner in DataInventory(self._index, None).declarations()
            if owner.kind == "class" and "." not in owner.symbol
        }

    def module_keys(self) -> dict[Path, str]:
        """Return the identity of each parsed file, as the rules name it."""
        return {module.path: module.key for module in self._index.modules()}

    def module_key(self, path: Path) -> str:
        """Return the same unique file identity used by the rule inventories."""
        return self._index.key_for(path)

    def package(self, path: Path) -> str:
        """Return the dotted package the scanned file ``path`` is in."""
        module = self._index.get(self._index.key_for(path))
        return "" if module is None else module.package
