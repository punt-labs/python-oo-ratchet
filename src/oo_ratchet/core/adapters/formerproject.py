"""Find where a project was at a commit, from the files that moved since.

A project is a folder with a pyproject. One that still declares its goal in its
place gave files away and did not move.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from .goalsettings import GoalSettings

if TYPE_CHECKING:
    from oo_ratchet.core.domain.changes import Diff

PYPROJECT = "pyproject.toml"


def former_project(
    project: Path, repo: Path, checkout: Path, moves: Diff
) -> Path | None:
    """Return the folder most files now in ``project`` came from, if it moved.

    ``checkout`` is the commit's tree and ``moves`` what changed from it to the
    work tree ``repo``; both folders are relative to the repository. ``None``
    when no file came from a project that left its place, so ``project`` is new.
    """
    gone = _gone(repo, moves)
    came = [
        _home(Path(old), checkout)
        for new, old in moves.renames.items()
        if Path(new).is_relative_to(project)
    ]
    homes = Counter(home for home in came if home in gone)
    return max(sorted(homes), key=homes.__getitem__) if homes else None


def _gone(repo: Path, moves: Diff) -> set[Path]:
    """Return the folders whose changed pyproject declares no goal there now.

    A pyproject git reports as unchanged is still there, also when a sparse
    checkout keeps it off the disk.
    """
    changed = {Path(p) for p in moves.touched | set(moves.renames.values())}
    configs = {path for path in changed if path.name == PYPROJECT}
    return {path.parent for path in configs if not _declares(repo / path)}


def _declares(config: Path) -> bool:
    """Return whether ``config`` is there and holds a goal table."""
    return config.exists() and GoalSettings(config).declared()


def _home(old: Path, checkout: Path) -> Path | None:
    """Return the project folder that held the file ``old`` in ``checkout``."""
    holders = (p for p in old.parents if (checkout / p / PYPROJECT).is_file())
    return next(holders, None)
