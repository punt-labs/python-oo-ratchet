"""Read the declared goal from the project's pyproject.toml."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.goalspec import GoalConfigError, GoalSpec
from oo_ratchet.core.domain.llmspec import LlmConfigError, LlmSpec

from .pyprojectconfig import PyprojectConfig

if TYPE_CHECKING:
    from pathlib import Path


class GoalSettings:
    """The ``[tool.oo-ratchet.goal]`` table of one pyproject, or its absence."""

    _path: Path | None

    def __new__(cls, path: Path | None) -> Self:
        """Bind the pyproject at ``path``; ``None`` when there is none."""
        self = super().__new__(cls)
        self._path = path
        return self

    def declared(self) -> bool:
        """Return whether the file holds a goal table at all (it may be invalid)."""
        if self._path is None:
            return False
        return bool(PyprojectConfig(self._path).table("tool", "oo-ratchet", "goal"))

    def present(self) -> bool:
        """Return whether the file names a goal table, even an empty one.

        An empty table is present: ``spec`` refuses it, so a caller that
        validates whatever is present refuses it too.
        """
        if self._path is None:
            return False
        return "goal" in PyprojectConfig(self._path).table("tool", "oo-ratchet")

    def spec(self) -> GoalSpec:
        """Return the validated goal; a missing table or file is an error."""
        if self._path is None:
            msg = "no pyproject.toml found: declare [tool.oo-ratchet.goal]"
            raise GoalConfigError(msg)
        table = PyprojectConfig(self._path).table("tool", "oo-ratchet", "goal")
        if not table:
            msg = f"no [tool.oo-ratchet.goal] table in {self._path}"
            raise GoalConfigError(msg)
        return GoalSpec.from_table(table)

    def llm(self) -> LlmSpec:
        """Return the advisor settings of the goal table's ``llm`` key, validated.

        No file, no goal table or no ``llm`` key is the defaults.
        """
        if self._path is None:
            return LlmSpec()
        goal = PyprojectConfig(self._path).table("tool", "oo-ratchet", "goal")
        try:
            return LlmSpec.from_table(goal.get("llm", {}))
        except LlmConfigError as exc:
            raise GoalConfigError(str(exc)) from None
