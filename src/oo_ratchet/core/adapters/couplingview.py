"""The coupling gate's report text: what each operation's verdict says."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Self

from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .auditview import AuditView
from .gatecli import GateCli


class CouplingView(GateCli):
    """Render a ``Verdict`` of the coupling gate as the lines it prints.

    ``baseline`` is the baseline file the write reports name.
    """

    FAILS: ClassVar[dict[str, str]] = {
        "base-unresolvable": "base ref unresolvable and --require-base is set",
        "base-ref-unresolvable": GateCli.REQUIRED_REF,
        "base-stale": (
            "cannot resolve merge-base (origin/main unfetched or stale) with an "
            "in-tree baseline present; fetch origin/main or pass --base-ref"
        ),
        "base-ref-stale": GateCli.STALE_REF,
        "base-empty": (
            "base coupling baseline is empty (truncated write or bad merge) "
            "and --require-base is set"
        ),
        "tripwire-no-baseline": (
            "--tripwire with no baseline on main; only the adoption commit "
            "that adds the baseline may bootstrap"
        ),
        "tip-unresolvable": (
            "base has no baseline and origin/main is unresolvable with an "
            "in-tree baseline present; fetch origin/main"
        ),
        "base-predates-baseline": (
            "base commit predates baseline adoption; rebase onto current main"
        ),
        "ci-write": (
            "refusing to write coupling baseline under GITHUB_ACTIONS "
            "without --allow-ci-write"
        ),
        "outside-row": (
            "baseline holds rows for files outside the repository; drop them "
            "with `coupling update --base-ref REF`"
        ),
        "blank-justification": "relax requires a non-empty --justify",
        "nested-source": (
            "this source is part of a package, and coupling scores need the "
            "whole package; run the reset on the package. Nothing written"
        ),
        "blank-reason": (
            "rebaseline needs a non-blank --reason once a baseline exists"
        ),
        "not-scored": "not a scored file: {0}",
        "not-in-base": "not in the base tree, so the target judges these",
        "row-without-base": "{0}: {1}",
        "relax-not-in-base": (
            "not in the base tree, so no waiver covers {0}: bring the file "
            "within the target"
        ),
        "no-row": (
            "{0} has no baseline entry to relax; "
            "run `coupling update` or `coupling rebaseline` to add a new file"
        ),
        "nothing-to-relax": (
            "nothing to relax for {0} (no metric is worse than its baseline)"
        ),
        "bless-bad-ref": "cannot resolve --base-ref {0}",
        "bless-no-base-baseline": (
            "no coupling baseline at the base and --require-base is set"
        ),
    }
    UPDATE_STALE: ClassVar[dict[str, str]] = {
        "base-stale": (
            "cannot resolve base (origin/main unfetched or stale) with a coupling "
            "baseline present; fetch origin/main, pass --base-ref, or run "
            "`coupling rebaseline --reason TEXT` for an intentional whole-tree reset"
        ),
        "base-ref-stale": (
            "cannot resolve --base-ref {0} with a coupling baseline present; "
            "run `coupling rebaseline --reason TEXT` for an intentional "
            "whole-tree reset"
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
            "No base baseline and no origin/main -- first-adoption bootstrap pass"
        ),
        "first-adoption: no baseline at base or tip": (
            "No baseline at base or origin/main tip -- first-adoption bootstrap pass"
        ),
        "no scored Python files touched": "No scored Python files touched",
    }
    REPORTED: ClassVar[frozenset[str]] = frozenset(
        {"regression", "not-in-base", "refused"}
    )

    _baseline: Path

    def __new__(cls, baseline: Path) -> Self:
        """Bind ``baseline``, the file the write reports name."""
        self = super().__new__(cls, "")
        self._baseline = baseline
        return self

    @classmethod
    def check(cls, verdict: Verdict) -> list[str]:
        """Return the lines of a ``check`` run."""
        review = verdict.review
        if review is None:
            return cls._plain(verdict)
        rows = list(review.rows)
        lines = [cls.HEADER, "-" * 108, *map(cls._row, rows)]
        if not rows:
            lines.append("  (all metrics unchanged)")
        if review.has_regression:
            lines.append("\nFAIL: regression detected")
            lines += [f"  {path}: {metric}" for path, metric in review.regressions]
        absent = [f for f in verdict.failures if f.kind == "not-in-base"]
        for failure in absent:
            lines += cls.refusal(failure, f"\nFAIL: {cls.FAILS[failure.kind]}")
        if not review.has_regression and not absent:
            lines.append("\nPASS: no regressions")
        return lines

    def update(self, verdict: Verdict) -> list[str]:
        """Return the lines of an ``update`` run."""
        if self._early(verdict):
            return [self._fail(f, update=True) for f in verdict.failures]
        lines = [
            f"\nBaseline updated: {self._baseline}",
            f"  files improved: {verdict.improved}",
            f"  files removed:  {len(verdict.removed)}",
        ]
        for failure in verdict.failures:
            lines += self._refusal(failure)
        if verdict.passed:
            lines += [f"  backfilled: {path}" for path in verdict.written]
        return lines

    def relax(self, verdict: Verdict, file: str, justify: str) -> list[str]:
        """Return the lines of a ``relax`` run."""
        if not verdict.passed:
            return [self._fail(f, update=False) for f in verdict.failures]
        return [
            f"\nRelaxed {file} (reason: {justify})",
            f"  baseline: {self._baseline}",
        ]

    def rebaseline(self, verdict: Verdict) -> list[str]:
        """Return the lines of a ``rebaseline`` run."""
        if not verdict.passed:
            return [
                line
                for f in verdict.failures
                for line in self.refusal(f, self._fail(f, update=False))
            ]
        return self.reset(self._baseline, verdict)

    @classmethod
    def bless(cls, verdict: Verdict, reason: str) -> list[str]:
        """Return the lines of a ``rebaseline --file`` run."""
        if cls._early(verdict):
            return [cls._fail(f, update=False) for f in verdict.failures]
        accepted = verdict.written
        lines = [f"\nBaseline blessed for {len(accepted)} file(s) (reason: {reason}):"]
        lines.append("  files:" if accepted else "  (none)")
        lines += [f"    {path}" for path in accepted]
        for failure in verdict.failures:
            lines += cls.unwritten(failure, "coupling")
        return lines

    @staticmethod
    def log(audit: Path) -> list[str]:
        """Return the lines of a ``log`` run: the audit history at ``audit``."""
        return AuditView(audit, "coupling").lines()

    @classmethod
    def _plain(cls, verdict: Verdict) -> list[str]:
        if not verdict.passed:
            return [
                line
                for f in verdict.failures
                for line in cls.refusal(f, cls._fail(f, update=False))
            ]
        return [cls.BOOTSTRAPS.get(verdict.note, verdict.note)]

    @classmethod
    def _early(cls, verdict: Verdict) -> bool:
        return any(f.kind not in cls.REPORTED for f in verdict.failures)

    @classmethod
    def _fail(cls, failure: Failure, *, update: bool) -> str:
        stale = cls.UPDATE_STALE if update else {}
        what = stale.get(failure.kind) or cls.FAILS.get(failure.kind, failure.kind)
        return "FAIL: " + what.format(*failure.subjects)

    @staticmethod
    def _refusal(failure: Failure) -> list[str]:
        subjects = failure.subjects
        files = len({s.split(": ")[0] for s in subjects})
        how = "regressed"
        if failure.kind == "not-in-base":
            how = "fails its target and is not in the base tree"
        return [
            f"  REFUSED ({files} files):",
            *(f"    {s} {how}" for s in subjects),
        ]
