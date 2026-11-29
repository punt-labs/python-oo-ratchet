"""The failure of one call to a language model."""

from __future__ import annotations

from typing import Self


class ModelError(Exception):
    """A model call failed; it carries a status and a short reason, never a body.

    The reason is a fixed token such as ``timeout`` or ``rate_limit_error``.
    It never holds the prompt, the reply or a key.
    """

    _status: int | None
    _reason: str

    def __new__(cls, reason: str, status: int | None = None) -> Self:
        self = super().__new__(cls, reason, status)
        self._status = status
        self._reason = reason
        return self

    def __str__(self) -> str:
        if self._status is None:
            return self._reason
        return f"{self._reason} (status {self._status})"

    @property
    def status(self) -> int | None:
        """Return the HTTP status, or None when the call never got one."""
        return self._status

    @property
    def reason(self) -> str:
        """Return the short reason token."""
        return self._reason
