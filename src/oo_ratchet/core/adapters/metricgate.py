"""A per-file metric gate wired to a repository: its operations, rendered."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.application.blessbase import BlessBase
from oo_ratchet.core.application.check import Check
from oo_ratchet.core.application.operation import Ports
from oo_ratchet.core.application.update import Update
from oo_ratchet.core.application.waive import RebaselineFiles, Waive
from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .couplingview import CouplingView
from .gatecli import GateCli
from .metricstate import MetricFiles, MetricState
from .scoredtree import ScoredTree

if TYPE_CHECKING:
    from oo_ratchet.core.application.policy import GatePolicy
    from oo_ratchet.core.domain.scores import Measurement
    from oo_ratchet.source_set import Source

    from .basescores import TreeScorer
    from .gitrepo import GitRepo


Report = tuple[list[str], int]


class MetricGate:
    """Run the per-file operations of the coupling gate in a repository.

    Each operation returns the report lines and the exit code. ``prepare``
    binds the tree the CLI scored; no operation runs before it.
    """

    @dataclass(frozen=True, slots=True)
    class BlessRequest:
        """One scoped bless: the files, why, and the base they are judged on."""

        paths: list[str]
        reason: str
        allow_ci_write: bool
        source: str | None
        base_ref: str | None
        require_base: bool

    @dataclass(frozen=True, slots=True)
    class ResetRequest:
        """One whole-tree reset: why, and the base whose caps it reads."""

        reason: str
        allow_ci_write: bool
        source: str | None
        base_ref: str | None
        require_base: bool = False

    _git: GitRepo
    _state: MetricState
    _run: tuple[GatePolicy, Ports] | None
    _tree: ScoredTree | None
    _view: CouplingView

    def __new__(cls, files: MetricFiles) -> Self:
        """Wire the gate to the state files ``files`` of the current repository.

        Raises:
            StateError: a state directory is a link, a state file exists in both
                places, or a legacy file cannot be moved.
            IncompleteScanError: git refuses the repository at the working
                directory.
        """
        self = super().__new__(cls)
        self._git = MetricState.history(Path.cwd())
        self._state = MetricState(self._git.root or Path.cwd(), files)
        self._run = None
        self._tree = None
        self._view = CouplingView(self._state.baseline_path)
        return self

    @classmethod
    def coupling(cls) -> Self:
        """Return the coupling gate, wired to its state files."""
        return cls(MetricFiles.COUPLING)

    @property
    def root(self) -> Path:
        """Return the repository root, the working directory outside a repo."""
        return self._state.root

    def prepare(
        self,
        policy: GatePolicy,
        measurement: Measurement,
        source: Source,
        score: TreeScorer,
    ) -> None:
        """Bind the policy and the scored tree, and read the recorded rows.

        ``source`` is what was scanned, ``score`` scores it as it stood at a
        commit. A corrupt in-tree baseline fails here, whichever operation
        follows.
        """
        store = self._state.baseline()
        store.rows()
        audit = self._state.audit()
        self._tree = ScoredTree(self._state.root, measurement, source, score)
        self._run = (
            policy,
            Ports(
                self._git, self._state.committed(self._git), store, audit, self._tree
            ),
        )

    def check(
        self,
        *,
        base_ref: str | None,
        require_base: bool,
        tripwire: bool,
        advise: bool = False,
    ) -> Report:
        """Compare the touched files with the baseline at the base."""
        verdict = Check(*self._bound()).run(
            base_ref=base_ref, require_base=require_base, tripwire=tripwire
        )
        lines = [
            *self._view.check(verdict),
            *GateCli.advice(verdict.failures, advise=advise),
        ]
        return lines, GateCli.exit_code(verdict, advise=advise)

    def update(
        self,
        *,
        base_ref: str | None,
        require_base: bool,
        allow_ci_write: bool,
        source: str | None,
    ) -> Report:
        """Record the touched files' scores, never loosening a row."""
        verdict = GateCli.write_blocked(allow_ci_write=allow_ci_write)
        if verdict is None:
            verdict = Update(*self._bound()).run(
                base_ref=base_ref, require_base=require_base, source=source
            )
        return self._view.update(verdict), self._code(verdict)

    def relax(
        self, file: str, *, justify: str, request: MetricGate.ResetRequest
    ) -> Report:
        """Record ``file``'s scores even where looser, with a justification.

        ``request`` carries the write guard, the source and the base whose
        caps the waiver is judged on; a ``base_ref`` that does not resolve
        writes nothing.
        """
        verdict = GateCli.write_blocked(allow_ci_write=request.allow_ci_write)
        if verdict is None:
            policy, ports = self._bound()
            verdict = BlessBase.refusal(
                ports.history, request.base_ref, require_base=False
            )
            if verdict is None:
                waiver = Waive(policy, ports)
                verdict = waiver.relax(
                    file,
                    justify=justify,
                    source=request.source,
                    base_ref=request.base_ref,
                )
        return self._view.relax(verdict, file, justify), self._code(verdict)

    def rebaseline(self, request: MetricGate.ResetRequest) -> Report:
        """Reset the rows of the scanned source to the current scores.

        A ``base_ref`` that does not resolve writes nothing, and nor does
        ``require_base`` with no base at all. A baseline at the base is not
        needed: the reset replaces every row of the source. A source inside a
        package writes nothing either: an import count and an import circle
        are scores of a module in its whole package, and a scan of part of it
        reads the imports that leave that part as foreign.
        """
        verdict = GateCli.write_blocked(allow_ci_write=request.allow_ci_write)
        verdict = verdict or self._nested()
        if verdict is None:
            policy, ports = self._bound()
            verdict = BlessBase.refusal(
                ports.history, request.base_ref, require_base=request.require_base
            )
            if verdict is None:
                reset = Waive(policy, ports)
                verdict = reset.rebaseline(reason=request.reason, source=request.source)
        return self._view.rebaseline(verdict), self._code(verdict)

    def _nested(self) -> Verdict | None:
        """Return the refusal of a source that is part of a package, if it is one.

        The package is one of this repository: a repository checked out inside
        another's package is whole.
        """
        inside = self._tree.nested() if self._tree is not None else ()
        return Verdict.refused(Failure("nested-source", inside)) if inside else None

    def bless(self, request: MetricGate.BlessRequest) -> Report:
        """Record the named files' scores where they clear their caps."""
        verdict = self._blessed(request)
        return self._view.bless(verdict, request.reason), self._code(verdict)

    def log(self) -> Report:
        """Return the audit history."""
        return self._view.log(self._state.audit_path), 0

    def _blessed(self, request: MetricGate.BlessRequest) -> Verdict:
        blocked = GateCli.write_blocked(allow_ci_write=request.allow_ci_write)
        if blocked is not None:
            return blocked
        if not request.reason.strip():
            return Verdict.refused(Failure("blank-reason"))
        policy, ports = self._bound()
        loaded = BlessBase.load(
            ports.history,
            ports.committed,
            request.base_ref,
            require_base=request.require_base,
        )
        if isinstance(loaded, Verdict):
            return loaded
        bless = RebaselineFiles(policy, ports)
        return bless.run(
            request.paths, reason=request.reason, source=request.source, base=loaded
        )

    def _bound(self) -> tuple[GatePolicy, Ports]:
        if self._run is None:
            msg = "prepare() must bind the scored tree first"
            raise RuntimeError(msg)
        return self._run

    @staticmethod
    def _code(verdict: Verdict) -> int:
        return GateCli.exit_code(verdict)
