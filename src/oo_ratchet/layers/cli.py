"""``oo-ratchet layers <verb>``: imports point only down the rings."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.cli_verbs import GateVerb, Noun, Opt, Verb
from oo_ratchet.core.adapters.edgegate import EdgeGate
from oo_ratchet.core.adapters.outcomelog import OutcomeLog
from oo_ratchet.core.domain.exits import Outcome
from oo_ratchet.gate_command import NoVerdictError, Report
from oo_ratchet.source_set import SourceSelection

from .failures import FAILURES
from .report import LayersReport
from .scan import LayerScan
from .suggest import suggest_rings

if TYPE_CHECKING:
    from oo_ratchet.core.adapters.committedstate import GateRepo
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.gate_options import GateOptions


class LayersRun:
    """Scan the package and route the request to the gate or a report."""

    _opts: GateOptions

    def __new__(cls, options: GateOptions, _sink: ProposalSink | None = None) -> Self:
        """Bind the options of one ``layers`` run."""
        self = super().__new__(cls)
        self._opts = options
        return self

    def run(self) -> Report:
        """Execute the requested operation and return its report.

        Raises:
            NoVerdictError: the source is outside a git repository, or
                the layer table or a module is unreadable.
        """
        outcome = self._suggest() if self._opts.suggest else self._checked()
        return list(outcome.lines), outcome.exit_code

    def _checked(self) -> Outcome:
        git = EdgeGate.repo(self._opts.src)
        if not self._inside(git):
            msg = f"FAIL: {self._opts.src} is not inside a git repository"
            raise NoVerdictError(msg)
        try:
            return self._dispatch(LayerScan(SourceSelection(self._opts.src)), git)
        except FAILURES as exc:
            OutcomeLog.unreadable(exc)
            raise NoVerdictError(f"FAIL: {exc}") from exc

    def _inside(self, git: GateRepo) -> bool:
        root = git.root
        return root is not None and SourceSelection(self._opts.src).inside(root)

    def _suggest(self) -> Outcome:
        """Print the suggestion; it reads no git state, so no repository is needed."""
        try:
            return suggest_rings(self._opts.src)
        except FAILURES as exc:
            OutcomeLog.unreadable(exc)
            raise NoVerdictError(f"FAIL: {exc}") from exc

    def _dispatch(self, scan: LayerScan, git: GateRepo) -> Outcome:
        opts = self._opts
        if opts.check or opts.update:
            lines, code = self._gate(EdgeGate(opts.src, scan, git))
            return Outcome(code, tuple(lines))
        report = LayersReport(scan)
        if opts.json:
            return Outcome.passed(report.to_json())
        return Outcome.passed(*report.render())

    def _gate(self, gate: EdgeGate) -> tuple[list[str], int]:
        opts = self._opts
        if opts.check:
            return gate.check(
                base_ref=opts.base_ref,
                require_base=opts.require_base,
                tripwire=opts.tripwire,
                allow_config_change=opts.allow_config_change,
                advise=opts.advise,
            )
        return gate.update(
            allow_ci_write=opts.allow_ci_write,
            source=opts.source,
            config_change=opts.allow_config_change,
        )


NOUN = Noun(
    "layers",
    "The four-ring layer contract and its baseline of forbidden imports, "
    "which may only shrink.",
    (
        Verb(
            "show",
            "Print every forbidden import and each module's ring; writes nothing.",
            (),
            GateVerb("layers", "", LayersRun, native=True),
        ),
        Verb(
            "check",
            "Exit 1 on a forbidden import that is not in the baseline.",
            (Opt.BASE_REF, Opt.REQUIRE_BASE, Opt.TRIPWIRE, Opt.ALLOW_CONFIG_CHANGE),
            GateVerb("layers", "check", LayersRun),
        ),
        Verb(
            "update",
            "Adopt the first baseline, then shrink it; never adds a forbidden import.",
            (Opt.ALLOW_CI_WRITE, Opt.SOURCE, Opt.ALLOW_CONFIG_CHANGE),
            GateVerb("layers", "update", LayersRun),
        ),
        Verb(
            "suggest",
            "Print a starter ring table and the reason for each module; "
            "writes nothing and is never applied.",
            (),
            GateVerb("layers", "suggest", LayersRun),
        ),
    ),
)

app = NOUN.app()
