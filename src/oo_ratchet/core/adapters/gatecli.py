"""The shared gate command surface: verdict reports, text and ``--json``."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from dataclasses import asdict
from typing import ClassVar, Self

from oo_ratchet.core.adapters.outcomelog import OutcomeLog
from oo_ratchet.core.domain.verdicts import Failure, MetricRow, Verdict


class GateCli:
    """Render a ``Verdict`` for a gate and guard its writes.

    ``fix`` is the command a person runs to refresh the baseline.
    """

    STALE_REF: ClassVar[str] = (
        "cannot resolve --base-ref {0} with an in-tree baseline present"
    )
    REQUIRED_REF: ClassVar[str] = (
        "cannot resolve --base-ref {0} and --require-base is set"
    )
    MESSAGES: ClassVar[dict[str, str]] = {
        "base-unresolvable": "base ref unresolvable and --require-base is set",
        "base-ref-unresolvable": REQUIRED_REF,
        "base-stale": (
            "cannot resolve merge-base (origin/main unfetched or stale) with an "
            "in-tree baseline present; fetch origin/main or pass --base-ref"
        ),
        "base-ref-stale": STALE_REF,
        "base-empty": "base baseline is empty (truncated write or bad merge)",
        "tripwire-no-baseline": "--tripwire with no baseline on main",
        "tip-unresolvable": "base has no baseline and origin/main is unresolvable",
        "base-predates-baseline": "base commit predates baseline adoption; rebase",
        "missing-row": "touched file(s) not in baseline",
        "stale-row": "baseline out of date",
        "regression": "regression detected",
        "ci-write": (
            "refusing to write baseline under GITHUB_ACTIONS without --allow-ci-write"
        ),
        "no-improvement": "no metric improved on any touched file",
        "refused": "REFUSED, nothing written for these",
        "blank-justification": "relax requires a non-empty --justify",
        "blank-reason": "a non-blank --reason is required",
        "not-scored": "not a scored file",
        "no-row": "no baseline entry to relax",
        "nothing-to-relax": "nothing to relax: no metric is worse than its baseline",
    }
    INLINE: ClassVar[frozenset[str]] = frozenset(
        {
            "base-ref-stale",
            "base-ref-unresolvable",
            "bless-bad-ref",
            "row-without-base",
            "relax-not-in-base",
        }
    )
    """The kinds whose message names its subjects itself, so none follow it."""
    HEADER: ClassVar[str] = (
        f"\n{'File':<40} {'Metric':<26} {'Baseline':>10} "
        f"{'Current':>10} {'Delta':>8} {'Status':>10}"
    )

    _fix: str

    def __new__(cls, fix: str) -> Self:
        """Bind ``fix``, the command that refreshes the baseline."""
        self = super().__new__(cls)
        self._fix = fix
        return self

    @staticmethod
    def advice(failures: Iterable[Failure], *, advise: bool) -> list[str]:
        """Return the line marking a failure that advise mode softened."""
        return Failure.advice(failures, advise=advise)

    @staticmethod
    def exit_code(verdict: Verdict, *, advise: bool = False) -> int:
        """Return the verdict's exit code, softening measured failures if ``advise``."""
        OutcomeLog(verdict.failures).refused()
        return Failure.exit_code(verdict.failures, advise=advise)

    def text(self, verdict: Verdict) -> list[str]:
        """Return the report lines."""
        lines: list[str] = []
        if verdict.review is not None:
            rows = [r for f in verdict.review.files for r in f.rows]
            lines += [self.HEADER, "-" * 108, *map(self._row, rows)]
            if not rows:
                lines.append("  (all metrics unchanged)")
        lines += [self._fail_line(f, self._fix) for f in verdict.failures]
        lines += [f"  written: {path}" for path in verdict.written]
        if verdict.passed:
            lines.append(f"PASS: {verdict.note}" if verdict.note else "PASS")
        return lines

    @classmethod
    def refusal(cls, failure: Failure, head: str) -> list[str]:
        """Return the lines of a write refused before it wrote anything.

        ``head`` is the gate's own ``FAIL:`` line; the files it concerns follow.
        """
        if failure.kind in cls.INLINE:
            return [head]
        return [head, *(f"  {path}" for path in failure.subjects)]

    @staticmethod
    def unwritten(failure: Failure, gate: str) -> list[str]:
        """Return the files a ``rebaseline --file`` of ``gate`` refused to write.

        A file refused for a score over its target is followed by the two
        verbs that do record such a score.
        """
        subjects = failure.subjects
        lines = [
            f"  REFUSED ({len(subjects)} file(s), nothing written):",
            *(f"    {s}" for s in subjects),
        ]
        if any("over cap and regressed" in s for s in subjects):
            lines += [
                (
                    "  a score worse than the recorded one: waive it with "
                    f"`{gate} relax --file PATH --justify TEXT`"
                ),
                (
                    "  a score the recorded row lacks (an upgrade added the "
                    f"metric): record every row with `{gate} rebaseline "
                    "--reason TEXT`, without --file"
                ),
            ]
        return lines

    @staticmethod
    def reset(baseline: object, verdict: Verdict) -> list[str]:
        """Return the report of a reset that wrote ``baseline``.

        A reset writes the rows of its source. The recorded rows of files
        outside it stay as they were, and the report counts them, as it
        counts the rows of deleted files that it removed. A source in which no
        file was scored and no row removed reset nothing, and the report says
        so.
        """
        lines = [
            f"\nBaseline reset: {baseline}",
            f"  files scored: {len(verdict.written)}",
        ]
        if verdict.removed:
            lines.append(f"  rows removed: {len(verdict.removed)}")
        elif not verdict.written:
            lines.append("  no file was scored in this source; no row was reset")
        return lines + GateCli.kept(verdict)

    @staticmethod
    def kept(verdict: Verdict) -> list[str]:
        """Return the line counting the rows outside the source, if any."""
        if not verdict.kept:
            return []
        return [f"  {len(verdict.kept)} row(s) outside this source kept"]

    @staticmethod
    def json(verdict: Verdict) -> str:
        """Return the verdict as one JSON object."""
        return json.dumps(asdict(verdict), sort_keys=True)

    @staticmethod
    def write_blocked(*, allow_ci_write: bool) -> Verdict | None:
        """Refuse a baseline write under GitHub Actions without an opt-in."""
        if os.environ.get("GITHUB_ACTIONS") == "true" and not allow_ci_write:
            return Verdict.refused(Failure("ci-write"))
        return None

    @classmethod
    def phrase(cls, what: str, failure: Failure) -> str:
        """Return ``what`` with the subjects of an ``INLINE`` failure put in."""
        if failure.kind in cls.INLINE:
            return what.format(*failure.subjects)
        return what

    @classmethod
    def _fail_line(cls, failure: Failure, fix: str) -> str:
        what = cls.MESSAGES.get(failure.kind, failure.kind)
        if failure.kind in cls.INLINE:
            return f"FAIL: {cls.phrase(what, failure)}"
        text = f"FAIL: {what}"
        if failure.kind in ("missing-row", "stale-row"):
            text += f" -- run {fix}"
        if failure.subjects:
            text += ": " + ", ".join(failure.subjects)
        return text

    @staticmethod
    def _row(row: MetricRow) -> str:
        return (
            f"{row.path:<40} {row.metric:<26} {row.baseline:>10} "
            f"{row.current:>10} {row.delta:>8} {row.status:>10}"
        )
