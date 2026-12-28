"""Reviews, verdicts and waivers: the outcome of judging a change."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import ClassVar, NamedTuple, Self


class Waiver(NamedTuple):
    """An audited permission for one file's metric to be worse than its base."""

    path: str
    metric: str


@dataclass(frozen=True, slots=True)
class MetricRow:
    """One metric comparison line of a check report."""

    path: str
    metric: str
    baseline: str
    current: str
    delta: str
    status: str

    def render(self) -> str:
        """Return the row formatted for the comparison table."""
        return (
            f"{self.path:<40} {self.metric:<26} {self.baseline:>10} "
            f"{self.current:>10} {self.delta:>8} {self.status:>10}"
        )

    def as_delta(self) -> dict[str, str]:
        """Return the row as the mapping a JSON delta list holds."""
        return {
            "file": self.path,
            "metric": self.metric,
            "baseline": self.baseline,
            "current": self.current,
            "delta": self.delta,
            "status": self.status,
        }


@dataclass(frozen=True, slots=True)
class FileReview:
    """One touched file judged against its base row."""

    path: str
    rows: tuple[MetricRow, ...] = ()
    regressed: tuple[str, ...] = ()
    waived: tuple[str, ...] = ()
    improved: bool = False
    base_present: bool = False
    new_passes: bool = False
    at_target: bool = False
    unplaced: tuple[str, ...] = ()
    """The metrics that miss their target in a file the base tree does not have."""

    @property
    def tracked(self) -> bool:
        """Return whether the file has a base row."""
        return self.base_present

    @property
    def has_waiver(self) -> bool:
        """Return whether a regression on this file was waived."""
        return bool(self.waived)

    def regressions(self) -> tuple[tuple[str, str], ...]:
        """Return this file's unwaived ``(path, metric)`` regressions."""
        return tuple((self.path, m) for m in self.regressed)

    def credits(self, *, tracked_present: bool) -> bool:
        """Return whether this file earns the must-improve credit.

        When any touched file is tracked, only an improvement on a tracked file
        counts; otherwise a new file that clears every target does.
        """
        return self.improved if tracked_present else self.new_passes


@dataclass(frozen=True, slots=True)
class Review:
    """The per-file reviews of one change and the whole-change gates on them."""

    files: tuple[FileReview, ...]

    @property
    def rows(self) -> tuple[MetricRow, ...]:
        """Return every reportable row across all reviewed files."""
        return tuple(row for review in self.files for row in review.rows)

    @property
    def regressions(self) -> tuple[tuple[str, str], ...]:
        """Return the unwaived (path, metric) regressions."""
        return tuple(pair for r in self.files for pair in r.regressions())

    @property
    def has_regression(self) -> bool:
        """Return whether any unwaived regression exists."""
        return bool(self.regressions)

    @property
    def has_waiver(self) -> bool:
        """Return whether any regression was waived."""
        return any(r.has_waiver for r in self.files)

    @property
    def has_tracked(self) -> bool:
        """Return whether any touched file is in the base."""
        return any(r.tracked for r in self.files)

    @property
    def all_at_target(self) -> bool:
        """Return whether every touched file meets all targets, none regressed.

        False when no touched file is in the base: new files are judged by
        ``new_passes``. A new file off target is a regression, so it fails here.
        """
        return (
            self.has_tracked
            and not self.has_regression
            and all(r.at_target for r in self.files)
        )

    @property
    def exempt(self) -> bool:
        """Return whether a waiver or being at target exempts the change."""
        return self.has_waiver or self.all_at_target

    @property
    def at_target_only(self) -> bool:
        """Return whether the must-improve gate is met by being at target alone."""
        improved = any(r.improved for r in self.files)
        return self.all_at_target and not improved and not self.has_waiver

    @property
    def improvement_satisfied(self) -> bool:
        """Return whether the must-improve gate is met.

        A waiver exempts the change. Otherwise, when any touched file is in the
        base, the improvement must come from such a file, unless every touched
        file, new or tracked, is already at target on every metric and nothing
        regressed (at target no metric can improve further); a pure-add
        change is satisfied by new
        files that clear every target.
        """
        if self.exempt:
            return True
        present = self.has_tracked
        return any(r.credits(tracked_present=present) for r in self.files)

    def pass_note(self, *, waived: bool) -> str:
        """Return the must-improve gate's note for a passing change.

        ``waived`` is whether the run waived the must-improve gate.
        """
        if waived and not self.improvement_satisfied:
            return "no regressions (must-improve gate waived)"
        return self._earned_note()

    def _earned_note(self) -> str:
        if self.at_target_only:
            return "all touched files at target, no regressions"
        if self.has_waiver and not self._any_improved():
            return "no regressions (waived regression satisfies must-improve)"
        return "at least one metric improved, no regressions"

    def _any_improved(self) -> bool:
        return any(r.improved for r in self.files)

    def failures(self, *, gated: bool) -> tuple[Failure, ...]:
        """Return the failures of the change: regressions, and no improvement.

        ``gated`` is whether the must-improve gate applies to this run.
        """
        found = (
            self._regression(),
            self._unimproved(gated=gated),
            self._not_in_base(),
        )
        return tuple(f for f in found if f is not None)

    def _regression(self) -> Failure | None:
        if not self.has_regression:
            return None
        return Failure("regression", tuple(f"{p}: {m}" for p, m in self.regressions))

    def _not_in_base(self) -> Failure | None:
        named = tuple(f"{r.path}: {m}" for r in self.files for m in r.unplaced)
        return Failure("not-in-base", named) if named else None

    def _unimproved(self, *, gated: bool) -> Failure | None:
        if gated and not self.improvement_satisfied:
            return Failure("no-improvement")
        return None


