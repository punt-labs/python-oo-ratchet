"""Check and update for the layers gate: a baseline of edges that may only shrink."""

from __future__ import annotations

import logging
from typing import Self

from oo_ratchet.core.domain.edges import EdgeBook, EdgeRecord, EdgeReview, EdgeVerdict
from oo_ratchet.core.domain.layer_edges import Edge
from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .bases import Bases
from .edgeports import EdgePorts, Survey

_logger = logging.getLogger(__name__)


class EdgeOperation:
    """An operation over the layers gate's ports, given the scan of the tree."""

    _ports: EdgePorts

    def __new__(cls, ports: EdgePorts) -> Self:
        """Build the operation over the layers gate's ``ports``."""
        self = super().__new__(cls)
        self._ports = ports
        return self

    @staticmethod
    def _refused(kind: str, *subjects: str) -> EdgeVerdict:
        return EdgeVerdict(Verdict.refused(Failure(kind, subjects)))


class EdgeCheck(EdgeOperation):
    """Compare a scan with the in-tree baseline, the base baseline and base config.

    Fails on a violating edge the baseline lacks, a baselined edge that no longer
    violates, a baseline that holds an edge the base did not, an edge that
    violates under the base's layer config, and a policy that widens imports.
    """

    def run(
        self,
        scan: Survey,
        *,
        base_ref: str | None,
        require_base: bool,
        tripwire: bool,
        allow_config_change: bool,
    ) -> EdgeVerdict:
        """Return the verdict for the change from the base to the work tree."""
        history, store = self._ports.history, self._ports.store
        bases = Bases(history, store)
        base = history.resolve(base_ref)
        allow = allow_config_change
        if base is None:
            first = bases.unresolved(require_base=require_base, base_ref=base_ref)
            return self._bootstrap(first, scan, "", allow_config_change=allow)
        if not history.adopted_at(base):
            first = bases.undocumented(tripwire=tripwire)
            return self._bootstrap(first, scan, base, allow_config_change=allow)
        if not store.exists():
            return self._refused("tree-no-baseline")
        return self._review(
            scan,
            self._base_edges(scan, base),
            base,
            compare=True,
            allow_config_change=allow,
        )

    def _bootstrap(
        self, first: Verdict, scan: Survey, base: str, *, allow_config_change: bool
    ) -> EdgeVerdict:
        """Review the tree with no base rows, unless ``first`` refused to."""
        if not first.passed:
            return EdgeVerdict(first)
        return self._review(scan, None, base, allow_config_change=allow_config_change)

    def _base_edges(self, scan: Survey, base: str) -> frozenset[Edge] | None:
        """Return the package's rows at ``base``; ``None`` if it is new since then."""
        history = self._ports.history
        at_base = history.edges_at(base)
        scoped = frozenset[Edge]() if at_base is None else at_base.scoped(scan.package)
        adopting = not scoped and not history.has_package(base, scan.package)
        return None if adopting else scoped

    def _review(
        self,
        scan: Survey,
        base_edges: frozenset[Edge] | None,
        base: str,
        *,
        compare: bool = False,
        allow_config_change: bool,
    ) -> EdgeVerdict:
        recorded = self._ports.store.book().scoped(scan.package)
        wanted = self._wanted(
            scan, recorded, base_edges, allow_config_change=allow_config_change
        )
        rows, notes = self._ports.tighten(scan, base, wanted)
        accepted = rows | (scan.io_edges if allow_config_change else frozenset[Edge]())
        under_base, widened, relabelled = (
            self._against(scan, base, base_edges, accepted) if compare else ((), (), ())
        )
        review = EdgeReview(
            scan.violations,
            recorded,
            len(scan.modules),
            len(scan.unassigned),
            base_edges,
            under_base,
            () if allow_config_change else widened,
            accepted,
            scan.problems,
            () if allow_config_change else relabelled,
        )
        return EdgeVerdict(
            Verdict(failures=review.failures()),
            review=review,
            purity=scan.io_edges,
            base=base,
            notes=notes,
        )

    @staticmethod
    def _wanted(
        scan: Survey,
        recorded: frozenset[Edge],
        base_edges: frozenset[Edge] | None,
        *,
        allow_config_change: bool,
    ) -> frozenset[Edge]:
        """Return the baseline rows the base lacked, if they may be accepted."""
        if base_edges is None or not allow_config_change:
            return frozenset()
        return recorded - base_edges - scan.io_edges

    def _against(
        self,
        scan: Survey,
        base: str,
        base_edges: frozenset[Edge] | None,
        accepted: frozenset[Edge],
    ) -> tuple[tuple[Edge, ...], tuple[str, ...], tuple[str, ...]]:
        """Return the edges only the base config condemns, with two lists.

        The other two are how the policy widened and the modules whose layer
        change loosens it.

        A baselined edge the base config still condemns in this code, but the
        current config does not, was dropped by the policy, not by a code fix:
        it counts as a widening. With no config at the base there is nothing to
        compare.
        """
        history = self._ports.history
        config = history.policy_at(
            base, scan.config_path, strict=base_edges is not None
        )
        if config is None:
            return (), (), ()
        shared = history.shared_at(base, scan.modules, scan.package)
        held = frozenset(
            () if base_edges is None else scan.held_edges(config, shared, accepted)
        )
        known = base_edges or frozenset()
        dropped = sorted((held & known) - scan.edges)
        widened = (
            *scan.widened_over(config),
            *(
                f"baselined edge {e} no longer violates under the current layers"
                for e in dropped
            ),
        )
        relabelled = tuple(scan.relabelled_over(config, shared))
        return tuple(sorted(held - known)), widened, relabelled


