"""Everything the project's pyproject.toml declares about the goal."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.core.domain.llmspec import LlmConfigError, LlmSpec

from .goalsettings import GoalSettings
from .pyprojectconfig import PyprojectConfig

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.domain.goalspec import GoalSpec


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
        """Return the settings of ``[tool.oo-ratchet.goal.llm]``, validated.

        No file or no table is the defaults. The file is read here.
        """
        if self._path is None:
            return LlmSpec()
        goal = PyprojectConfig(self._path).table("tool", "oo-ratchet", "goal")
        try:
            return LlmSpec.from_table(goal["llm"]) if "llm" in goal else LlmSpec()
        except LlmConfigError as exc:
            raise GoalConfigError(str(exc)) from None
