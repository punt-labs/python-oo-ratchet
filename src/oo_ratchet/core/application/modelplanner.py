"""Plans one cause by asking a text model; no network code lives here."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.plans import Plan, PlanRefusedError, PlanStep

from .prompts import Prompt

if TYPE_CHECKING:
    from oo_ratchet.core.domain.causes import Cause

    from .modelports import SourceFiles, TextModel

DEFAULT_MAX_PROMPT_BYTES = 60000
DEFAULT_MAX_REPLY_BYTES = 1048576


class ModelPlanner:
    """Builds the prompt for a cause, asks a ``TextModel`` and returns its plan.

    The files are read with the room the prompt has left, so the prompt is at
    most ``max_prompt_bytes``; it is refused (before any call) only when the
    prompt without any file text is already over. A reply over
    ``max_reply_bytes`` or that is not a plan is a ModelError.
    """

    _model: TextModel
    _files: SourceFiles
    _limit: int
    _rings: Mapping[str, str]
    _max_reply: int

    def __new__(
        cls,
        model: TextModel,
        files: SourceFiles,
        max_prompt_bytes: int = DEFAULT_MAX_PROMPT_BYTES,
        rings: Mapping[str, str] | None = None,
        max_reply_bytes: int = DEFAULT_MAX_REPLY_BYTES,
    ) -> Self:
        self = super().__new__(cls)
        self._model = model
        self._files = files
        self._limit = max_prompt_bytes
        self._rings = rings or {}
        self._max_reply = max_reply_bytes
        return self

    def prompt(self, cause: Cause, advice: str) -> Prompt:
        """Return the prompt for ``cause``, its files cut to fit the limit.

        The cap is on the serialized prompt, which JSON escaping and notes make
        larger than the raw source, so the planner measures real prompts: it
        reads with the whole limit, and only if that is over it searches for the
        largest raw cap whose prompt fits. A prompt whose files are all cut to
        nothing and is still over the limit is returned as is; ``plan`` refuses it.
        """
        modules = sorted({g.module for g in cause.gaps})
        paths = [p for m in modules for p in self._paths(m)]
        full = self._read(cause, advice, paths, self._limit)
        if full.size <= self._limit:
            return full
        best = self._read(cause, advice, paths, 0)
        low, high = 0, self._limit
        while best.size <= self._limit and high - low > 1:
            mid = (low + high) // 2
            candidate = self._read(cause, advice, paths, mid)
            if candidate.size <= self._limit:
                best, low = candidate, mid
            else:
                high = mid
        return best

    def _read(
        self, cause: Cause, advice: str, paths: list[str], max_bytes: int
    ) -> Prompt:
        files = self._files.read(paths, max_bytes)
        return Prompt(cause, advice, files, self._rings)

    def plan(self, cause: Cause, advice: str) -> Plan:
        """Return the model's plan for ``cause``.

        Raises PlanRefusedError before any call when the prompt is over the
        limit, and ModelError when the call fails or the reply is not a plan.
        """
        prompt = self.prompt(cause, advice)
        if prompt.size > self._limit:
            msg = f"prompt is {prompt.size} bytes, over the limit of {self._limit}"
            raise PlanRefusedError(msg)
        reply = self._model.complete(prompt.text)
        if len(reply.encode("utf-8", "surrogatepass")) > self._max_reply:
            raise ModelError("reply_too_large")
        return self._parse(reply)

    @staticmethod
    def _paths(module: str) -> list[str]:
        """Return where a gap's module may live: a path as is, else a dotted name."""
        if "/" in module or module.endswith(".py"):
            return [module]
        base = module.replace(".", "/")
        return [f"{base}.py", f"{base}/__init__.py"]

    @classmethod
    def _parse(cls, reply: str) -> Plan:
        """Return the plan in ``reply``, a JSON object of ``steps`` and ``summary``.

        Strict and fail-closed: any other shape (a missing or extra key, at the
        top or in a step), NaN or Infinity, or nesting too deep to parse is a
        ModelError. The limits on the plan itself (step count, empty or
        duplicate steps, paths) are ``PlanLimits``.
        """
        try:
            data = json.loads(
                reply,
                parse_constant=cls._refuse_constant,
                object_pairs_hook=cls._unique,
            )
        except (ValueError, RecursionError):
            raise ModelError("bad_reply") from None
        if not isinstance(data, dict) or set(data) != {"steps", "summary"}:
            raise ModelError("bad_reply")
        if not isinstance(data["summary"], str):
            raise ModelError("bad_reply")
        steps = data["steps"]
        if not isinstance(steps, list):
            raise ModelError("bad_reply")
        return Plan(tuple(cls._step(s) for s in steps), data["summary"])

    @staticmethod
    def _refuse_constant(name: str) -> None:
        raise ValueError(name)

    @staticmethod
    def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        """Return the object, refusing a repeated key (the decoder keeps the last)."""
        found = dict(pairs)
        if len(found) != len(pairs):
            raise ValueError("repeated key")
        return found

    @staticmethod
    def _step(raw: Any) -> PlanStep:
        keys = ("file", "change", "why")
        if (
            not isinstance(raw, Mapping)
            or set(raw) != set(keys)
            or not all(isinstance(raw[k], str) for k in keys)
        ):
            raise ModelError("bad_reply")
        return PlanStep(raw["file"], raw["change"], raw["why"])
