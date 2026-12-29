"""Check, update, relax and rebaseline for a gate that compares a total count."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.tallies import Tally, TallyRecord
from oo_ratchet.core.domain.tallyverdicts import TallyVerdict
from oo_ratchet.core.domain.totals import TotalReview
from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .auditedwrite import AuditedWrite
from .bases import Bases
from .tallyports import TallyPorts


class TallyOperation:
    """The operations over a gate's ports; each is given the tree's measured count.

    ``check`` compares, ``update`` records what ``check`` accepts, ``relax``
    writes an audited ceiling for one file and ``rebaseline`` resets the
    baseline.
    """

    _ports: TallyPorts

    def __new__(cls, ports: TallyPorts) -> Self:
        """Build the operation over the gate's ``ports``."""
        self = super().__new__(cls)
        self._ports = ports
        return self

    def check(
        self, tally: Tally, *, base_ref: str | None, require_base: bool, tripwire: bool
    ) -> TallyVerdict:
        """Return the verdict for the change from the base to the work tree.

        Compare the current total with a fresh count of the base source. The
        base side is a rescan of the base commit's real source, never the
        in-tree baseline file, so a stale file cannot turn an existing
        suppression into a new one.
        """
        return self._judged(
            tally, base_ref=base_ref, require_base=require_base, tripwire=tripwire
        )

    def update(
        self, tally: Tally, *, base_ref: str | None, require_base: bool
    ) -> TallyVerdict:
        """Write ``tally`` as the baseline if ``check`` would accept it.

        The judgement is ``check``'s, against the base commit's source. When it
        passed without comparing with a base scan, a baseline file that exists
        is not raised. A total ``check`` fails against the same base is never
        written; only ``rebaseline`` may record one. A write that compared
        nothing reports why it wrote.
        """
        judged = self._judged(
            tally, base_ref=base_ref, require_base=require_base, tripwire=False
        )
        if not judged.passed:
            return judged
        store = self._ports.store
        note = judged.verdict.note
        if not judged.compared and store.exists():
            if tally.total > store.total():
                return self._refused(
                    "raise-uncompared", str(store.total()), str(tally.total)
                )
            note = "uncompared: the total did not rise"
        record = TallyRecord("update", tally.total, tally.by_category)
        AuditedWrite(store, self._ports.audit).save(tally, record)
        return self._written(store.path, record, note=note)

    def _judged(
        self,
        tally: Tally,
        *,
        base_ref: str | None,
        require_base: bool,
        tripwire: bool,
    ) -> TallyVerdict:
        """Judge ``tally`` against the base; only a comparison sets ``totals``."""
        history = self._ports.history
        bases = Bases(history, history, self._ports.store)
        base = history.resolve(base_ref)
        if base is None:
            return TallyVerdict(
                bases.unresolved(require_base=require_base, base_ref=base_ref)
            )
        base_tally = history.tally_at(base)
        if base_tally is None:
            return TallyVerdict(bases.undocumented(tripwire=tripwire))
        ledger = self._ports.ledger.surviving(history.ledger_at(base))
        review = TotalReview.of(base_tally, tally, ledger)
        failures = (Failure("suppression-increase"),) if review.increased else ()
        return TallyVerdict(Verdict(failures=failures), totals=review)

    def relax(
        self,
        tally: Tally,
        *,
        target: str,
        base_ref: str | None,
        file: str,
        justify: str,
    ) -> TallyVerdict:
        """Refuse without a justification, a base or a rise; else write the ceiling.

        Record an audited ceiling for one file at its current count. A write
        never bootstraps: an unresolvable or absent base is a failure.
        """
        if not justify.strip():
            return self._refused("blank-justification")
        history = self._ports.history
        base = history.resolve(base_ref)
        if base is None:
            return self._refused("relax-no-base", repr(base_ref))
        base_tally = history.tally_at(base)
        if base_tally is None:
            return self._refused("relax-absent-base", target, base)
        current, baseline = tally.file_total(file), base_tally.file_total(file)
        if current <= baseline:
            return self._refused("nothing-to-relax", file)
        ledger = self._ports.ledger
        record = TallyRecord(
            "relaxed",
            file=file,
            before=baseline,
            after=current,
            reason=justify,
            commit=history.head(),
        )
        AuditedWrite(ledger, self._ports.audit).save(
            ledger.with_ceiling(file, current, justify), record
        )
        return self._written(ledger.path, record)

    def rebaseline(
        self, tally: Tally, *, reason: str, source: str | None
    ) -> TallyVerdict:
        """Write ``tally`` and audit it, whatever the old total.

        Reset the baseline to the current counts: the one write that may record
        a total ``check`` fails against the same base. Once a baseline exists a
        blank ``reason`` refuses; the first needs none.
        """
        store = self._ports.store
        if store.exists() and not reason.strip():
            return self._refused("blank-reason")
        before = store.total() if store.exists() else None
        record = TallyRecord(
            "rebaseline",
            tally.total,
            tally.by_category,
            before=before,
            reason=reason.strip() or None,
            source=source,
            commit=self._ports.history.head(),
        )
        AuditedWrite(store, self._ports.audit).save(tally, record)
        return self._written(store.path, record)

    @staticmethod
    def _refused(kind: str, *subjects: str) -> TallyVerdict:
        return TallyVerdict(Verdict.refused(Failure(kind, subjects)))

    @staticmethod
    def _written(path: str, record: TallyRecord, *, note: str = "") -> TallyVerdict:
        return TallyVerdict(Verdict.ok(note, written=(path,)), record=record)
