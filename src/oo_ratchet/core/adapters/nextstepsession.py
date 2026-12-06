"""The whole-goal advisor of one propose run: every finding in, next steps out."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.application.nextsteps import NextSteps
from oo_ratchet.core.application.proposals import Proposals
from oo_ratchet.core.application.survey import Survey
from oo_ratchet.core.domain.causes import Cause
from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.plans import PlanRefusedError

from .proposalsession import ProposalRefusedError

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.core.application.proposals import Proposal
    from oo_ratchet.core.domain.standings import Standings

    from .proposalsession import ProposalSession


class NextStepSession:
    """Asks which step comes next, given every finding, then plans that step.

    It uses the model, the settings and the source reading of a
    ``ProposalSession``, so the same two consents and the same limits apply.
    """

    _session: ProposalSession
    _standings: Standings

    def __new__(cls, session: ProposalSession, standings: Standings) -> Self:
        """Bind the ``session`` that builds and limits the model call.

        ``standings`` supply the gaps of every check that the survey asks about.
        """
        self = super().__new__(cls)
        self._session = session
        self._standings = standings
        return self

    def _everything(self) -> Cause | None:
        """Return one cause that holds every gap of every check; ``None`` if none."""
        gaps = tuple(g for s in self._standings.each for g in s.distance.gaps)
        return Cause("next-steps", gaps) if gaps else None

    def _survey(self) -> Survey:
        return Survey(self._standings, self._session.prompt_limit())

    def _advisor(self) -> NextSteps:
        planner, model = self._session.built()
        return NextSteps(model, planner, self._survey())

    def ask(self, sink: ProposalSink | None) -> Proposal | None:
        """Return the next steps; ``None`` when no check found anything."""
        everything = self._everything()
        if everything is None:
            return None
        try:
            limits = self._session.limits()
            return Proposals(self._advisor(), limits, sink).run(everything, "")
        except (ModelError, PlanRefusedError) as exc:
            raise ProposalRefusedError(str(exc)) from exc

    def preview(self) -> tuple[int, dict[str, Any]] | None:
        """Return the size and body of the first request; ``None`` if nothing found."""
        everything = self._everything()
        if everything is None:
            return None
        text = self._survey().ask(everything)[0]
        size = len(text.encode("utf-8"))
        self._session.within(size)
        request = self._session.built()[1].request(text)
        return size, {k: v for k, v in request.items() if k != "timeout"}
