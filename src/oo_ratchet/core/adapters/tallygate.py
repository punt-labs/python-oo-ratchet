"""A total-count gate wired to a repository: its operations, rendered."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.application.tallyops import (
    TallyCheck,
    TallyRebaseline,
    TallyRelax,
    TallyUpdate,
)
from oo_ratchet.core.application.tallyports import TallyPorts
from oo_ratchet.core.domain.tallyverdicts import TallyVerdict

from .auditview import AuditView
from .gatecli import GateCli
from .tallycli import TallyCli
from .tallyrepo import TallyRepo
from .tallystate import GateFiles, TallyState

if TYPE_CHECKING:
    from oo_ratchet.core.domain.tallies import Tally
    from oo_ratchet.source_set import Source

    from .gitrepo import GitRepo


Report = tuple[list[str], int]


class _TallySession:
    """The repository a tally gate runs in: its history, state and ports.

    The history, root and state are read when the session is built; the ports
    are opened on first use and kept.
    """

    _files: GateFiles
    _target: Source
    _scan: Callable[[Source, Path], Tally]
    _git: GitRepo
    _root: Path
    _state: TallyState
    _ports: TallyPorts | None

    def __new__(
        cls, files: GateFiles, target: Source, scan: Callable[[Source, Path], Tally]
    ) -> Self:
        """Open the repository at the working directory for ``files``.

        Raises:
            StateError: a state directory is a link, a state file exists in both
                places, or a legacy file cannot be moved.
            IncompleteScanError: git refuses the repository at the working
                directory.
        """
        self = super().__new__(cls)
        self._files = files
        self._target = target
        self._scan = scan
        self._git = TallyState.history(Path.cwd(), files)
        self._root = self._git.project_root()
        self._state = TallyState(self._root, files)
        self._ports = None
        return self

    @property
    def root(self) -> Path:
        """Return the repository root, the working directory outside a repo."""
        return self._root

    @property
    def target(self) -> Source:
        """Return the source selection the gate counts."""
        return self._target

    @property
    def audit_path(self) -> Path:
        """Return the path of the gate's audit log."""
        return self._files.audit.path(self._root)

    def ports(self) -> TallyPorts:
        """Return the gate's ports, reading the recorded state on first use."""
        if self._ports is None:
            files, root = self._files, self._root
            history = TallyRepo(self._git, self._target, root, self._scan, files.ledger)
            self._ports = TallyPorts(
                history,
                self._state.baseline(),
                self._state.ledger(),
                self._state.audit(),
            )
        return self._ports


class TallyGate:
    """Run a total-count gate's operations in a repository.

    Each operation returns the report lines and the exit code. ``scan`` is the
    gate's scanner: it counts a source selection, in the work tree or at a
    commit.
    """

    _session: _TallySession
    _views: TallyCli

    def __new__(
        cls, files: GateFiles, target: Source, scan: Callable[[Source, Path], Tally]
    ) -> Self:
        """Wire the gate to its state files, scan target and scan function.

        The repository is the one at the working directory.

        Raises:
            StateError: a state directory is a link, a state file exists in both
                places, or a legacy file cannot be moved.
            IncompleteScanError: git refuses the repository at the working
                directory.
        """
        self = super().__new__(cls)
        self._session = _TallySession(files, target, scan)
        self._views = TallyCli(files.ledger.relative)
        return self

    @classmethod
    def suppressions(
        cls, target: Source, scan: Callable[[Source, Path], Tally]
    ) -> Self:
        """Return the suppressions gate, wired to its state files."""
        return cls(GateFiles.SUPPRESSIONS, target, scan)

    @property
    def root(self) -> Path:
        """Return the repository root, the working directory outside a repo."""
        return self._session.root

    def prepare(self) -> None:
        """Read the recorded state; a corrupt baseline or ledger fails here."""
        self._session.ports()

    def check(
        self,
        tally: Tally,
        *,
        base_ref: str | None,
        require_base: bool,
        tripwire: bool,
        advise: bool = False,
    ) -> Report:
        """Compare ``tally`` with the source at the base."""
        check = TallyCheck(self._open())
        return self._report(
            check.run(
                tally, base_ref=base_ref, require_base=require_base, tripwire=tripwire
            ),
            advise=advise,
        )

    def log(self) -> Report:
        """Return the audit history.

        Raises:
            StateError: the audit log is unreadable or holds a corrupt entry.
        """
        return _TallyAuditView(self._session.audit_path, "suppression").lines(), 0

    def update(self, tally: Tally, *, allow_ci_write: bool) -> Report:
        """Record ``tally`` as the baseline, never loosening it."""
        blocked = self._blocked(allow_ci_write=allow_ci_write)
        if blocked is not None:
            return blocked
        return self._report(TallyUpdate(self._open()).run(tally))

    def rebaseline(
        self,
        tally: Tally,
        *,
        reason: str,
        source: str | None,
        allow_ci_write: bool,
    ) -> Report:
        """Reset the baseline to ``tally``, with an audited reason."""
        blocked = self._blocked(allow_ci_write=allow_ci_write)
        if blocked is not None:
            return blocked
        rebaseline = TallyRebaseline(self._open())
        return self._report(rebaseline.run(tally, reason=reason, source=source))

    def relax(
        self,
        tally: Tally,
        *,
        base_ref: str | None,
        file: str,
        justify: str,
        allow_ci_write: bool,
    ) -> Report:
        """Record a justified ceiling for ``file`` at its current count."""
        blocked = self._blocked(allow_ci_write=allow_ci_write)
        if blocked is not None:
            return blocked
        relax = TallyRelax(self._open())
        verdict = relax.run(
            tally,
            target=str(self._session.target),
            base_ref=base_ref,
            file=file,
            justify=justify,
        )
        return self._report(verdict)

    def _open(self) -> TallyPorts:
        return self._session.ports()

    def _blocked(self, *, allow_ci_write: bool) -> Report | None:
        refusal = GateCli.write_blocked(allow_ci_write=allow_ci_write)
        return None if refusal is None else self._report(TallyVerdict(refusal))

    def _report(self, result: TallyVerdict, *, advise: bool = False) -> Report:
        lines = [
            *self._views.text(result),
            *self._views.advice(result.failures, advise=advise),
        ]
        return lines, self._views.exit_code(result, advise=advise)


class _TallyAuditView(AuditView):
    """Render a total-count gate's audit log: the total and the verdict.

    An entry without a verdict is a plain baseline update. A relax entry
    counts one file, not the total: its row has no total and names the file
    with its count before and after.
    """

    HEAD = f"\n{'Timestamp':<22} {'Total':>7} {'Verdict':>16}  Reason"

    @staticmethod
    def _row(entry: dict[str, object]) -> str:
        return (
            f"{entry.get('ts', '?')!s:<22} {entry.get('total', '-')!s:>7} "
            f"{entry.get('verdict', 'update')!s:>16}  "
            f"{_TallyAuditView._counted(entry)}{entry.get('reason') or ''!s}"
        ).rstrip()

    @staticmethod
    def _counted(entry: dict[str, object]) -> str:
        """Return the file a relax entry counted and its counts, else nothing."""
        if "file" not in entry:
            return ""
        return f"{entry['file']} {entry.get('before')} -> {entry.get('after')}: "
