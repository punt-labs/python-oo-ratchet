"""The work of ``goal propose`` with no cause: every finding in, the next steps out."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalconfig import GoalConfig
from oo_ratchet.core.adapters.goalpost import GoalPost
from oo_ratchet.core.adapters.nextstepsession import NextStepSession
from oo_ratchet.core.adapters.nextview import NextView
from oo_ratchet.core.adapters.planview import PreviewView
from oo_ratchet.core.adapters.proposalsession import ProposalSession
from oo_ratchet.core.application.proposals import Proposal

from .failures import GoalInputError
from .measured import require_directories, standings_of
from .scanmodules import scanned_modules

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.source_set import SourceSelection

type Report = tuple[list[str], int]


class NextFlow:
    """Ask a model which step comes next, from every finding; write no file.

    The same two consents as ``propose --cause`` apply, and each refusal happens
    before any network use.
    """

    _selection: SourceSelection
    _dry_run: bool
    _json: bool
    _sink: ProposalSink | None

    def __new__(
        cls,
        selection: SourceSelection,
        *,
        dry_run: bool,
        as_json: bool,
        sink: ProposalSink | None = None,
    ) -> Self:
        """Bind the selection and the dry-run, JSON and sink settings."""
        self = super().__new__(cls)
        self._selection = selection
        self._dry_run = dry_run
        self._json = as_json
        self._sink = sink
        return self

    def report(self) -> Report:
        """Return the next steps, or the request a dry run would send."""
        selection = self._selection
        if not selection.anchor.exists():
            msg = f"Not found: {selection}"
            raise GoalInputError(msg)
        require_directories(selection)
        pyproject = selection.layer_settings(parse=False).path
        if pyproject is None:
            msg = "no pyproject.toml found: declare [tool.oo-ratchet.goal]"
            raise GoalInputError(msg)
        standings = standings_of(GoalPost(selection).spec(), selection)
        root = pyproject.absolute().parent
        session = ProposalSession(
            GoalConfig(pyproject).llm(),
            scanned_modules(selection, root),
            {m: r for s in standings.each for m, r in s.rings.items()},
            root,
        )
        session.permit()
        return self._ask(NextStepSession(session, standings))

    def _ask(self, whole: NextStepSession) -> Report:
        if self._dry_run:
            sent = whole.preview()
            if sent is not None:
                return self._out(PreviewView("next-steps", sent[0], sent[1]), 0)
            return self._out(NextView(Proposal("nothing-to-propose")), 0)
        view = NextView(whole.ask(self._sink) or Proposal("nothing-to-propose"))
        return self._out(view, view.exit_code)

    def _out(self, view: NextView | PreviewView, code: int) -> Report:
        """Return ``view`` as one JSON object under ``--json``, else as text."""
        return ([view.json_text()] if self._json else view.lines()), code
