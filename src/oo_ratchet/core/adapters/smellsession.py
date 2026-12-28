"""The smell review of one propose run: shortlist the source, then ask about it."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.plans import PlanRefusedError
from oo_ratchet.core.domain.reviewed import Seen
from oo_ratchet.core.domain.smell_shortlist import shortlist

from .smellview import SmellPreview, SmellView
from .sourcefiles import RootedSourceFiles

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from oo_ratchet.core.domain.modulesource import ModuleSource
    from oo_ratchet.core.domain.reviewed import Reviews
    from oo_ratchet.core.domain.smell_candidate import Candidate

    from .proposalsession import ProposalSession

_log = logging.getLogger(__name__)


def smell_candidates(
    source: ModuleSource, root: Path, exclude: Sequence[str], reviews: Reviews
) -> tuple[Candidate, ...]:
    """Return the shortlist, paths relative to ``root``.

    A file outside ``root``, or one the advisor never sends, is not read. A
    place ``reviews`` records under its smell's name is left out.
    """
    files = RootedSourceFiles(root, exclude)

    def sendable(path: Path) -> bool:
        absolute = path.absolute()
        if not absolute.is_relative_to(root):
            return False
        return files.permits(absolute.relative_to(root).as_posix())

    def reviewed(candidate: Candidate) -> bool:
        place = candidate.under(root)
        key = (str(place.smell), place.path.as_posix(), place.symbol)
        return reviews.covers(Seen(key, place.detail))

    index = ModuleIndex(source, keep=sendable)
    for path in index.skipped:
        _log.warning("smell review left out %s: it does not parse", path)
    return tuple(c.under(root) for c in shortlist(index, reviewed))


class SmellSession:
    """Asks the model of a ``ProposalSession`` about the shortlisted places.

    It runs after that session's ``permit``, so the same consents apply.
    """

    _session: ProposalSession
    _candidates: tuple[Candidate, ...]

    def __new__(
        cls, session: ProposalSession, candidates: tuple[Candidate, ...]
    ) -> Self:
        """Bind the ``session`` that builds the model and the places to judge."""
        self = super().__new__(cls)
        self._session = session
        self._candidates = candidates
        return self

    def judge(self) -> SmellView | None:
        """Return the verdicts; ``None`` when nothing was shortlisted."""
        if not self._candidates:
            return None
        return SmellView(self._session.reviewer().judge(self._candidates))

    def preview(self) -> SmellPreview | None:
        """Return the request that would be sent; ``None`` when there is none."""
        if not self._candidates:
            return None
        reviewer = self._session.reviewer()
        try:
            prompt = reviewer.prompt(self._candidates)
        except PlanRefusedError as exc:
            return SmellPreview.refused(str(exc), len(self._candidates))
        left_out = len(self._candidates) - len(prompt.shown)
        return SmellPreview(prompt.size, self._session.body(prompt.text), left_out)
