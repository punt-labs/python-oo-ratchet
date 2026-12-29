"""A total-count gate wired to a repository: its operations, rendered."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self

from oo_ratchet.core.adapters.gatecli import GateCli
from oo_ratchet.core.adapters.outcomelog import OutcomeLog
from oo_ratchet.core.application.tallyops import (
    TallyOperation,
)
from oo_ratchet.core.application.tallyports import TallyPorts
from oo_ratchet.core.domain.tallyverdicts import TallyVerdict
from oo_ratchet.core.domain.verdicts import Failure

from .auditview import AuditView
from .tallyrepo import TallyRepo
from .tallystate import GateFiles, TallyState

if TYPE_CHECKING:
    from oo_ratchet.core.domain.tallies import Tally, TallyRecord
    from oo_ratchet.core.domain.totals import TotalReview
    from oo_ratchet.source_set import Source

    from .gitrepo import GitRepo


Report = tuple[list[str], int]


class _TallyCli:
    """Render a ``TallyVerdict`` of a total-count gate as report lines.

    ``ledger`` names the ceiling ledger a waived total points to.
    """

    MESSAGES: ClassVar[dict[str, str]] = {
        "base-unresolvable": "base ref unresolvable and --require-base is set",
        "base-ref-unresolvable": GateCli.REQUIRED_REF,
        "base-stale": (
            "cannot resolve merge-base (origin/main unfetched or stale) with an "
            "in-tree baseline present; fetch origin/main or pass --base-ref"
        ),
        "base-ref-stale": GateCli.STALE_REF,
        "tripwire-no-baseline": (
            "--tripwire with no baseline on main; only the adoption commit "
            "that adds the baseline may bootstrap"
        ),
        "tip-unresolvable": (
            "base has no scanned source tree and origin/main is unresolvable "
            "with an in-tree baseline present; fetch origin/main"
        ),
        "base-predates-baseline": (
            "base commit predates the scanned source tree; rebase onto current main"
        ),
        "ci-write": (
            "refusing to write suppression baseline under GITHUB_ACTIONS "
            "without --allow-ci-write"
        ),
        "blank-justification": "relax requires a non-empty --justify",
        "blank-reason": (
            "rebaseline needs a non-blank --reason once a baseline exists"
        ),
        "relax-no-base": (
            "cannot resolve comparison base for relax (base_ref={0}); "
            "nothing was relaxed"
        ),
        "relax-absent-base": "{0} does not exist at base {1}; nothing was relaxed",
        "nothing-to-relax": "nothing to relax for {0} (no rise)",
        "raise-uncompared": (
            "no base scan to compare with; refusing to raise the suppression "
            "baseline ({0} -> {1}). To record it, run `oo-ratchet suppressions "
            "rebaseline` with --reason TEXT"
        ),
    }
    BOOTSTRAPS: ClassVar[dict[str, str]] = {
        "first-adoption: no base and no in-tree baseline": (
            "No base and no in-tree baseline -- first-adoption bootstrap pass"
        ),
        "tripwire: base predates baseline adoption": (
            "Base predates baseline adoption on push tripwire -- "
            "one-time bootstrap pass"
        ),
        "first-adoption: no base baseline and no tip": (
            "No source tree at base and no origin/main -- first-adoption bootstrap pass"
        ),
        "first-adoption: no baseline at base or tip": (
            "No source tree at base or origin/main tip -- first-adoption bootstrap pass"
        ),
    }

    _ledger: str

    def __new__(cls, ledger: str) -> Self:
        """Bind the views to the relax ledger path ``ledger``."""
        self = super().__new__(cls)
        self._ledger = ledger
        return self

    @staticmethod
    def advice(failures: Iterable[Failure], *, advise: bool) -> list[str]:
        """Return the line marking a failure that advise mode softened."""
        return Failure.advice(failures, advise=advise)

    @staticmethod
    def exit_code(verdict: TallyVerdict, *, advise: bool = False) -> int:
        """Return the verdict's exit code, softening measured failures if ``advise``."""
        OutcomeLog(verdict.failures).refused()
        return Failure.exit_code(verdict.failures, advise=advise)

    def text(self, result: TallyVerdict) -> list[str]:
        """Return the report lines."""
        if result.totals is not None:
            return self._totals(result.totals, self._ledger)
        if result.record is not None:
            written = self._written(result.record, result.verdict.written[0])
            return [*self._note(result.record.note), *written]
        if result.failures:
            return [line for f in result.failures for line in self._refusal(f)]
        return self._note(result.verdict.note)

    @classmethod
    def _note(cls, note: str) -> list[str]:
        """Return the line saying why a run passed without a comparison."""
        return [cls.BOOTSTRAPS.get(note, note)] if note else []

    @classmethod
    def _refusal(cls, failure: Failure) -> list[str]:
        """Return a failure's line, after the note of an uncompared raise."""
        if failure.kind != "raise-uncompared":
            return [cls._failure(failure)]
        return [*cls._note(failure.subjects[2]), cls._failure(failure)]

    @classmethod
    def _failure(cls, failure: Failure) -> str:
        what = cls.MESSAGES.get(failure.kind, failure.kind)
        return "FAIL: " + what.format(*failure.subjects)

    @classmethod
    def _totals(cls, review: TotalReview, ledger: str) -> list[str]:
        base, raw = review.baseline_total, review.raw_total
        waived = f" ({review.waived} waived, see {ledger})" if review.waived else ""
        head = [f"\nBaseline total: {base}", f"Current total:  {raw}{waived}"]
        if review.increased:
            return head + cls._regression(review)
        drop = base - review.effective_total
        if drop > 0:
            return [*head, f"\nPASS: suppression count decreased by {drop}"]
        return [*head, "\nPASS: suppression count unchanged"]

    @staticmethod
    def _regression(review: TotalReview) -> list[str]:
        diff = review.effective_total - review.baseline_total
        return [
            f"\nFAIL: suppression count increased by {diff} (after waivers)",
            "\nFiles with new or increased, unwaived suppressions:",
            *(
                f"  {r.path}: +{r.unwaived} unwaived ({r.base} -> {r.current})"
                for r in review.rises
            ),
        ]

    @staticmethod
    def _written(record: TallyRecord, path: str) -> list[str]:
        if record.kind == "update":
            return [
                f"\nBaseline updated: {path}",
                f"  total: {record.total}",
                *(f"  {c}: {n}" for c, n in sorted(record.by_category.items())),
            ]
        if record.kind == "relaxed":
            return [
                (
                    f"\nRelaxed {record.file}: ceiling set to {record.after} "
                    f"(was {record.before}, reason: {record.reason})"
                ),
                f"  ledger: {path}",
            ]
        before = "(none)" if record.before is None else record.before
        return [
            f"\nBaseline rebaselined: {path} (reason: {record.reason})",
            f"  total: {before} -> {record.total}",
        ]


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
    _views: _TallyCli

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
        self._views = _TallyCli(files.ledger.relative)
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
        return self._report(
            TallyOperation(self._open()).check(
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

    def update(
        self,
        tally: Tally,
        *,
        base_ref: str | None,
        require_base: bool,
        allow_ci_write: bool,
    ) -> Report:
        """Record ``tally`` as the baseline if ``check`` would accept it."""
        blocked = self._blocked(allow_ci_write=allow_ci_write)
        if blocked is not None:
            return blocked
        verdict = TallyOperation(self._open()).update(
            tally, base_ref=base_ref, require_base=require_base
        )
        return self._report(verdict)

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
        reset = TallyOperation(self._open()).rebaseline(
            tally, reason=reason, source=source
        )
        return self._report(reset)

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
        verdict = TallyOperation(self._open()).relax(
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
