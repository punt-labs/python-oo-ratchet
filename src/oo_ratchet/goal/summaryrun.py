"""``oo-ratchet goal summary SRC --since SHA``: how the code moved since a commit."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.committedgoal import CommittedGoal
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.scratchtree import GitCommitPath, GitScratchTree
from oo_ratchet.core.adapters.summaryview import SummaryView
from oo_ratchet.core.application.goalsummary import GoalSummary
from oo_ratchet.gate_command import Flag, GateOptions, GateSpec, Kind, Report
from oo_ratchet.source_set import SourceSelection

from .failures import UNANSWERABLE, GoalInputError
from .treemeasure import TreeMeasure

if TYPE_CHECKING:
    from pathlib import Path

SUMMARY_SPEC = GateSpec(
    prog="oo-ratchet goal summary",
    description="how the code moved since a commit, measured from git history",
    actions=(),
    modifiers=(
        Flag("--json", Kind.SWITCH, "emit one JSON object"),
        Flag("--since", Kind.OPTIONAL, "the commit the session started at", "SHA"),
    ),
)


class GoalSummaryRun:
    """Measure the goal at a commit and after each later one, in scratch checkouts."""

    _opts: GateOptions

    def __new__(cls, options: GateOptions) -> Self:
        self = super().__new__(cls)
        self._opts = options
        return self

    def run(self) -> Report:
        """Return the summary lines and the exit code, or raise GoalInputError."""
        since = self._opts.since
        if since is None:
            msg = "--since SHA is required"
            raise GoalInputError(msg)
        if not self._opts.anchor.exists():
            msg = f"Not found: {self._opts.src}"
            raise GoalInputError(msg)
        try:
            return self._report(since)
        except UNANSWERABLE as exc:
            raise GoalInputError(str(exc)) from exc

    @staticmethod
    def _pyproject(selection: SourceSelection, root: Path) -> str:
        """Return where the project's pyproject sits, relative to the repository."""
        found = selection.layer_settings(parse=False).path
        if found is None or not found.resolve().is_relative_to(root.resolve()):
            msg = "no pyproject.toml inside the repository: declare the goal there"
            raise GoalInputError(msg)
        return found.resolve().relative_to(root.resolve()).as_posix()

    def _report(self, since: str) -> Report:
        selection = SourceSelection(self._opts.src)
        root = GitRepo.stateless(selection.anchor).root
        if root is None or not selection.inside(root):
            msg = f"{selection} is not inside a git repository"
            raise GoalInputError(msg)
        spec = CommittedGoal(GitRepo.stateless(root), "HEAD").spec(
            self._pyproject(selection, root)
        )
        commits = GitCommitPath(root).since(since)
        measure = TreeMeasure(spec, selection, root)
        summary = GoalSummary(GitScratchTree(root), measure.standings_at).run(commits)
        view = SummaryView(summary)
        lines = [view.json_text()] if self._opts.json else view.lines()
        return lines, summary.last.standings.exit_code
