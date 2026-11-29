"""Read the declared goal from the pyproject.toml committed at a ref."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.goalspec import GoalConfigError, GoalSpec

from .stablepaths import RepoPaths

if TYPE_CHECKING:
    from .gitrepo import GitRepo


class CommittedGoal:
    """The ``[tool.oo-ratchet.goal]`` table as committed, never as edited."""

    _git: GitRepo
    _ref: str

    def __new__(cls, git: GitRepo, ref: str) -> Self:
        self = super().__new__(cls)
        self._git = git
        self._ref = ref
        return self

    def spec_near(self, anchor: Path) -> GoalSpec:
        """Return the goal of the nearest pyproject committed at or above ``anchor``.

        The search walks the committed tree, so the work tree never decides it.
        """
        root = self._git.root
        if root is None:
            raise GoalConfigError("not inside a git repository")
        directory = RepoPaths(root).relative(anchor)
        for parent in (directory, *directory.parents):
            candidate = (parent / "pyproject.toml").as_posix()
            if self._git.show(self._ref, candidate) is not None:
                return self.spec(candidate)
        msg = f"no pyproject.toml at {self._ref} at or above {directory.as_posix()}"
        raise GoalConfigError(msg)

    def spec(self, relpath: str) -> GoalSpec:
        """Return the validated goal of ``relpath`` at the ref.

        Raises GoalConfigError when the file or the table is absent or the
        file does not parse.
        """
        where = f"{self._ref}:{relpath}"
        text = self._git.show(self._ref, relpath)
        if text is None:
            msg = f"no {relpath} at {self._ref}: commit [tool.oo-ratchet.goal]"
            raise GoalConfigError(msg)
        try:
            node: object = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            msg = f"cannot read {where}: {exc}"
            raise GoalConfigError(msg) from exc
        for key in ("tool", "oo-ratchet", "goal"):
            node = node.get(key) if isinstance(node, dict) else None
        if not isinstance(node, dict) or not node:
            msg = f"no [tool.oo-ratchet.goal] table in {where}"
            raise GoalConfigError(msg)
        return GoalSpec.from_table(node)
