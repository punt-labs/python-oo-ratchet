"""Which ``goal propose`` flow a command line asks for: one cause, or the whole goal."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalconfig import GoalConfig
from oo_ratchet.core.adapters.goalpost import GoalPost
from oo_ratchet.core.adapters.smellsession import smell_candidates
from oo_ratchet.core.adapters.smellview import ShortlistView

from .failures import GoalInputError
from .measured import project_file, smell_reviews
from .nextflow import NextFlow
from .proposeflow import ProposeFlow

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.source_set import SourceSelection


@dataclass(frozen=True, slots=True)
class Ask:
    """How the command line asked: what to do, JSON output, and where events go."""

    dry_run: bool
    as_json: bool
    sink: ProposalSink | None
    shortlist: bool = False


def flow_for(
    selection: SourceSelection, cause: str | None, ask: Ask
) -> ProposeFlow | NextFlow | _ShortlistFlow:
    """Return the flow for the named ``cause``, or for the whole goal without one."""
    if ask.shortlist:
        if cause is not None or ask.dry_run:
            msg = "--shortlist takes no --cause and no --dry-run-prompt"
            raise GoalInputError(msg)
        return _ShortlistFlow(selection, as_json=ask.as_json)
    if cause is None:
        return NextFlow(
            selection, dry_run=ask.dry_run, as_json=ask.as_json, sink=ask.sink
        )
    return ProposeFlow(
        selection, cause, dry_run=ask.dry_run, as_json=ask.as_json, sink=ask.sink
    )


class _ShortlistFlow:
    """Show the places the smell review would ask about; need no key, send nothing."""

    _selection: SourceSelection
    _json: bool

    def __new__(cls, selection: SourceSelection, *, as_json: bool) -> Self:
        """Bind the selection and the JSON setting."""
        self = super().__new__(cls)
        self._selection = selection
        self._json = as_json
        return self

    def report(self) -> tuple[list[str], int]:
        """Return the shortlist lines and exit code 0."""
        pyproject = project_file(self._selection)
        GoalPost(self._selection).spec()  # refuse what the other flows refuse
        config = GoalConfig(pyproject)
        root = pyproject.absolute().parent
        exclude = config.llm().exclude
        reviews = smell_reviews(self._selection, config)
        found = smell_candidates(self._selection, root, exclude, reviews)
        view = ShortlistView(found)
        return ([view.json_text()] if self._json else view.lines()), 0
