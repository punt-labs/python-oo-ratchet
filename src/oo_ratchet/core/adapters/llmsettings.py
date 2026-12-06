"""Read the advisor's settings from the project's pyproject.toml."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.core.domain.llmspec import LlmConfigError, LlmSpec

from .pyprojectconfig import PyprojectConfig

if TYPE_CHECKING:
    from pathlib import Path


class LlmSettings:
    """The advisor settings in ``[tool.oo-ratchet.goal.llm]``, or their absence."""

    _path: Path | None

    def __new__(cls, path: Path | None) -> Self:
        """Bind the pyproject at ``path``; None when there is none.

        The file is read when ``spec`` is called, not here.
        """
        self = super().__new__(cls)
        self._path = path
        return self

    def spec(self) -> LlmSpec:
        """Return the validated settings; no file or no table is the defaults."""
        if self._path is None:
            return LlmSpec()
        goal = PyprojectConfig(self._path).table("tool", "oo-ratchet", "goal")
        try:
            return LlmSpec.from_table(goal["llm"]) if "llm" in goal else LlmSpec()
        except LlmConfigError as exc:
            raise GoalConfigError(str(exc)) from None
