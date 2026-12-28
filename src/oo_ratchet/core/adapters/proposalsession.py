"""One ``goal propose`` run's model, planner and plan loop, built from the settings."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.application.modelplanner import ModelPlanner
from oo_ratchet.core.application.proposals import Proposals
from oo_ratchet.core.application.smellreview import SmellReview
from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.plans import PlanRefusedError

from .openaitext import OpenAiSettings, OpenAiText
from .scannedfiles import ScannedFiles
from .sourcefiles import RootedSourceFiles

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.core.application.proposals import Proposal
    from oo_ratchet.core.domain.causes import Cause
    from oo_ratchet.core.domain.llmspec import LlmSpec
    from oo_ratchet.core.domain.planlimits import PlanLimits


def _without_timeout(request: Mapping[str, Any]) -> dict[str, Any]:
    """Return ``request`` as sent: ``timeout`` is an SDK option, not a body field."""
    return {k: v for k, v in request.items() if k != "timeout"}


class ProposalRefusedError(Exception):
    """The request cannot be made: no consent, an oversize prompt, a bad setup."""


class ProposalSession:
    """Asks a model for the plan to fix one cause, or shows what it would send.

    Two consents are needed before anything is built: the advisor is enabled
    and the key variable the settings name is set. Both are checked first, and
    no socket is opened until a plan is asked for.
    """

    _llm: LlmSpec
    _modules: Mapping[str, Sequence[str]]
    _rings: Mapping[str, str]
    _root: Path

    def __new__(
        cls,
        llm: LlmSpec,
        modules: Mapping[str, Sequence[str]],
        rings: Mapping[str, str],
        root: Path,
    ) -> Self:
        """Bind the advisor settings and what ``built`` reads to plan.

        ``llm`` gives the consent, limits and model settings. ``modules`` and
        ``rings`` go to the planner, and ``root`` is where its source files are
        read.
        """
        self = super().__new__(cls)
        self._llm = llm
        self._modules = modules
        self._rings = rings
        self._root = root
        return self

    def permit(self) -> None:
        """Raise ProposalRefusedError unless the advisor may run."""
        if not self._llm.enabled:
            msg = (
                "the advisor is disabled: enabled = false in [tool.oo-ratchet.goal.llm]"
            )
            raise ProposalRefusedError(msg)
        name = self._llm.api_key_env
        if not os.environ.get(name, "").strip():
            msg = f"{name} is not set: the advisor sends nothing without it"
            raise ProposalRefusedError(msg)

    def preview(self, cause: Cause, advice: str) -> tuple[int, dict[str, Any]]:
        """Return the prompt size and the request body that would be sent; send nothing.

        ``timeout`` is an option of the SDK call, not a field of the body, so it
        is not shown.
        """
        planner, model = self.built()
        try:
            prompt = planner.prompt(cause, advice)
            self.within(prompt.size)
            request = model.request(prompt.text)
        except (ModelError, PlanRefusedError) as exc:
            raise ProposalRefusedError(str(exc)) from exc
        return prompt.size, _without_timeout(request)

    def body(self, prompt: str) -> dict[str, Any]:
        """Return the request body that would carry ``prompt``; send nothing."""
        model = self.built()[1]
        try:
            return _without_timeout(model.request(prompt))
        except ModelError as exc:
            raise ProposalRefusedError(str(exc)) from exc

    def reviewer(self) -> SmellReview:
        """Return the smell review that asks the model, under the same limits."""
        return SmellReview(
            self.built()[1],
            self._llm.max_prompt_bytes,
            self._llm.max_reply_bytes,
            self._llm.limits().attempts,
        )

    def ask(self, cause: Cause, advice: str, sink: ProposalSink | None) -> Proposal:
        """Return the proposal for ``cause``; ``sink`` is told how it ended."""
        planner, _ = self.built()
        try:
            return Proposals(planner, self._llm.limits(), sink).run(cause, advice)
        except (ModelError, PlanRefusedError) as exc:
            raise ProposalRefusedError(str(exc)) from exc

    def prompt_limit(self) -> int:
        """Return the most bytes a prompt may hold."""
        return self._llm.max_prompt_bytes

    def limits(self) -> PlanLimits:
        """Return what a plan may hold under the settings."""
        return self._llm.limits()

    def within(self, size: int) -> None:
        """Raise ProposalRefusedError when a prompt of ``size`` bytes is too big."""
        limit = self._llm.max_prompt_bytes
        if size > limit:
            msg = f"prompt is {size} bytes, over the limit of {limit}"
            raise ProposalRefusedError(msg)

    def built(self) -> tuple[ModelPlanner, OpenAiText]:
        """Return the planner and the model it calls.

        Raises:
            ProposalRefusedError: the model settings are refused.
        """
        try:
            model = OpenAiText(
                OpenAiSettings(**self._llm.model_settings(), json_output=True)
            )
        except ModelError as exc:
            raise ProposalRefusedError(str(exc)) from exc
        files = ScannedFiles(
            RootedSourceFiles(self._root, self._llm.exclude), self._modules
        )
        planner = ModelPlanner(
            model,
            files,
            self._llm.max_prompt_bytes,
            self._rings,
            self._llm.max_reply_bytes,
        )
        return planner, model
