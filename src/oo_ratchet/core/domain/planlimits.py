"""What a plan may hold, and the refusal when it holds more."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .plans import Plan


@dataclass(eq=False)
class PlanRejectedError(Exception):
    """A plan the advisor refuses: ``outcome`` says which kind, ``reason`` why.

    ``outcome`` is ``rejected-path`` (a path that is not a plain path inside the
    repository) or ``rejected-reply`` (a reply that breaks a limit). The reason
    is a fixed token; it never holds a path or any text from the reply.
    """

    outcome: str
    reason: str

    def __str__(self) -> str:
        return self.reason


_CONTROL = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})


def has_control(*texts: str) -> bool:
    """Return whether a text holds a control, format, surrogate or break character.

    A model reply is untrusted: such a character can move the cursor, set a
    terminal title, forge an output line or reorder text with bidi marks.
    """
    return any(unicodedata.category(c) in _CONTROL for text in texts for c in text)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _outside(path: str) -> bool:
    """Return whether ``path`` is not a plain relative path inside the repository."""
    parts = path.split("/")
    return (
        "\x00" in path
        or "\\" in path
        or "" in parts
        or ".." in parts
        or "." in parts
        or ":" in parts[0]
    )


@dataclass(frozen=True, slots=True)
class PlanLimits:
    """What a plan may hold: at most ``max_steps`` steps, each on a path in the repo.

    ``attempts`` is how many calls one cause gets, retrying only an
    unparseable reply.
    """

    max_steps: int = 12
    attempts: int = 2

    def __post_init__(self) -> None:
        for name in ("max_steps", "attempts"):
            if getattr(self, name) < 1:
                msg = f"{name} must be at least 1"
                raise ValueError(msg)

    def check(self, plan: Plan) -> None:
        """Raise PlanRejectedError unless ``plan`` is within the limits."""
        self._summary(plan)
        self._steps(plan)

    def _summary(self, plan: Plan) -> None:
        self._clean(plan.summary)

    def _steps(self, plan: Plan) -> None:
        if not plan.steps:
            raise PlanRejectedError("rejected-reply", "no-steps")
        if len(plan.steps) > self.max_steps:
            raise PlanRejectedError("rejected-reply", "too-many-steps")
        seen: set[str] = set()
        for step in plan.steps:
            self._clean(step.file, step.change, step.why)
            if not (step.file.strip() and step.change.strip() and step.why.strip()):
                raise PlanRejectedError("rejected-reply", "empty-step")
            self._check_path(step.file)
            key = f"{_bare(_fold(step.file))}\0{_fold(step.change)}"
            if key in seen:
                raise PlanRejectedError("rejected-reply", "duplicate-step")
            seen.add(key)

    @staticmethod
    def _clean(*texts: str) -> None:
        """Refuse control, format, surrogate and line-break characters."""
        if has_control(*texts):
            raise PlanRejectedError("rejected-reply", "control-character")

    @staticmethod
    def _check_path(path: str) -> None:
        if _outside(path):
            raise PlanRejectedError("rejected-path", "outside-repo")


def _bare(name: str) -> str:
    """Return ``name`` as Windows resolves it: trailing dots and spaces dropped."""
    return "/".join(part.rstrip(". ") for part in name.split("/"))
