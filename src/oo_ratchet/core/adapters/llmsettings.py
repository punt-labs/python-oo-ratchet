"""Read the advisor's settings from the project's pyproject.toml."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.core.domain.llmspec import LlmConfigError, LlmSpec

from .pyprojectconfig import PyprojectConfig

if TYPE_CHECKING:
    from pathlib import Path


def llm_spec(path: Path | None) -> LlmSpec:
    """Return the validated settings in ``[tool.oo-ratchet.goal.llm]``.

    ``path`` is the pyproject, None when there is none. No file or no table
    is the defaults.
    """
    if path is None:
        return LlmSpec()
    goal = PyprojectConfig(path).table("tool", "oo-ratchet", "goal")
    try:
        return LlmSpec.from_table(goal["llm"]) if "llm" in goal else LlmSpec()
    except LlmConfigError as exc:
        raise GoalConfigError(str(exc)) from None
