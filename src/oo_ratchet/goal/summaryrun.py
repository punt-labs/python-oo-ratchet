"""``oo-ratchet goal summary SRC [--since SHA]``: how the code moved since a commit."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.headgoal import HeadGoal
from oo_ratchet.core.adapters.scratchtree import GitCommitPath, GitScratchTree
from oo_ratchet.core.adapters.summaryview import SummaryView
from oo_ratchet.core.application.goalsummary import GoalSummary
from oo_ratchet.gate_command import Flag, GateOptions, GateSpec, Kind, Report
from oo_ratchet.source_set import SourceSelection

from .failures import UNANSWERABLE, GoalInputError
from .treemeasure import TreeMeasure

SUMMARY_SPEC = GateSpec(
    prog="oo-ratchet goal summary",
    description="how the code moved since a commit, measured from git history",
    actions=(),
    modifiers=(
        Flag("--json", Kind.SWITCH, "emit one JSON object"),
        Flag(
            "--since",
            Kind.OPTIONAL,
            "the commit the session started at (default: where the branch left main)",
            "SHA",
        ),
    ),
)

_UNLISTED = "git could not list the commits since origin/main: pass --since SHA"


class GoalSummaryRun:
    """Measure the goal at a commit and after each later one, in scratch checkouts."""

    _opts: GateOptions

    def __new__(cls, options: GateOptions) -> Self:
        """Bind the parsed options of one ``goal summary`` run."""
        self = super().__new__(cls)
        self._opts = options
        return self

    def run(self) -> Report:
        """Return the summary lines and the exit code, or raise GoalInputError."""
        if not self._opts.present:
            msg = f"Not found: {self._opts.src}"
            raise GoalInputError(msg)
        try:
            return self._report()
        except UNANSWERABLE as exc:
            raise GoalInputError(str(exc)) from exc

    def _since(self, repo: GitRepo) -> str:
        """Return ``--since``, else where the branch left main."""
        if self._opts.since is not None:
            return self._opts.since
        base = repo.resolve(None)
        if base is None:
            msg = (
                "--since SHA is required: no origin/main shares history with HEAD"
                " (it is missing, or the clone is shallow: git fetch --unshallow)"
            )
            raise GoalInputError(msg)
        return self._left_main(repo, base)

    @staticmethod
    def _left_main(repo: GitRepo, base: str) -> str:
        """Return the first-parent commit HEAD's branch forked from origin/main.

        The merge base can be a second-parent commit after main is merged in,
        which the first-parent traversal rejects; this finds the fork point on
        the first-parent path instead. ``base`` serves only when ``HEAD`` adds
        nothing to origin/main; a git failure is an error, never a fallback.
        """
        listing = repo.run(
            ["rev-list", "--first-parent", "HEAD", "--not", "origin/main"]
        )
        if listing is None:
            raise GoalInputError(_UNLISTED)
        if not listing.split():
            return base
        return GoalSummaryRun._parent(repo, listing.split()[-1])

    @staticmethod
    def _parent(repo: GitRepo, commit: str) -> str:
        parent = repo.run(["rev-parse", "--verify", f"{commit}^"])
        if not parent:
            raise GoalInputError(_UNLISTED)
        return parent.strip()

    def _report(self) -> Report:
        selection = SourceSelection(self._opts.src)
        repo = GitRepo.stateless(selection.anchor)
        root = repo.root
        if root is None or not selection.inside(root):
            msg = f"{selection} is not inside a git repository"
            raise GoalInputError(msg)
        since = self._since(repo)
        tree = GitScratchTree(root)
        spec = HeadGoal(tree, selection, root).spec()
        commits = GitCommitPath(root).since(since)
        measure = TreeMeasure(spec, selection, root)
        summary = GoalSummary(tree, measure.standings_at).run(commits)
        view = SummaryView(summary)
        lines = [view.json_text()] if self._opts.json else view.lines()
        return lines, summary.last.standings.exit_code
