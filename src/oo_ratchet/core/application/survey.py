"""The first question for the whole goal: every finding, as a prompt that fits."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.causes import Causes
from oo_ratchet.core.domain.plans import PlanRefusedError
from oo_ratchet.core.domain.ranking import Ranker

from .surveyprompt import SurveyPrompt

if TYPE_CHECKING:
    from collections.abc import Sequence

    from oo_ratchet.core.domain.causes import Cause
    from oo_ratchet.core.domain.standings import Standings

MOST_STEPS = 3


class Survey:
    """Builds the prompt that asks which step comes next, from every gap found."""

    _standings: Standings
    _limit: int

    def __new__(cls, standings: Standings, max_prompt_bytes: int) -> Self:
        """Hold the ``standings`` to survey and the prompt size limit.

        ``max_prompt_bytes`` is the most bytes ``ask`` lets its prompt use.
        """
        self = super().__new__(cls)
        self._standings = standings
        self._limit = max_prompt_bytes
        return self

    def ask(self, everything: Cause) -> tuple[str, Sequence[Cause]]:
        """Return the prompt and the causes it shows, best first.

        ``everything`` holds every gap of every check. Raises PlanRefusedError
        when even the framing alone is over the prompt limit.
        """
        rings = {m: r for s in self._standings.each for m, r in s.rings.items()}
        modes = {s.check: s.target.mode for s in self._standings.each}
        offered = Ranker(modes).rank(Causes(rings).group(everything.gaps)).causes
        prompt = SurveyPrompt(self._standings, offered, rings, MOST_STEPS)
        text, count = prompt.fit(self._limit)
        size = len(text.encode("utf-8"))
        if size > self._limit:
            msg = f"prompt is {size} bytes, over the limit of {self._limit}"
            raise PlanRefusedError(msg)
        return text, offered[:count]
