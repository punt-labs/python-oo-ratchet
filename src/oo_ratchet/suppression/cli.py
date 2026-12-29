"""``oo-ratchet suppressions <verb>``: the lint and type suppression count ratchet."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.cli_verbs import GateVerbs, Noun, Opt
from oo_ratchet.core.adapters.outcomelog import OutcomeLog
from oo_ratchet.core.adapters.tallygate import TallyGate
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.gate_command import NoVerdictError, Report

from .gateinput import suppression_report
from .pyproject import PyprojectError

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.core.domain.tallies import Tally
    from oo_ratchet.gate_options import GateOptions

    from .report import SuppressionReport

__all__ = ["SuppressionLog", "SuppressionRun", "app"]


def _tally_gate(options: GateOptions) -> TallyGate:
    """Return the suppression ratchet over the selected source."""
    return TallyGate.suppressions(
        options.src,
        lambda target, root, configs: suppression_report(target, root, configs).tally,
    )


class SuppressionLog:
    """Print the suppression ratchet's audit history; scans nothing."""

    _gate: TallyGate

    def __new__(cls, options: GateOptions, _sink: ProposalSink | None = None) -> Self:
        """Read the audit history of the ratchet over the selected source."""
        self = super().__new__(cls)
        self._gate = _tally_gate(options)
        return self

    def run(self) -> Report:
        """Return the audit history as a table."""
        return self._gate.log()


class SuppressionRun:
    """Scan the target and route the request to the ratchet or a view."""

    _opts: GateOptions
    _gate: TallyGate

    def __new__(cls, options: GateOptions, _sink: ProposalSink | None = None) -> Self:
        """Hold the gate options and the suppression gate to run."""
        self = super().__new__(cls)
        self._opts = options
        self._gate = _tally_gate(options)
        return self

    @property
    def _writes(self) -> bool:
        """Return whether the request writes the baseline or the ledger."""
        opts = self._opts
        return any((opts.update, opts.rebaseline, opts.relax is not None))

    def run(self) -> Report:
        """Execute the requested operation and return its report.

        Raises:
            NoVerdictError: the baseline, the ledger or ``pyproject.toml`` is
                unreadable.
        """
        try:
            # Anchor the scan's project root and the state files to the repo
            # root, not cwd, so running from a subdirectory still reads the
            # right pyproject.toml and baseline. A corrupt baseline or ledger
            # is a clean FAIL; an unreadable .py file raises
            # IncompleteScanError, which the entry point turns into exit 2.
            report = suppression_report(self._opts.src, self._gate.root)
            self._gate.prepare()
            return self._dispatch(report)
        except (StateError, PyprojectError) as exc:
            OutcomeLog.unreadable(exc)
            raise NoVerdictError(f"FAIL: {exc}") from exc

    def _dispatch(self, report: SuppressionReport) -> Report:
        opts = self._opts
        tally = report.tally
        if opts.check:
            return self._gate.check(
                tally,
                base_ref=opts.base_ref,
                require_base=opts.require_base,
                tripwire=opts.tripwire,
                advise=opts.advise,
            )
        return self._write(tally) if self._writes else self._view(report)

    def _view(self, report: SuppressionReport) -> Report:
        if self._opts.json:
            return [report.to_json()], 0
        lines = list(report.render())
        if self._opts.threshold:
            lines.extend(report.render_threshold())
        return lines, 0

    def _write(self, tally: Tally) -> Report:
        opts = self._opts
        if opts.update:
            return self._gate.update(
                tally,
                base_ref=opts.base_ref,
                require_base=opts.require_base,
                allow_ci_write=opts.allow_ci_write,
            )
        if opts.rebaseline:
            return self._gate.rebaseline(
                tally,
                reason=opts.reason,
                source=opts.source,
                allow_ci_write=opts.allow_ci_write,
            )
        return self._relax(tally)

    def _relax(self, tally: Tally) -> Report:
        opts = self._opts
        return self._gate.relax(
            tally,
            base_ref=opts.base_ref,
            file=opts.relax or "",
            justify=opts.justify,
            allow_ci_write=opts.allow_ci_write,
        )


def _build(
    options: GateOptions, _sink: ProposalSink
) -> SuppressionLog | SuppressionRun:
    """Return the audit-history view for ``log``, else the gate run."""
    return SuppressionLog(options) if options.log else SuppressionRun(options)


_VERBS = GateVerbs("suppressions", _build)


NOUN = Noun(
    "suppressions",
    "The count of lint and type suppressions and its regression-only ratchet.",
    (
        _VERBS.verb(
            "show", "Print the suppression counts; writes nothing.", (Opt.PER_FILE,)
        ),
        _VERBS.verb(
            "check",
            "Compare the total with a scan of the base: exit 1 if it rose.",
            (Opt.BASE_REF, Opt.REQUIRE_BASE, Opt.TRIPWIRE),
        ),
        _VERBS.verb(
            "update",
            "Record the counts in the baseline, if check would accept them.",
            (Opt.BASE_REF, Opt.REQUIRE_BASE, Opt.ALLOW_CI_WRITE),
        ),
        _VERBS.verb(
            "rebaseline",
            "Reset the baseline to the current counts, audited; it may rise.",
            (Opt.REASON, Opt.ALLOW_CI_WRITE, Opt.SOURCE),
        ),
        _VERBS.verb(
            "relax",
            "Waive one file's rise for this change, justified and audited.",
            (Opt.FILE, Opt.JUSTIFY, Opt.BASE_REF, Opt.ALLOW_CI_WRITE),
        ),
        _VERBS.verb("log", "Print the audit history.", ()),
    ),
)

app = NOUN.app()
