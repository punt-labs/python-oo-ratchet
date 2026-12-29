"""The committed rows a scoped bless is judged against."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Self

from oo_ratchet.core.domain.scores import Rows
from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .bases import Bases
from .ports import CommittedState, History


@dataclass(frozen=True, slots=True)
class BlessBase:
    """The baseline at the comparison base, and the renames since it.

    A scoped bless judges a file by the row the next check will use: the row of
    the file at the base, or of the path it was renamed from. With the in-tree
    rows standing in, a row already carried to the new path is found there.
    """

    rows: Rows = field(default_factory=lambda: Rows())
    renames: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    ref: str | None = None

    def row(self, path: str) -> dict[str, float] | None:
        """Return the base row of ``path``, following a rename."""
        row = self.rows.get(self.renames.get(path, path))
        return self.rows.get(path) if row is None else row

    def forget_predecessor(self, rows: Rows, path: str) -> None:
        """Drop from ``rows`` the path ``path`` was renamed from, if it was."""
        old = self.renames.get(path)
        if old is not None and old != path:
            rows.pop(old, None)

    @staticmethod
    def refusal(
        history: History, base_ref: str | None, *, require_base: bool
    ) -> Verdict | None:
        """Return the refusal of a base that does not resolve, or None.

        A named ref that does not resolve refuses; so does no base at all under
        ``--require-base``. A whole-tree reset needs only this: it replaces
        every row, so it needs no baseline at the base.
        """
        if history.resolve(base_ref) is not None:
            return None
        if base_ref is not None:
            return Verdict.refused(Failure("bless-bad-ref", (Bases.shown(base_ref),)))
        if require_base:
            return Verdict.refused(Failure("base-unresolvable"))
        return None

    @classmethod
    def in_tree(cls, history: History, rows: Rows) -> Self:
        """Return the in-tree ``rows``, standing in for a base that was not loaded."""
        ref = history.resolve(None)
        renames = {} if ref is None else dict(history.changes_since(ref).renames)
        return cls(rows, renames, ref)

    @classmethod
    def load(
        cls,
        history: History,
        committed: CommittedState,
        base_ref: str | None,
        *,
        require_base: bool,
    ) -> Self | Verdict | None:
        """Return the base a bless compares with, or the refusal that stops it.

        An explicit ref that does not resolve, or no base under
        ``--require-base``, refuses. With no base at all (a local first
        adoption) there is none, and the in-tree rows stand in.
        """
        base = history.resolve(base_ref)
        if base is None:
            if base_ref is not None:
                return Verdict.refused(
                    Failure("bless-bad-ref", (Bases.shown(base_ref),))
                )
            if require_base:
                return Verdict.refused(Failure("base-unresolvable"))
            return None
        reference = committed.baseline_at(base)
        if not reference and require_base:
            return Verdict.refused(Failure("bless-no-base-baseline"))
        renames = dict(history.changes_since(base).renames)
        return cls(reference or {}, renames, base)
