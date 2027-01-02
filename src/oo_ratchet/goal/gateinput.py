"""The gauges of the goal command: each reads one check's gaps from a scan."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.application.goalports import Gauge
from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.reviewed import Seen
from oo_ratchet.design.scan import DesignScanner
from oo_ratchet.layers.package_edges import PackageEdges
from oo_ratchet.layers.scan import LayerScan

from .metricscan import UnscannableSourceError as UnscannableSourceError

if TYPE_CHECKING:
    from oo_ratchet.core.application.sourceports import SourceTree
    from oo_ratchet.core.domain.findings import Finding
    from oo_ratchet.core.domain.goalspec import Target
    from oo_ratchet.core.domain.tallies import Tally

    from .reviewedpaths import ReviewedPaths


class LayersGauge(Gauge):
    """The layers check as gaps: refused imports, IO imports, unplaced modules."""

    NAME = "layers"

    _scan: LayerScan
    _src: SourceTree

    def __new__(cls, scan: LayerScan, src: SourceTree) -> Self:
        """Bind the layers scan and the source tree it was made from."""
        self = super().__new__(cls)
        self._scan = scan
        self._src = src
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self.NAME

    def gaps(self) -> tuple[Gap, ...]:
        """Return a gap for each problem the layers gate fails a scan on."""
        return (
            *self._edges(),
            *self._unplaced(),
            *self._climbing(),
            *self._empty(),
        )

    def rings(self) -> dict[str, str]:
        """Return the layer of each module a layer claims."""
        return {m: r for m, r in self._scan.rings().items() if r is not None}

    def modules(self) -> frozenset[str]:
        """Return every scanned module."""
        return frozenset(self._scan.modules)

    def layer_names(self) -> frozenset[str]:
        """Return the names of the declared layers."""
        return frozenset(self._scan.config.layer_names())

    def _edges(self) -> tuple[Gap, ...]:
        io = self._scan.io_edges
        return tuple(
            Gap(
                self.NAME,
                "io-edge" if v.edge in io else "layer-edge",
                v.edge.source,
                v.edge.target,
                0,
                str(v),
            )
            for v in self._scan.violations
        )

    def _unplaced(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(self.NAME, "unassigned-module", m, "", 0, f"no layer claims {m}")
            for m in self._scan.unassigned
        )

    def _climbing(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(self.NAME, "unresolvable-import", module, target, 0, site)
            for module, site, target in self._unresolvable()
        )

    def _unresolvable(self) -> list[tuple[str, str, str]]:
        """Return ``(module, path:line, target)`` of imports climbing past the root.

        LayerScan keeps only the sites, not the importing module, and may not
        grow another accessor (its cohesion is at its cap), so the gauge asks
        the same edge extractor the scan used.
        """
        index = ModuleIndex(self._src)
        return PackageEdges(index, self._scan.config).unresolvable()

    def _unmatched(self) -> list[str]:
        used = set(self._scan.rings().values())
        return [n for n in self._scan.config.layer_names() if n not in used]

    def _empty(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(
                self.NAME,
                "unmatched-layer",
                name,
                "",
                0,
                f"layer {name!r} matches no module",
            )
            for name in self._unmatched()
        ) + tuple(
            Gap(
                self.NAME,
                "unmatched-layer",
                name,
                prefix,
                0,
                f"layer {name!r}: {prefix!r} matches no module",
            )
            for name, prefix in self._scan.config.idle_prefixes(self._scan.modules)
        )


class DesignGauge(Gauge):
    """The design check as gaps: one per finding of a rule the target counts.

    A finding the target records as reviewed is not a gap.
    """

    _check: str
    _target: Target
    _scanner: DesignScanner
    _paths: ReviewedPaths

    def __new__(
        cls, check: str, target: Target, scanner: DesignScanner, paths: ReviewedPaths
    ) -> Self:
        """Bind the check name, its target, the design scanner and the paths.

        ``paths`` spells a finding's file as a reviewed record does.
        """
        self = super().__new__(cls)
        self._check = check
        self._target = target
        self._scanner = scanner
        self._paths = paths
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self._check

    def gaps(self) -> tuple[Gap, ...]:
        """Return a gap for each finding of a counted rule that is not reviewed.

        Raises:
            UnscannableSourceError: a source file cannot be parsed.
        """
        self._require_scannable()
        reviews = self._target.reviewed
        return tuple(
            self._gap(f) for f in self._counted() if not reviews.covers(self._seen(f))
        )

    def require_current(self) -> None:
        """Raise GoalConfigError when a reviewed record names no finding.

        Raise it too when a record names several findings, or a file the
        project does not have. The working tree is held to this, so a record
        does not outlive its finding. A scratch checkout of another commit is
        not: the finding a record names may not be there yet. A record of a
        file outside this scan is left alone.
        """
        self._require_scannable()
        reviews = self._target.reviewed
        fault = self._paths.fault(reviews) or reviews.fault(
            map(self._seen, self._counted()), self._paths.scanned()
        )
        if fault is not None:
            msg = f"[tool.oo-ratchet.goal.{self._check}]: {fault}"
            raise GoalConfigError(msg)

    def _seen(self, f: Finding) -> Seen:
        """Return ``f`` as a reviewed record names it."""
        path = self._paths.relative(Path(f.path))
        return Seen((f.rule, path, f.symbol), f.detail.partition(";")[0])

    def _counted(self) -> tuple[Finding, ...]:
        rules = self._target.rules
        return tuple(f for f in self._scanner.result.findings if f.rule in rules)

    def _require_scannable(self) -> None:
        skipped = self._scanner.result.skipped
        if skipped:
            names = ", ".join(sorted(str(p) for p in skipped))
            msg = f"cannot parse {names}: the design scan would be incomplete"
            raise UnscannableSourceError(msg)

    def _gap(self, f: Finding) -> Gap:
        """Return the gap of one finding: tier 0 for a ``Rules.TIER0`` rule, else 1."""
        tier = 0 if f.rule in Rules.TIER0 else 1
        path = Path(f.path)
        module = self._scanner.module_key(path)
        package = self._scanner.package(path)
        return Gap(
            self._check, f.rule, module, f.symbol, tier, f.detail, f.size, package
        )


class SuppressionsGauge(Gauge):
    """The suppressions check as gaps: one per suppression comment or ignore."""

    NAME = "suppressions"
    TIER = 2

    _tally: Tally

    def __new__(cls, tally: Tally) -> Self:
        """Bind the suppression tally the gaps are read from."""
        self = super().__new__(cls)
        self._tally = tally
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self.NAME

    def gaps(self) -> tuple[Gap, ...]:
        """Return one gap per counted suppression, repeated by its count."""
        return tuple(
            gap for path in sorted(self._tally.paths()) for gap in self._file(path)
        )

    def _file(self, path: str) -> list[Gap]:
        counts = self._tally.by_file[path]
        return [
            Gap(self.NAME, category, path, "", self.TIER, f"{category} in {path}")
            for category, count in sorted(counts.items())
            for _ in range(count)
        ]
