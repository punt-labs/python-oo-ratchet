"""The failure of one call to a language model."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(eq=False)
class ModelError(Exception):
    """A model call failed; it carries a status and a short reason, never a body.

    The reason is a fixed token such as ``timeout`` or ``rate_limit_error``.
    It never holds the prompt, the reply or a key.
    """

    reason: str
    status: int | None = None

    def __str__(self) -> str:
        if self.status is None:
            return self.reason
        return f"{self.reason} (status {self.status})"
