"""Test doubles for the advisor ports: a scripted model and in-memory files."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Self

from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.sourcetext import SourceFile, SourceRead


class ScriptedModel:
    """A ``TextModel`` that records each prompt and returns scripted replies."""

    _replies: list[str | ModelError]
    _prompts: list[str]

    def __new__(cls, *replies: str | ModelError) -> Self:
        self = super().__new__(cls)
        self._replies = list(replies)
        self._prompts = []
        return self

    @property
    def prompts(self) -> tuple[str, ...]:
        """Return every prompt received, in order."""
        return tuple(self._prompts)

    def complete(self, prompt: str) -> str:
        """Record ``prompt``; return the next reply or raise the next error."""
        self._prompts.append(prompt)
        reply = self._replies.pop(0)
        if isinstance(reply, ModelError):
            raise reply
        return reply


class MemoryFiles:
    """A ``SourceFiles`` over a dict; records the paths and cap it was asked for."""

    _files: Mapping[str, str]
    _asked: list[tuple[tuple[str, ...], int]]

    def __new__(cls, files: Mapping[str, str]) -> Self:
        self = super().__new__(cls)
        self._files = files
        self._asked = []
        return self

    @property
    def asked(self) -> list[tuple[tuple[str, ...], int]]:
        """Return each ``read`` call as its paths and byte cap."""
        return self._asked

    def read(self, paths: Sequence[str], max_bytes: int) -> SourceRead:
        """Return the files named in ``paths`` that exist."""
        self._asked.append((tuple(paths), max_bytes))
        found = (
            SourceFile(p, self._files[p]) for p in sorted(paths) if p in self._files
        )
        return SourceRead(tuple(found))
