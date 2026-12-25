"""What the OO gate needs to know about one command line."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from oo_ratchet.source_set import Source


class Requested(Protocol):
    """A parsed OO command line: the target, the action and its modifiers.

    Read-only, so a frozen options object satisfies it.
    """

    @property
    def src(self) -> Source:
        """Return the source selection to scan."""
        ...

    @property
    def roots(self) -> tuple[Path, ...]:
        """Return the directories or files of the source selection."""
        ...

    @property
    def present(self) -> bool:
        """Return whether ``src`` is there; raise when the scan cannot tell."""
        ...

    @property
    def check(self) -> bool:
        """Return whether to run the ratchet check."""
        ...

    @property
    def update(self) -> bool:
        """Return whether to update the baseline for the scoped files."""
        ...

    @property
    def reconcile(self) -> bool:
        """Return whether to reconcile the baseline over the whole tree."""
        ...

    @property
    def rebaseline(self) -> bool:
        """Return whether to reset the baseline over the whole tree."""
        ...

    @property
    def log(self) -> bool:
        """Return whether to show the audit history."""
        ...

    @property
    def json(self) -> bool:
        """Return whether to emit the scores as JSON."""
        ...

    @property
    def threshold(self) -> bool:
        """Return whether to add the per-file table."""
        ...

    @property
    def audit_completeness(self) -> bool:
        """Return whether to fail when a scored file is not in the baseline."""
        ...

    @property
    def relax(self) -> str | None:
        """Return the file whose baseline to relax, ``None`` when not relaxing."""
        ...

    @property
    def rebaseline_files(self) -> tuple[str, ...] | None:
        """Return the files whose baseline to bless, ``None`` when not blessing."""
        ...

    @property
    def justify(self) -> str:
        """Return the justification recorded for a relax."""
        ...

    @property
    def reason(self) -> str:
        """Return the reason recorded for a rebaseline or a file bless."""
        ...

    @property
    def base_ref(self) -> str | None:
        """Return the comparison base commit; None selects ``origin/main``'s merge base.

        With None and no ``origin/main``, the base is unresolved.
        """
        ...

    @property
    def require_base(self) -> bool:
        """Return whether an unresolvable base fails the check."""
        ...

    @property
    def allow_no_improvement(self) -> bool:
        """Return whether the must-improve rule is waived; regressions fail."""
        ...

    @property
    def tripwire(self) -> bool:
        """Return whether an absent base baseline passes as the adoption merge."""
        ...

    @property
    def allow_ci_write(self) -> bool:
        """Return whether baseline writes are permitted under CI."""
        ...

    @property
    def source(self) -> str | None:
        """Return the audit source recorded with a write, ``None`` if none."""
        ...

    @property
    def advise(self) -> bool:
        """Return whether measured failures are softened to advice."""
        ...
