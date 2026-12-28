"""``oo-ratchet coupling <verb>``: module coupling and cohesion, regression-only."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.cli_verbs import GateVerbs, Noun, Opt
from oo_ratchet.core.adapters.metricgate import MetricGate
from oo_ratchet.core.adapters.outcomelog import OutcomeLog
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.gate_command import NoVerdictError, Report

from .config import CouplingConfig, CouplingConfigError
from .gateinput import GateInput
from .report import CouplingReport
from .trees import score_path

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.core.domain.scores import Measurement
    from oo_ratchet.gate_options import GateOptions
    from oo_ratchet.source_set import Source

    from .scorer import CouplingScorer


class CouplingRun:
    """Score the target and route the request to the gate or a view."""

    _opts: GateOptions
    _gate: MetricGate

    def __new__(cls, options: GateOptions, _sink: ProposalSink | None = None) -> Self:
        """Hold the gate options and the coupling gate to run."""
        self = super().__new__(cls)
        self._opts = options
        self._gate = MetricGate.coupling()
        return self

    def run(self) -> Report:
        """Execute the requested operation and return its report.

        Raises:
            NoVerdictError: the configuration, the baseline or a source file is
                unreadable.
        """
        try:
            # Score inside the try: a read/decode failure (OSError,
            # UnicodeDecodeError) or a corrupt in-tree baseline must surface as a
            # clean non-zero, not a traceback.
            config = CouplingConfig.load(self._gate.root)
            scorer = score_path(self._opts.src, self._gate.root, config)
            committed = CouplingConfig.at_base(self._gate.root, self._opts.base_ref)
            gate_input = GateInput(config, scorer, committed)
            measured = gate_input.measurement

            def rescore(source: Source, root: Path) -> Measurement:
                return GateInput(config, score_path(source, root, config)).measurement

            self._gate.prepare(gate_input.policy, measured, self._opts.src, rescore)
            return self._dispatch(scorer)
        except (StateError, CouplingConfigError, OSError, UnicodeDecodeError) as exc:
            OutcomeLog.unreadable(exc)
            raise NoVerdictError(f"FAIL: {exc}") from exc

    def _dispatch(self, scorer: CouplingScorer) -> Report:
        opts = self._opts
        if opts.check:
            return self._gate.check(
                base_ref=opts.base_ref,
                require_base=opts.require_base,
                tripwire=opts.tripwire,
                advise=opts.advise,
            )
        if opts.log:
            return self._gate.log()
        return self._write() if self._writes else self._view(scorer)

    @property
    def _writes(self) -> bool:
        """Return whether the request writes the baseline or the ledger."""
        opts = self._opts
        return (
            opts.update
            or opts.rebaseline
            or opts.relax is not None
            or opts.rebaseline_files is not None
        )

    def _write(self) -> Report:
        opts = self._opts
        gate = self._gate
        if opts.rebaseline:
            return gate.rebaseline(
                MetricGate.ResetRequest(
                    opts.reason,
                    opts.allow_ci_write,
                    opts.source,
                    opts.base_ref,
                    require_base=opts.require_base,
                )
            )
        if opts.relax is not None:
            return gate.relax(
                opts.relax,
                justify=opts.justify,
                request=MetricGate.ResetRequest(
                    opts.justify, opts.allow_ci_write, opts.source, opts.base_ref
                ),
            )
        if opts.rebaseline_files is not None:
            return gate.bless(
                MetricGate.BlessRequest(
                    list(opts.rebaseline_files),
                    opts.reason,
                    opts.allow_ci_write,
                    opts.source,
                    opts.base_ref,
                    opts.require_base,
                )
            )
        return gate.update(
            base_ref=opts.base_ref,
            require_base=opts.require_base,
            allow_ci_write=opts.allow_ci_write,
            source=opts.source,
        )

    def _view(self, scorer: CouplingScorer) -> Report:
        report = CouplingReport(scorer)
        # A module that did not parse leaves the scan incomplete: exit 2, never
        # a PASS over the modules that happened to parse.
        code = 2 if scorer.parse_errors else int(scorer.fail_count > 0)
        if self._opts.json:
            return [report.to_json()], code
        lines = [*report.render_table(), *report.render_packages()]
        if self._opts.threshold:
            lines.extend(report.render_per_file())
        return [*lines, *report.render_errors()], code


_VERBS = GateVerbs("coupling", CouplingRun)


NOUN = Noun(
    "coupling",
    "Module coupling and cohesion scores and their regression-only ratchet.",
    (
        _VERBS.verb(
            "show",
            "Print the coupling scores against the targets; writes nothing. "
            "Exit 1 if a file misses a target.",
            (Opt.PER_FILE,),
        ),
        _VERBS.verb(
            "check",
            "Compare touched files with the base: exit 1 if a metric regressed.",
            (Opt.BASE_REF, Opt.REQUIRE_BASE, Opt.TRIPWIRE),
        ),
        _VERBS.verb(
            "update",
            "Record the touched files' scores in the baseline after a passing check.",
            (Opt.BASE_REF, Opt.REQUIRE_BASE, Opt.ALLOW_CI_WRITE, Opt.SOURCE),
        ),
        _VERBS.verb(
            "rebaseline",
            "Reset the baseline, audited: the source's rows, or only each --file; "
            "--base-ref names the commit whose caps it reads.",
            (
                Opt.REASON,
                Opt.FILES,
                Opt.BASE_REF,
                Opt.REQUIRE_BASE,
                Opt.ALLOW_CI_WRITE,
                Opt.SOURCE,
            ),
        ),
        _VERBS.verb(
            "relax",
            "Record a justified waiver for one file's scores, audited; "
            "--base-ref names the commit whose caps it compares with.",
            (Opt.FILE, Opt.JUSTIFY, Opt.BASE_REF, Opt.ALLOW_CI_WRITE, Opt.SOURCE),
        ),
        _VERBS.verb("log", "Print the audit history.", ()),
    ),
)

app = NOUN.app()
