"""When no usable comparison base exists: bootstrap-pass or fail closed."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .adoption import Adoption, Presence

TIP = "origin/main"


class Bases:
    """Decide the verdict when the base cannot be resolved or has no baseline.

    Only genuine first adoption bootstraps. With an in-tree baseline present,
    an unresolvable base means a stale or unfetched main: fail rather than
    trust a hand-editable file.
    """

    _history: Adoption
    _store: Presence

    def __new__(cls, history: Adoption, store: Presence) -> Self:
        """Build the decider from the git ``history`` and the baseline ``store``."""
        self = super().__new__(cls)
        self._history = history
        self._store = store
        return self

    def unresolved(self, *, require_base: bool, base_ref: str | None) -> Verdict:
        """Judge a run whose base ref does not resolve.

        ``base_ref`` is the ref the run asked for, ``None`` for the merge base
        of origin/main and HEAD.
        """
        if require_base:
            return Verdict.refused(Failure("base-unresolvable"))
        if not self._store.exists():
            return Verdict.ok("first-adoption: no base and no in-tree baseline")
        return Verdict.refused(self.stale(base_ref))

    @staticmethod
    def stale(base_ref: str | None) -> Failure:
        """Return the failure of a base that does not resolve beside a baseline.

        A ``base_ref`` the run named is named back, every character outside
        printable ASCII escaped so a report line stays one line and encodes on
        any stdout; ``None`` blames origin/main.
        """
        if base_ref is None:
            return Failure("base-stale")
        shown = "".join(
            c if " " <= c <= "~" else c.encode("unicode_escape").decode("ascii")
            for c in base_ref
        )
        return Failure("base-ref-stale", (shown,))

    def undocumented(self, *, tripwire: bool) -> Verdict:
        """Judge a run whose base commit carries no baseline."""
        if tripwire:
            if not self._store.exists():
                return Verdict.refused(Failure("tripwire-no-baseline"))
            return Verdict.ok("tripwire: base predates baseline adoption")
        tip = self._history.resolve(TIP)
        if tip is None:
            if self._store.exists():
                return Verdict.refused(Failure("tip-unresolvable"))
            return Verdict.ok("first-adoption: no base baseline and no tip")
        if self._history.adopted_at(tip):
            return Verdict.refused(Failure("base-predates-baseline"))
        return Verdict.ok("first-adoption: no baseline at base or tip")
