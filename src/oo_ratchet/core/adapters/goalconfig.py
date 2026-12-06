"""Everything the project's pyproject.toml declares about the goal."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from .goalsettings import GoalSettings
from .llmsettings import LlmSettings

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.core.domain.llmspec import LlmSpec


class GoalConfig:
    """The targets and the advisor settings of one pyproject, or their absence."""

    _path: Path | None

    def __new__(cls, path: Path | None) -> Self:
        """Bind the pyproject at ``path``; ``None`` when there is none."""
        self = super().__new__(cls)
        self._path = path
        return self

    def spec(self) -> GoalSpec:
        """Return the validated targets; a missing table or file is an error."""
        return GoalSettings(self._path).spec()

    def llm(self) -> LlmSpec:
        """Return the validated advisor settings; absence is the defaults."""
        return LlmSettings(self._path).spec()
