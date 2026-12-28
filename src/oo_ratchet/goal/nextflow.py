"""The work of ``goal propose`` with no cause: every finding in, the next steps out."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalconfig import GoalConfig
from oo_ratchet.core.adapters.goalpost import GoalPost
from oo_ratchet.core.adapters.nextstepsession import NextStepSession
from oo_ratchet.core.adapters.nextview import NextView
from oo_ratchet.core.adapters.planview import PreviewView
from oo_ratchet.core.adapters.proposalsession import ProposalSession
from oo_ratchet.core.adapters.smellsession import SmellSession, smell_candidates
from oo_ratchet.core.application.proposals import Proposal

from .measured import project_file, smell_reviews, standings_of
from .scanmodules import scanned_modules

if TYPE_CHECKING:
    from oo_ratchet.core.adapters.smellview import SmellPreview, SmellView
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
        pyproject = project_file(selection)
        standings = standings_of(GoalPost(selection).spec(), selection)
        root = pyproject.absolute().parent
        config = GoalConfig(pyproject)
        llm = config.llm()
        session = ProposalSession(
            llm,
            scanned_modules(selection, root),
            {m: r for s in standings.each for m, r in s.rings.items()},
            root,
        )
        session.permit()
        reviews = smell_reviews(selection, config)
        candidates = smell_candidates(selection, root, llm.exclude, reviews)
        smells = SmellSession(session, candidates)
        return self._ask(NextStepSession(session, standings), smells)

    def _ask(self, whole: NextStepSession, smells: SmellSession) -> Report:
        """Return the next steps and then the smell review, which asks on its own."""
        if self._dry_run:
            sent = whole.preview()
            if sent is not None:
                first = PreviewView("next-steps", sent[0], sent[1])
                return self._out(first, 0, smells.preview())
            empty = NextView(Proposal("nothing-to-propose"))
            return self._out(empty, 0, smells.preview())
        view = NextView(whole.ask(self._sink) or Proposal("nothing-to-propose"))
        return self._out(view, view.exit_code, smells.judge())

    def _out(
        self,
        view: NextView | PreviewView,
        code: int,
        smells: SmellView | SmellPreview | None,
    ) -> Report:
        """Return ``view`` and ``smells`` as one JSON object under ``--json``, or text.

        The exit code is 1 when either part got no answer.
        """
        if smells is None:
            return ([view.json_text()] if self._json else view.lines()), code
        worst = max(code, smells.exit_code)
        if self._json:
            document = {**view.document(), "smells": smells.document()}
            return [json.dumps(document, sort_keys=True)], worst
        return [*view.lines(), "", *smells.lines()], worst
