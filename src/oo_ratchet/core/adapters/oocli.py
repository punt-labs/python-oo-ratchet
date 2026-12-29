"""The OO gate's command surface: each operation's verdict as report lines."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import ClassVar, Self

from oo_ratchet.core.adapters.gatecli import GateCli
from oo_ratchet.core.adapters.outcomelog import OutcomeLog
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.verdicts import Failure, Verdict

HEADER = (
    f"\n{'File':<40} {'Metric':<26} {'Baseline':>10} "
    f"{'Current':>10} {'Delta':>8} {'Status':>10}"
)
LOG_HEADER = (
    f"\n{'Timestamp':<22} {'Commit':<10} {'Scored':>7} "
    f"{'Improved':>9} {'Regressed':>10} {'Verdict':>8}"
)


class OoCli:
    """Render the ``Verdict`` of one OO operation; ``baseline`` is the file's path."""

    COMMON: ClassVar[dict[str, str]] = {
        "base-unresolvable": "base ref unresolvable and --require-base is set",
        "base-ref-unresolvable": GateCli.REQUIRED_REF,
        "ci-write": (
            "refusing to write baseline under GITHUB_ACTIONS without --allow-ci-write"
        ),
    }
    CHECK_TEXT: ClassVar[dict[str, str]] = {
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
            "base has no baseline and origin/main is unresolvable "
            "with an in-tree baseline present; fetch origin/main"
        ),
        "base-predates-baseline": (
            "base commit predates baseline adoption; rebase onto current main"
        ),
        "base-empty": (
            "base baseline is empty (truncated write or bad merge) "
            "and --require-base is set"
        ),
        "regression": "regression detected",
        "not-in-base": "not in the base tree, so the target judges these",
        "no-improvement": "no metric improved on any touched file",
        "outside-row": (
            "baseline holds rows for files outside the repository; drop them "
            "with `oo update --base-ref REF`"
        ),
    }
    UPDATE_TEXT: ClassVar[dict[str, str]] = {
        "base-stale": (
            "cannot resolve base (origin/main unfetched or stale) with "
            "an in-tree baseline present; fetch origin/main, pass --base-ref, "
            "or run `oo reconcile` for an intentional whole-tree sweep"
        ),
        "base-ref-stale": (
            f"{GateCli.STALE_REF}; run `oo reconcile` for an intentional "
            "whole-tree sweep"
        ),
        "reconcile-no-base": (
            "cannot resolve base for reconcile (origin/main unfetched or stale) "
            "with an in-tree baseline present; fetch origin/main"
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
        "no Python files touched": "No Python files touched -- trivial pass",
    }
    FIX: ClassVar[str] = "make update-oo"
    REFUSALS: ClassVar[frozenset[str]] = frozenset({"regression", "not-in-base"})

    _baseline: Path

    def __new__(cls, baseline: Path) -> Self:
        """Bind the views to ``baseline``, the path reports name as the baseline."""
        self = super().__new__(cls)
        self._baseline = baseline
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

    @classmethod
    def check(cls, verdict: Verdict) -> list[str]:
        """Return the report of a ratchet check."""
        lines: list[str] = []
        review = verdict.review
        if review is not None:
            rows = [r.render() for r in review.rows]
            lines += [HEADER, "-" * 108, *rows]
            if not rows:
                lines.append("  (all metrics unchanged)")
        for failure in verdict.failures:
            lines += cls._check_failure(failure)
        if verdict.passed:
            lines.append(cls._pass(verdict, shown=review is not None))
        return lines

    def update(self, verdict: Verdict) -> list[str]:
        """Return the report of an update or a reconcile."""
        plain = [f for f in verdict.failures if f.kind not in self.REFUSALS]
        if plain:
            return self._refused(plain, self.UPDATE_TEXT)
        lines = [
            f"\nBaseline updated: {self._baseline}",
            f"  files improved: {verdict.improved}",
            f"  files removed:  {len(verdict.removed)}",
        ]
        for failure in verdict.failures:
            lines += self._refusal(failure)
        lines += [f"  backfilled: {path}" for path in verdict.written]
        return lines + GateCli.kept(verdict)

    def relax(self, verdict: Verdict, file: str, justify: str) -> list[str]:
        """Return the report of a relax."""
        if verdict.passed:
            return [
                f"\nRelaxed {file} (reason: {justify})",
                f"  baseline: {self._baseline}",
            ]
        messages = {
            "blank-justification": "relax requires a non-empty --justify",
            "not-scored": f"not a scored file: {file}",
            "no-row": (
                f"{file} has no baseline entry to relax; "
                "run `oo update` or `oo reconcile` to add a new file"
            ),
            "row-without-base": "{0}: {1}",
            "relax-not-in-base": (
                "not in the base tree, so no waiver covers {0}: bring the file "
                "within the target"
            ),
            "nothing-to-relax": (
                f"nothing to relax for {file} (no metric is worse than its baseline)"
            ),
        }
        return [self._failure(f, messages) for f in verdict.failures]

    @classmethod
    def bless(cls, verdict: Verdict, reason: str) -> list[str]:
        """Return the report of a scoped bless."""
        kinds = {f.kind for f in verdict.failures}
        if kinds - {"refused"}:
            messages = {
                "blank-reason": "rebaseline --file requires a non-blank --reason"
            }
            return [cls._failure(f, messages) for f in verdict.failures]
        accepted = verdict.written
        lines = [f"\nBaseline blessed for {len(accepted)} file(s) (reason: {reason}):"]
        lines.append("  files:" if accepted else "  (none)")
        lines += [f"    {path}" for path in accepted]
        for failure in verdict.failures:
            lines += GateCli.unwritten(failure, "oo")
        return lines

    def rebaseline(self, verdict: Verdict) -> list[str]:
        """Return the report of a rebaseline."""
        if not verdict.passed:
            messages = {
                "blank-reason": (
                    "rebaseline needs a non-blank --reason once a baseline exists"
                ),
            }
            return self._refused(verdict.failures, messages)
        return GateCli.reset(self._baseline, verdict)

    @staticmethod
    def log(records: tuple[AuditRecord, ...]) -> list[str]:
        """Return the audit history as report lines, oldest first."""
        lines = [LOG_HEADER, "-" * 70]
        lines.extend(
            f"{r.ts or '?':<22} {r.commit or '?':<10} {r.files_scored:>7} "
            f"{r.files_improved:>9} {r.files_regressed:>10} {r.verdict or '?':>8}"
            for r in sorted(records, key=lambda record: record.ts or "")
        )
        return lines

    @classmethod
    def _check_failure(cls, failure: Failure) -> list[str]:
        subjects = failure.subjects
        if failure.kind == "missing-row":
            return [cls._fix("touched file(s) not in baseline", subjects)]
        if failure.kind == "stale-row":
            return [cls._fix("baseline out of date", subjects)]
        return GateCli.refusal(failure, cls._failure(failure, cls.CHECK_TEXT))

    @classmethod
    def _fix(cls, what: str, subjects: tuple[str, ...]) -> str:
        return f"FAIL: {what} -- run {cls.FIX}: " + ", ".join(subjects)

    @classmethod
    def _pass(cls, verdict: Verdict, *, shown: bool) -> str:
        if shown:
            return f"PASS: {verdict.note}"
        return cls.BOOTSTRAPS.get(verdict.note, verdict.note)

    @classmethod
    def _refused(
        cls, failures: Iterable[Failure], messages: dict[str, str]
    ) -> list[str]:
        """Return the report of a write that ``failures`` stopped entirely."""
        return [
            line
            for f in failures
            for line in GateCli.refusal(f, cls._failure(f, messages))
        ]

    @staticmethod
    def _refusal(failure: Failure) -> list[str]:
        subjects = failure.subjects
        files = {s.split(": ")[0] for s in subjects}
        how = "regressed"
        if failure.kind == "not-in-base":
            how = "fails its target and is not in the base tree"
        return [
            f"  REFUSED ({len(files)} files):",
            *(f"    {s} {how}" for s in subjects),
        ]

    @classmethod
    def _failure(cls, failure: Failure, messages: dict[str, str]) -> str:
        what = messages.get(failure.kind) or cls.COMMON.get(failure.kind)
        return f"FAIL: {GateCli.phrase(what or failure.kind, failure)}"
