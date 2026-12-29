"""When no usable comparison base exists: bootstrap-pass or fail closed."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .adoption import Adoption, Presence, Refs

TIP = "origin/main"


class Bases:
    """Decide the verdict when the base cannot be resolved or has no baseline.

    Only genuine first adoption bootstraps. With an in-tree baseline present,
    an unresolvable base means a stale or unfetched main: fail rather than
    trust a hand-editable file.
    """

    _refs: Refs
    _adoption: Adoption
    _store: Presence

    def __new__(cls, refs: Refs, adoption: Adoption, store: Presence) -> Self:
        """Build the decider over ``refs``, ``adoption`` and the baseline ``store``."""
        self = super().__new__(cls)
        self._refs = refs
        self._adoption = adoption
        self._store = store
        return self

    def unresolved(self, *, require_base: bool, base_ref: str | None) -> Verdict:
        """Judge a run whose base ref does not resolve.

        ``base_ref`` is the ref the run asked for, ``None`` for the merge base
        of origin/main and HEAD.
        """
        if require_base:
            return Verdict.refused(self.required(base_ref))
        if not self._store.exists():
            return Verdict.ok("first-adoption: no base and no in-tree baseline")
        return Verdict.refused(self.stale(base_ref))

    @classmethod
    def required(cls, base_ref: str | None) -> Failure:
        """Return the failure of a base ``--require-base`` needs and cannot resolve.

        A ``base_ref`` the run named is named back, escaped as ``stale``
        escapes it; ``None`` (the merge base of origin/main) names no ref.
        """
        if base_ref is None:
            return Failure("base-unresolvable")
        return Failure("base-ref-unresolvable", (cls.shown(base_ref),))

    @classmethod
    def stale(cls, base_ref: str | None) -> Failure:
        """Return the failure of a base that does not resolve beside a baseline.

        A ``base_ref`` the run named is named back, its non-printable
        characters escaped so a report line stays one line; ``None`` blames
        origin/main.
        """
        if base_ref is None:
            return Failure("base-stale")
        return Failure("base-ref-stale", (cls.shown(base_ref),))

    @staticmethod
    def shown(base_ref: str) -> str:
        """Return ``base_ref`` with its non-printable characters escaped.

        An empty or blank ref is quoted, so the message never names a blank.
        """
        if not base_ref.strip():
            return repr(base_ref)
        return "".join(c if c.isprintable() else repr(c)[1:-1] for c in base_ref)

    def undocumented(self, *, tripwire: bool) -> Verdict:
        """Judge a run whose base commit carries no baseline."""
        if tripwire:
            if not self._store.exists():
                return Verdict.refused(Failure("tripwire-no-baseline"))
            return Verdict.ok("tripwire: base predates baseline adoption")
        tip = self._refs.resolve(TIP)
        if tip is None:
            if self._store.exists():
                return Verdict.refused(Failure("tip-unresolvable"))
            return Verdict.ok("first-adoption: no base baseline and no tip")
        if self._adoption.adopted_at(tip):
            return Verdict.refused(Failure("base-predates-baseline"))
        return Verdict.ok("first-adoption: no baseline at base or tip")
