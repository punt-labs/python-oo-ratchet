"""Paths of a repository, kept stable across scratch checkouts."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.application.goalcheck import GoalCheck
from oo_ratchet.core.domain.standings import Standings

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalports import Gauge
    from oo_ratchet.core.domain.gaps import Gap
    from oo_ratchet.core.domain.goalspec import Target


class RepoPaths:
    """Where a path sits in the repository, keeping the spelling of its last name.

    A symlink named by the user keeps its own name (it is a different package
    name from its target); the directories above it are resolved.
    """

    _repo: Path

    def __new__(cls, repo: Path) -> Self:
        self = super().__new__(cls)
        self._repo = repo.resolve()
        return self

    def relative(self, path: Path) -> PurePosixPath:
        """Return ``path`` relative to the repository root."""
        spelled = Path(os.path.normpath(path.absolute()))
        placed = spelled.parent.resolve() / spelled.name
        if not placed.is_relative_to(self._repo):
            msg = (
                f"{path} is not inside the repository {self._repo}: name the "
                "package directory, not a link to the repository root"
            )
            raise ValueError(msg)
        return PurePosixPath(placed.relative_to(self._repo).as_posix())


class StablePaths:
    """A suppressions gauge whose gap identities do not name the scratch checkout."""

    _gauge: Gauge
    _checkout: Path

    def __new__(cls, gauge: Gauge, checkout: Path) -> Self:
        self = super().__new__(cls)
        self._gauge = gauge
        self._checkout = checkout
        return self

    @classmethod
    def of(cls, gauge: Gauge, checkout: Path) -> Gauge:
        """Return ``gauge`` re-keyed by repository-relative paths when it needs it."""
        return cls(gauge, checkout) if gauge.check == "suppressions" else gauge

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self._gauge.check

    def gaps(self) -> tuple[Gap, ...]:
        """Return the gaps with the checkout's directory cut from every path."""
        return tuple(self._stable(g) for g in self._gauge.gaps())

    def _stable(self, gap: Gap) -> Gap:
        for prefix in (f"{self._checkout}/", f"{self._checkout.resolve()}/"):
            if gap.module.startswith(prefix):
                return replace(
                    gap,
                    module=gap.module.removeprefix(prefix),
                    detail=gap.detail.replace(prefix, ""),
                )
        return gap


class ScratchStandings:
    """Where each declared target stands, measured in a scratch checkout."""

    _gauges: tuple[tuple[Target, Gauge], ...]
    _checkout: Path

    def __new__(cls, gauges: tuple[tuple[Target, Gauge], ...], checkout: Path) -> Self:
        self = super().__new__(cls)
        self._gauges = gauges
        self._checkout = checkout
        return self

    def standings(self) -> Standings:
        """Return the standings, with gap identities free of the scratch path."""
        stable = ((t, StablePaths.of(g, self._checkout)) for t, g in self._gauges)
        return Standings(tuple(GoalCheck(t, g).standing() for t, g in stable))
