"""What a plan may hold, and the refusal when it holds more."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from .plans import Plan


class PlanRejectedError(Exception):
    """A plan the advisor refuses: ``outcome`` says which kind, ``reason`` why.

    ``outcome`` is ``rejected-protected`` (a path the plan may not name) or
    ``rejected-reply`` (a reply that breaks a limit). The reason is a fixed
    token; it never holds a path or any text from the reply.
    """

    _outcome: str
    _reason: str

    def __new__(cls, outcome: str, reason: str) -> Self:
        self = super().__new__(cls, reason)
        self._outcome = outcome
        self._reason = reason
        return self

    @property
    def outcome(self) -> str:
        """Return ``rejected-protected`` or ``rejected-reply``."""
        return self._outcome

    @property
    def reason(self) -> str:
        """Return the fixed reason token."""
        return self._reason


#: Paths a plan may not name: the files that define the gates, and git's own.
DEFAULT_PROTECTED = (
    "pyproject.toml",
    ".oo-*",
    ".suppression-*",
    ".punt-labs/oo-ratchet/**",
    "Makefile",
    ".github/**",
    ".git/**",
)


_CONTROL = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})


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
    """What a plan may hold: at most ``max_steps`` steps, none on a protected path.

    ``attempts`` is how many calls one cause gets, retrying only an
    unparseable reply.
    """

    max_steps: int = 12
    attempts: int = 2
    protected: tuple[str, ...] = DEFAULT_PROTECTED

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
        """Refuse control, format, surrogate and line-break characters.

        The reply is untrusted: such a character can move the cursor, set a
        terminal title, forge a plan line or reorder text with bidi marks.
        """
        if any(unicodedata.category(c) in _CONTROL for text in texts for c in text):
            raise PlanRejectedError("rejected-reply", "control-character")

    def _check_path(self, path: str) -> None:
        if _outside(path):
            raise PlanRejectedError("rejected-protected", "outside-repo")
        if _protected(path, self.protected):
            raise PlanRejectedError("rejected-protected", "protected-path")


def _bare(name: str) -> str:
    """Return ``name`` as Windows resolves it: trailing dots and spaces dropped."""
    return "/".join(part.rstrip(". ") for part in name.split("/"))


def _protected(path: str, patterns: tuple[str, ...]) -> bool:
    """Return whether ``path`` falls under a pattern, as written or as resolved."""
    spellings = {_fold(path), _bare(_fold(path))}
    globs = {g for p in patterns for g in (_fold(p), _bare(_fold(p)))}
    return any(_matches(s.split("/"), g) for s in spellings for g in globs)


def _matches(parts: list[str], glob: str) -> bool:
    """Return whether the path ``parts`` is under ``glob``, at the root or deeper.

    A glob ending ``/**`` names a directory and everything below it; any other
    glob names a file by its last component.
    """
    if not glob.endswith("/**"):
        return fnmatchcase(parts[-1], glob)
    head = glob[:-3].split("/")
    return any(
        len(parts) > len(head) + i - 1 and _same(parts[i : i + len(head)], head)
        for i in range(len(parts))
    )


def _same(parts: list[str], head: list[str]) -> bool:
    return all(fnmatchcase(p, h) for p, h in zip(parts, head, strict=True))
