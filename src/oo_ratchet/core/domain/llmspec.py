"""The advisor's settings: ``[tool.oo-ratchet.goal.llm]``, every key defaulted."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Self

from .parsed import as_strings, is_table
from .planlimits import DEFAULT_PROTECTED, PlanLimits

WHERE = "[tool.oo-ratchet.goal.llm]"
EFFORTS = ("low", "medium", "high")
DEFAULT_EXCLUDE = ("**/.env*", "**/*.pem", "**/*.key", "**/*secret*")
MAX_SECONDS = 3600
CEILINGS = {
    "max-prompt-bytes": 10_000_000,
    "max-reply-bytes": 67_108_864,
    "max-steps": 1000,
    "attempts": 10,
}
_VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class LlmConfigError(ValueError):
    """The ``llm`` table is wrong; the message names the key."""


def _flag(raw: object) -> bool:
    if not isinstance(raw, bool):
        msg = f"{WHERE}: enabled must be true or false, not {raw!r}"
        raise LlmConfigError(msg)
    return raw


def _text(name: str, raw: object) -> str:
    if not isinstance(raw, str) or not raw.strip():
        msg = f"{WHERE}: {name} must be a non-empty string, not {raw!r}"
        raise LlmConfigError(msg)
    return raw


def _effort(raw: object) -> str:
    if raw not in EFFORTS:
        msg = f"{WHERE}: effort must be one of {', '.join(EFFORTS)}, not {raw!r}"
        raise LlmConfigError(msg)
    return str(raw)


def _variable(raw: object) -> str:
    if not isinstance(raw, str) or not _VARIABLE.match(raw):
        msg = f"{WHERE}: api-key-env must be an environment variable name, not {raw!r}"
        raise LlmConfigError(msg)
    return raw


def _bad_seconds(raw: object) -> LlmConfigError:
    return LlmConfigError(
        f"{WHERE}: timeout-seconds must be more than 0 and at most "
        f"{MAX_SECONDS}, not {raw!r}"
    )


def _seconds(raw: object) -> float:
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise _bad_seconds(raw)
    if not 0 < raw <= MAX_SECONDS:  # false for nan and inf too
        raise _bad_seconds(raw)
    return float(raw)


def _count(name: str, raw: object) -> int:
    high = CEILINGS[name]
    if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw <= high:
        msg = f"{WHERE}: {name} must be at least 1 and at most {high}, not {raw!r}"
        raise LlmConfigError(msg)
    return raw


def _globs(name: str, raw: object, defaults: tuple[str, ...]) -> tuple[str, ...]:
    """Return ``defaults`` plus the configured globs: a setting only adds."""
    globs = as_strings(raw)
    if globs is None:
        msg = f"{WHERE}: {name} must be a list of strings, not {raw!r}"
        raise LlmConfigError(msg)
    return defaults + tuple(g for g in globs if g not in defaults)


@dataclass(frozen=True, slots=True)
class LlmSpec:
    """How the advisor may run; ``enabled = false`` forbids every model call.

    The base URL is not here on purpose: a repository file must not choose
    where the key and the source are sent (ruling R14).
    """

    enabled: bool = True
    model: str | None = None
    effort: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    timeout_seconds: float = 60.0
    max_prompt_bytes: int = 60000
    max_reply_bytes: int = 1048576
    max_steps: int = 12
    attempts: int = 2
    exclude: tuple[str, ...] = field(default=DEFAULT_EXCLUDE)
    protected: tuple[str, ...] = field(default=DEFAULT_PROTECTED)

    def limits(self) -> PlanLimits:
        """Return what a plan may hold under these settings."""
        return PlanLimits(self.max_steps, self.attempts, self.protected)

    def model_settings(self) -> dict[str, Any]:
        """Return the settings the model adapter takes, by its own field names."""
        return {
            "model": self.model,
            "effort": self.effort,
            "api_key_env": self.api_key_env,
            "timeout_seconds": self.timeout_seconds,
            "max_reply_bytes": self.max_reply_bytes,
        }

    @classmethod
    def from_table(cls, table: object) -> Self:
        """Validate a parsed ``[tool.oo-ratchet.goal.llm]`` table."""
        if not is_table(table):
            msg = f"{WHERE} must be a table, not {table!r}"
            raise LlmConfigError(msg)
        unknown = set(table) - set(_READERS)
        for name in sorted(unknown):
            msg = f"{WHERE}: unknown key {name!r}"
            raise LlmConfigError(msg)
        values: dict[str, Any] = {_FIELDS[k]: _READERS[k](v) for k, v in table.items()}
        return replace(cls(), **values)


_READERS: dict[str, Callable[[object], object]] = {
    "enabled": _flag,
    "model": lambda raw: _text("model", raw),
    "effort": _effort,
    "api-key-env": _variable,
    "timeout-seconds": _seconds,
    "max-prompt-bytes": lambda raw: _count("max-prompt-bytes", raw),
    "max-reply-bytes": lambda raw: _count("max-reply-bytes", raw),
    "max-steps": lambda raw: _count("max-steps", raw),
    "attempts": lambda raw: _count("attempts", raw),
    "exclude": lambda raw: _globs("exclude", raw, DEFAULT_EXCLUDE),
    "protected": lambda raw: _globs("protected", raw, DEFAULT_PROTECTED),
}
_FIELDS = {name: name.replace("-", "_") for name in _READERS}
