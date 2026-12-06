"""Plans one cause by asking a text model; no network code lives here."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.plans import Plan, PlanRefusedError

from .planreply import read_plan
from .promptcontext import PromptContext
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
    _context: PromptContext
    _max_reply: int

    def __new__(
        cls,
        model: TextModel,
        files: SourceFiles,
        max_prompt_bytes: int = DEFAULT_MAX_PROMPT_BYTES,
        context: PromptContext | None = None,
        max_reply_bytes: int = DEFAULT_MAX_REPLY_BYTES,
    ) -> Self:
        """Build a planner that asks ``model`` and reads source through ``files``.

        ``max_prompt_bytes`` and ``max_reply_bytes`` cap the serialized prompt
        and the reply. ``context`` gives the layer of each module and the path
        patterns the prompt tells the model not to name.
        """
        self = super().__new__(cls)
        self._model = model
        self._files = files
        self._limit = max_prompt_bytes
        self._context = context or PromptContext()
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
        return Prompt(
            cause, advice, files, self._context.rings, self._context.protected
        )

    def plan(self, cause: Cause, advice: str) -> Plan:
        """Return the model's plan for ``cause``.

        Raises PlanRefusedError before any call when the prompt is over the
        limit, and ModelError when the call fails or the reply is not a plan.
        """
        prompt = self.prompt(cause, advice)
        if prompt.size > self._limit:
            msg = f"prompt is {prompt.size} bytes, over the limit of {self._limit}"
            raise PlanRefusedError(msg)
        return read_plan(self._model.complete(prompt.text), self._max_reply)

    @staticmethod
    def _paths(module: str) -> list[str]:
        """Return where a gap's module may live: a path as is, else a dotted name."""
        if "/" in module or module.endswith(".py"):
            return [module]
        base = module.replace(".", "/")
        return [f"{base}.py", f"{base}/__init__.py"]
