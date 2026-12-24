"""Assemble class, boundary and optional layer checks over a package tree."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.design_result import DesignResult
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.core.domain.modules import ModuleIndex

from .boundaries import BoundaryCheck
from .class_rules import ClassRules
from .data_rules import DataRules
from .layers import LayerCheck

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.sourceports import SourceTree


class DesignScanner:
    """Index a package tree once and collect the findings of every rule."""

    _result: DesignResult
    _index: ModuleIndex

    def __new__(
        cls,
        source: SourceTree,
        layers: Path | None = None,
        *,
        package_name: str | None = None,
    ) -> Self:
        """Scan ``source`` and keep the findings of every design rule.

        ``layers`` overrides the layer table file; ``package_name`` overrides
        the package name used to resolve imports.

        Raises:
            LayerConfigError: the layer table is invalid.
        """
        self = super().__new__(cls)
        index = ModuleIndex(source, package_name=package_name)
        self._index = index
        settings = source.layer_settings(layers)
        config = settings.table.config()
        skips = LayerCheck.skipper(index, config)
        class_rules = ClassRules(index.interface_methods(), skips)
        findings = [f for m in index.modules() for f in class_rules.findings(m)]
        findings.extend(
            BoundaryCheck(index).findings(skips, LayerCheck.inward(index, config))
        )
        data = DataRules(index, LayerTable.ordered(config), config)
        findings.extend(data.findings(settings.import_caps()))
        findings.extend(LayerCheck.configured(index, config))
        self._result = DesignResult(
            tuple(sorted(findings, key=lambda f: (f.rule, f.path, f.line))),
            tuple(index.skipped),
            len(index.modules()),
        )
        return self

    @property
    def result(self) -> DesignResult:
        """Return the collected findings."""
        return self._result

    def module_key(self, path: Path) -> str:
        """Return the same unique file identity used by the rule inventories."""
        return self._index.key_for(path)