class EdgeUpdate(EdgeOperation):
    """Write the scan's violations as the baseline; never add one.

    With no rows for the package yet, every current violation is adopted. With
    some, a violation they lack is refused and nothing is written.
    """

    def run(
        self, scan: Survey, *, source: str | None, config_change: bool
    ) -> EdgeVerdict:
        """Write the baseline and the audit entry, or refuse and write nothing.

        ``config_change`` lets the update add domain-purity edges and the edges a
        policy tightening newly condemns, and only those, and records the
        modules whose layer changed since the merge base. That is measured
        before anything is written; an unresolvable merge base
        refuses the update. The audit record is built before the baseline is
        saved; if appending it fails in any way, an interrupt included, the
        previous baseline is put back and the failure is raised. That keeps the
        two in step because an ``EdgeAudit`` append that raises adds no line.
        """
        store = self._ports.store
        known = store.book().scoped(scan.package)
        base = self._ports.history.resolve(None) if config_change else None
        wanted = self._added(scan, known, config_change=config_change)
        rows, notes = self._ports.tighten(scan, base, wanted)
        permitted = rows | (scan.io_edges if config_change else frozenset[Edge]())
        refusal = self._refusal(scan, permitted, notes)
        if refusal is not None:
            return refusal
        moved = self._moved(scan)
        if moved is None:
            if config_change:
                return self._refused("update-base-unresolvable")
            moved = {}
        book = store.book()
        current = scan.edges
        recorded = book.scoped(scan.package)
        adopting = not recorded
        retired = book.rooted_in(self._dead(book, scan.package))
        record = EdgeRecord(
            "adopt" if adopting else "pass",
            len(scan.modules),
            len(current),
            current if adopting else (current & permitted) - recorded,
            recorded - current,
            self._ports.history.head(),
            source,
            config_change,
            retired,
            moved,
            base,
        )
        before = store.snapshot()
        store.save(book.replaced(recorded | retired, current))
        try:
            self._ports.audit.append(record)
        except BaseException as original:
            self._put_back(before, original)
            raise
        return EdgeVerdict(
            Verdict.ok(written=(store.path,)), record=record, notes=notes
        )

    @staticmethod
    def _added(
        scan: Survey, known: frozenset[Edge], *, config_change: bool
    ) -> frozenset[Edge]:
        """Return the new rows an update would write to a baseline that has some."""
        if not (config_change and known):
            return frozenset()
        return scan.edges - known - scan.io_edges

    def _put_back(self, before: str | None, original: BaseException) -> None:
        """Restore the baseline ``before`` the failed audit append ``original``.

        If the restore fails too, say which baseline is left without its audit
        entry and raise ``original`` with the restore error as its cause.
        """
        store = self._ports.store
        try:
            store.restore(before)
        except Exception as restore_error:
            _logger.error(
                "layers baseline %s was left without its audit entry: %s",
                store.path,
                restore_error,
            )
            raise original from restore_error

    def _refusal(
        self, scan: Survey, permitted: frozenset[Edge], notes: tuple[str, ...]
    ) -> EdgeVerdict | None:
        known = self._ports.store.book().scoped(scan.package)
        added = (
            [str(e) for e in sorted(scan.edges - known - permitted)] if known else []
        )
        refusals = (
            ("refuse-problems", list(scan.problems)),
            ("refuse-new", added),
        )
        for kind, rows in refusals:
            if rows:
                verdict = Verdict(failures=(Failure(kind, tuple(rows)),))
                return EdgeVerdict(verdict, purity=scan.io_edges, notes=notes)
        return None

    def _moved(self, scan: Survey) -> dict[str, tuple[str | None, str | None]] | None:
        """Return the modules whose layer changed since the merge base of main.

        Nothing moved when the base has no layer config; ``None`` when the
        merge base cannot be resolved, so the moves cannot be measured.
        """
        history = self._ports.history
        base = history.resolve(None)
        if base is None:
            return None
        config = history.policy_at(base, scan.config_path, strict=False)
        if config is None:
            return {}
        shared = history.shared_at(base, scan.modules, scan.package)
        return scan.moved_over(config, shared)

    def _dead(self, book: EdgeBook, package: str) -> set[str]:
        """Return the roots of other packages whose directory no longer exists."""
        tree = self._ports.tree
        gone = book.foreign_roots(package)
        return {n for n in gone if n.isidentifier() and not tree.has_package(n)}
