"""Asks a model which step to take next, then plans that step with the code open."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.domain.causes import Cause, Causes
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.ranking import Ranker

from .planreply import read_json
from .surveyprompt import SurveyPrompt

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from oo_ratchet.core.domain.plans import Plan
    from oo_ratchet.core.domain.standings import Standings

    from .modelplanner import ModelPlanner
    from .modelports import TextModel

MOST_STEPS = 3
MOST_READS = 8
_REPLY_BYTES = 65536
_SAFE_READ = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")


class NextSteps:
    """The advisor for the whole goal: choose the next step, then plan it.

    One call sees every cause (``SurveyPrompt``) and names at most ``MOST_STEPS``
    next steps, the causes each clears and the files to read first. A second call
    plans those steps with the source of the modules involved. The reply of the
    first call is untrusted: a cause id that was not offered is refused, and a
    file to read that is not a plain relative path is dropped.
    """

    _model: TextModel
    _planner: ModelPlanner
    _standings: Standings
    _limit: int
    _modules: Mapping[str, Sequence[str]]

    def __new__(
        cls,
        model: TextModel,
        planner: ModelPlanner,
        standings: Standings,
        max_prompt_bytes: int,
        modules: Mapping[str, Sequence[str]],
    ) -> Self:
        self = super().__new__(cls)
        self._model = model
        self._planner = planner
        self._standings = standings
        self._limit = max_prompt_bytes
        self._modules = modules
        return self

    def plan(self, cause: Cause, advice: str) -> Plan:
        """Return the plan for the next step; ``cause`` holds every gap.

        Raises ModelError when either reply is not usable or the prompt is too big.
        """
        offered = self._offered(cause)
        text = self.survey(cause)
        if len(text.encode("utf-8")) > self._limit:
            raise ModelError("prompt_too_large")
        reply = self._model.complete(text)
        chosen, why = _chosen(reply, {c.id: c for c in offered}, self._modules)
        return self._planner.plan(chosen, f"{advice} {why}".strip())

    def survey(self, cause: Cause) -> str:
        """Return the first prompt, the one that asks which step comes next."""
        rings = {m: r for s in self._standings.each for m, r in s.rings.items()}
        prompt = SurveyPrompt(self._standings, self._offered(cause), rings, MOST_STEPS)
        return prompt.fit(self._limit)

    def _offered(self, cause: Cause) -> Sequence[Cause]:
        """Return every cause of ``cause.gaps``, best first."""
        rings = {m: r for s in self._standings.each for m, r in s.rings.items()}
        modes = {s.check: s.target.mode for s in self._standings.each}
        return Ranker(modes).rank(Causes(rings).group(cause.gaps)).causes


def _chosen(
    reply: str, offered: Mapping[str, Cause], modules: Mapping[str, Sequence[str]]
) -> tuple[Cause, str]:
    """Return the cause the chosen steps make together, and why they were chosen."""
    steps = _steps(read_json(reply, _REPLY_BYTES))
    ids = _ids(steps, offered)
    reads = [
        r
        for s in steps
        for r in s["read"]
        if _SAFE_READ.match(r) and _scanned(r, modules)
    ]
    gaps = [g for i in ids for g in offered[i].gaps]
    gaps += [_context(p) for p in dict.fromkeys(reads) if ".." not in p][:MOST_READS]
    return Cause("+".join(sorted(ids)), tuple(gaps)), " ".join(s["why"] for s in steps)


def _scanned(path: str, modules: Mapping[str, Sequence[str]]) -> bool:
    """Return whether ``path`` names a scanned file or a module the scanner keyed.

    With no scanned modules nothing is admitted, so the advisor never reads
    a file the scan did not find.
    """
    if any(path in paths for paths in modules.values()):
        return True
    parts = path.removesuffix(".py").split("/")
    if parts[-1] == "__init__" and len(parts) > 1:
        parts = parts[:-1]
    return bool(modules.get(".".join(parts)))


def _context(path: str) -> Gap:
    detail = "the advisor asked to read this first"
    return Gap("context", "read-first", path, "", 2, detail)


def _steps(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or set(data) != {"steps"}:
        raise ModelError("bad_reply")
    steps = data["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= MOST_STEPS:
        raise ModelError("bad_reply")
    if not all(_valid(step) for step in steps):
        raise ModelError("bad_reply")
    return steps


def _valid(step: object) -> bool:
    """Return whether ``step`` has exactly the keys and types a step must have."""
    return (
        isinstance(step, dict)
        and set(step) == {"causes", "why", "read"}
        and isinstance(step["why"], str)
        and _strings(step["causes"], 1)
        and _strings(step["read"], 0)
    )


def _ids(steps: list[dict[str, Any]], offered: Mapping[str, Cause]) -> list[str]:
    """Return the cause ids the steps name, first seen first; refuse an unoffered id."""
    ids: list[str] = []
    for step in steps:
        for cause_id in step["causes"]:
            if cause_id not in offered:
                raise ModelError("bad_reply")
            if cause_id not in ids:
                ids.append(cause_id)
    return ids


def _strings(value: object, least: int) -> bool:
    return (
        isinstance(value, list)
        and len(value) >= least
        and all(isinstance(v, str) for v in value)
    )