@dataclass(frozen=True, slots=True)
class Failure:
    """One reason a verdict failed, naming what it concerns."""

    MEASURED: ClassVar[frozenset[str]] = frozenset(
        {
            "regression",
            "no-improvement",
            "suppression-increase",
            "new-violations",
            "stale-entries",
            "missing-row",
            "stale-row",
            "not-in-base",
        }
    )
    """The kinds that say a measured target is not met; advise may soften only these.

    Any other failure (unresolvable base, unreadable state, a parse error, a
    refused write) means the gate did not learn the answer, so it always fails.
    """

    USAGE: ClassVar[frozenset[str]] = frozenset({"nested-source", "blank-reason"})
    """The kinds that say the command line asked for the wrong thing: exit 2.

    ``nested-source``: a reset whose scores need the whole package named a
    source inside one. ``blank-reason``: a write that discards or waives
    recorded state was given no reason.
    """

    ADVISED: ClassVar[str] = "advise mode: exit 0; enforce mode would exit 1"

    kind: str
    subjects: tuple[str, ...] = ()

    @classmethod
    def exit_code(cls, failures: Iterable[Failure], *, advise: bool = False) -> int:
        """Return the exit code for a verdict's failures.

        The code is 0 only for no failure, or when ``advise`` is set and every
        failure is a measured one; 2 for a usage error; otherwise 1.
        """
        found = tuple(failures)
        if any(f.kind in cls.USAGE for f in found):
            return 2
        if advise and cls._all_measured(found):
            return 0
        return int(bool(found))

    @classmethod
    def advice(cls, failures: Iterable[Failure], *, advise: bool = False) -> list[str]:
        """Return the report line that marks a run advise mode softened to exit 0."""
        found = tuple(failures)
        softened = bool(found) and cls.exit_code(found, advise=advise) == 0
        return [cls.ADVISED] if softened else []

    @classmethod
    def _all_measured(cls, found: tuple[Failure, ...]) -> bool:
        return all(f.kind in cls.MEASURED for f in found)


@dataclass(frozen=True, slots=True)
class Verdict:
    """The result of an operation: failures (none means pass) and a note."""

    failures: tuple[Failure, ...] = ()
    note: str = ""
    review: Review | None = None
    improved: int = 0
    removed: tuple[str, ...] = ()
    written: tuple[str, ...] = ()
    kept: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        """Return whether the operation succeeded."""
        return not self.failures

    @classmethod
    def ok(
        cls,
        note: str = "",
        *,
        written: tuple[str, ...] = (),
        kept: tuple[str, ...] = (),
    ) -> Self:
        """Return a passing verdict: its ``note``, the rows written, those kept.

        ``kept`` names the recorded rows outside the source, left as they were.
        """
        return cls(note=note, written=written, kept=kept)

    @classmethod
    def refused(cls, failure: Failure) -> Self:
        """Return a failing verdict with the one ``failure``."""
        return cls(failures=(failure,))
