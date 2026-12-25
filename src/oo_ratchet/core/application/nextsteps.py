"""Asks a model which step to take next, then plans that step with the code open."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.causes import Cause
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.parsed import as_strings, is_list, is_table

from .planreply import read_json
from .survey import MOST_STEPS

if TYPE_CHECKING:
    from collections.abc import Mapping

    from oo_ratchet.core.domain.plans import Plan

    from .modelplanner import ModelPlanner
    from .modelports import TextModel
    from .survey import Survey

MOST_READS = 8
_REPLY_BYTES = 65536
_SAFE_READ = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")


class NextSteps:
    """The advisor for the whole goal: choose the next step, then plan it.

    One call sees every cause (``Survey``) and names at most ``MOST_STEPS`` next
    steps, the causes each clears and the files to read first. A second call
    plans those steps with the source of the modules involved. The reply of the
    first call is untrusted: a cause id that was not shown is refused, and a file
    to read that is not a plain relative path is dropped.
    """

    _model: TextModel
    _planner: ModelPlanner
    _survey: Survey

    def __new__(cls, model: TextModel, planner: ModelPlanner, survey: Survey) -> Self:
        """Build an advisor that chooses with ``model`` and plans with ``planner``."""
        self = super().__new__(cls)
        self._model = model
        self._planner = planner
        self._survey = survey
        return self

    def plan(self, cause: Cause, advice: str) -> Plan:
        """Return the plan for the next step; ``cause`` holds every gap.

        Raises PlanRefusedError when the survey cannot fit in the prompt limit,
        and ModelError when either reply is not usable. Only a cause the survey
        showed can be chosen.
        """
        text, shown = self._survey.ask(cause)
        chosen, why = _chosen(self._model.complete(text), {c.id: c for c in shown})
        return self._planner.plan(chosen, f"{advice} {why}".strip())


def _chosen(reply: str, offered: Mapping[str, Cause]) -> tuple[Cause, str]:
    """Return the cause the chosen steps make together, and why they were chosen."""
    steps = _steps(read_json(reply, _REPLY_BYTES))
    ids = _ids(steps, offered)
    reads = list(dict.fromkeys(path for s in steps for path in s.safe_reads()))
    gaps = [g for i in ids for g in offered[i].gaps]
    gaps += [_context(path) for path in reads[:MOST_READS]]
    return Cause("+".join(sorted(ids)), tuple(gaps)), " ".join(s.why for s in steps)


def _context(path: str) -> Gap:
    detail = "the advisor asked to read this first"
    return Gap("context", "read-first", path, "", 2, detail)


@dataclass(frozen=True, slots=True)
class _Step:
    """One step the model chose: the causes it clears, why, and what to read."""

    causes: list[str]
    why: str
    read: list[str]

    def safe_reads(self) -> list[str]:
        """Return the names to read that are plain relative paths."""
        return [r for r in self.read if _SAFE_READ.match(r) and ".." not in r]


def _steps(data: object) -> list[_Step]:
    if not is_table(data) or set(data) != {"steps"}:
        raise ModelError("bad_reply")
    raw = data["steps"]
    if not is_list(raw) or not 1 <= len(raw) <= MOST_STEPS:
        raise ModelError("bad_reply")
    return [_step(item) for item in raw]


def _step(raw: object) -> _Step:
    """Return ``raw`` as a step, or raise when its keys or types are not a step's."""
    if not is_table(raw) or set(raw) != {"causes", "why", "read"}:
        raise ModelError("bad_reply")
    why, causes, read = raw["why"], _strings(raw["causes"], 1), _strings(raw["read"], 0)
    if not isinstance(why, str) or causes is None or read is None:
        raise ModelError("bad_reply")
    return _Step(causes, why, read)


def _ids(steps: list[_Step], offered: Mapping[str, Cause]) -> list[str]:
    """Return the cause ids the steps name, first seen first; refuse an unoffered id."""
    ids: list[str] = []
    for step in steps:
        for cause_id in step.causes:
            if cause_id not in offered:
                raise ModelError("bad_reply")
            if cause_id not in ids:
                ids.append(cause_id)
    return ids


def _strings(value: object, least: int) -> list[str] | None:
    """Return ``value`` as a list of at least ``least`` strings, else None."""
    strings = as_strings(value)
    return strings if strings is not None and len(strings) >= least else None
