"""A plan: the steps a model advises for one cause, and the refusals around it."""

from __future__ import annotations

from dataclasses import dataclass


class PlanRefusedError(Exception):
    """A request the advisor will not make: an oversize prompt or an unsafe read."""


@dataclass(frozen=True, slots=True)
class PlanStep:
    """One change the plan advises: the file, what to change and why."""

    file: str
    change: str
    why: str


@dataclass(frozen=True, slots=True)
class Plan:
    """The steps a model advised for one cause, with a one-sentence summary."""

    steps: tuple[PlanStep, ...]
    summary: str
