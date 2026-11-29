"""One opt-in live check of the OpenAI facts Design 8 marks unverified.

Skipped unless ``OO_RATCHET_LIVE=1`` and ``OPENAI_API_KEY`` are both set. It
makes a handful of tiny requests, prints a compact report and writes nothing.
It never prints the key, never prints a reply (only its length) and sends only
the fixed probe string below.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any

import openai
import pytest

from oo_ratchet.core.adapters.openaitext import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
    MODEL_TIERS,
    PROFILES,
    ModelProfile,
    OpenAiText,
    SdkFailure,
)

pytestmark = pytest.mark.integration

MODELS_VARIABLE = "OO_RATCHET_LIVE_MODELS"
MAX_EXTRA_MODELS = 8
_MODEL_ID = re.compile(r"^[a-z0-9.-]+$")
PROBE = 'Reply with the JSON object {"ok": true} and nothing else.'
EFFORTS = ("low", "medium", "high")

LIVE = os.environ.get("OO_RATCHET_LIVE") == "1" and bool(
    os.environ.get("OPENAI_API_KEY")
)


def _live_client(env: Mapping[str, str]) -> openai.OpenAI:
    """Build the adapter's hardened client for the checked base URL."""
    url = OpenAiText.checked_base_url(
        env.get("OO_RATCHET_LLM_BASE_URL") or DEFAULT_BASE_URL
    )
    return OpenAiText.sdk_client(env["OPENAI_API_KEY"], url, DEFAULT_TIMEOUT_SECONDS)


def _verdict(call: Callable[[], object]) -> str:
    """Run ``call``; return 'accepted' or the status and error token, never text."""
    try:
        call()
    except openai.OpenAIError as exc:
        return f"rejected[{SdkFailure.to_model_error(exc)}]"
    return "accepted"


# A reasoning model spends output tokens on hidden reasoning before it writes
# any text: a cap of 64 returned status "incomplete" and an empty reply.
PROBE_MAX_OUTPUT_TOKENS = 2048


PLAIN_PROBE = "Reply with the single word: ok"


def _create(client: Any, model: str, prompt: str = PROBE, **extra: Any) -> Any:
    return client.responses.create(
        model=model,
        input=prompt,
        store=False,
        max_output_tokens=PROBE_MAX_OUTPUT_TOKENS,
        **extra,
    )


def _answer_facts(reply: Any) -> list[str]:
    usage = getattr(reply, "usage", None)
    fields = ("input_tokens", "output_tokens", "total_tokens")
    return [
        f"output_text is str: {isinstance(reply.output_text, str)}",
        f"output_text length: {len(reply.output_text)}",
        f"has id: {bool(getattr(reply, 'id', None))}",
        f"status: {getattr(reply, 'status', None)!r}",
        "usage fields present: "
        + ",".join(f"{n}={getattr(usage, n, None) is not None}" for n in fields),
    ]


def _reply_problem(reply: Any) -> str | None:
    """Name what is wrong with the probe's reply, or None; never quotes the text."""
    text = getattr(reply, "output_text", None)
    if not isinstance(text, str) or not text:
        return "reply text is empty"
    status = getattr(reply, "status", None)
    if status not in (None, "completed"):
        return f"reply status is {status!r}, not 'completed'"
    return None


def _extra_models(raw: str | None) -> list[str]:
    """Parse ``OO_RATCHET_LIVE_MODELS``: comma-separated ids, at most 8."""
    ids = [part.strip() for part in (raw or "").split(",") if part.strip()]
    if len(ids) > MAX_EXTRA_MODELS:
        raise ValueError(f"{MODELS_VARIABLE} holds {len(ids)} ids; at most 8 allowed")
    for position, model in enumerate(ids, start=1):
        if not _MODEL_ID.match(model):
            raise ValueError(f"{MODELS_VARIABLE} id {position} is not [a-z0-9.-]+")
    return ids


def _probe_targets(extra: list[str]) -> list[tuple[str, str]]:
    """List (label, model) pairs: every tier in MODEL_TIERS, then new extras."""
    targets = [(f"tier {tier}", model) for tier, model in MODEL_TIERS.items()]
    seen = {model for _, model in targets}
    for model in extra:
        if model not in seen:
            seen.add(model)
            targets.append(("extra", model))
    return targets


@dataclass(frozen=True)
class ModelFacts:
    """One model's probe results: each is 'accepted' or 'rejected[...]'."""

    label: str
    model: str
    lookup: str
    temperature: str
    json_format: str

    def lines(self) -> list[str]:
        return [
            f"{self.label} -> {self.model}: model lookup {self.lookup}",
            f"  temperature=0: {self.temperature}",
            f"  text.format=json_object: {self.json_format}",
        ]


def _model_facts(client: Any, targets: list[tuple[str, str]]) -> list[ModelFacts]:
    json_format = {"format": {"type": "json_object"}}
    return [
        ModelFacts(
            label,
            model,
            _verdict(partial(client.models.retrieve, model)),
            _verdict(partial(_create, client, model, temperature=0.0)),
            _verdict(partial(_create, client, model, text=json_format)),
        )
        for label, model in targets
    ]


def _effort_verdicts(client: Any, model: str) -> dict[str, str]:
    return {
        effort: _verdict(partial(_create, client, model, reasoning={"effort": effort}))
        for effort in EFFORTS
    }


def _plain_problem(client: Any, model: str) -> str | None:
    """Probe the default path: no JSON mode and no JSON in the prompt."""
    try:
        reply = _create(client, model, PLAIN_PROBE)
    except openai.OpenAIError as exc:
        return f"plain-text probe: rejected[{SdkFailure.to_model_error(exc)}]"
    problem = _reply_problem(reply)
    return None if problem is None else f"plain-text probe: {problem}"


def _tier_mismatches(facts: ModelFacts) -> list[str]:
    """Name each fact that differs from PROFILES; never quotes a reply."""
    profile = ModelProfile.lookup(facts.model, PROFILES)
    who = f"{facts.label} ({facts.model})"
    found: list[str] = []
    if facts.lookup != "accepted":
        found.append(f"{who}: model lookup was {facts.lookup}")
    if (facts.json_format == "accepted") != profile.response_format:
        found.append(
            f"{who}: text.format=json_object was {facts.json_format}, "
            f"PROFILES says response_format={profile.response_format}"
        )
    if (facts.temperature == "accepted") != profile.temperature:
        found.append(
            f"{who}: temperature=0 was {facts.temperature}, "
            f"PROFILES says temperature={profile.temperature}"
        )
    return found


def _mismatches(facts: list[ModelFacts], efforts: dict[str, str]) -> list[str]:
    """List every asserted fact that failed: tiers against PROFILES, and effort."""
    found = [
        m for f in facts if f.label.startswith("tier") for m in _tier_mismatches(f)
    ]
    found += [
        f"reasoning.effort={effort} was {verdict}"
        for effort, verdict in efforts.items()
        if verdict != "accepted"
    ]
    return found


@pytest.mark.skipif(
    not LIVE,
    reason="live OpenAI check: set OO_RATCHET_LIVE=1 and OPENAI_API_KEY to run",
)
def test_live_openai_facts(capsys: pytest.CaptureFixture[str]) -> None:
    targets = _probe_targets(_extra_models(os.environ.get(MODELS_VARIABLE)))
    client = _live_client(os.environ)
    base_url = str(client.base_url)
    high = MODEL_TIERS["high"]
    report: list[str] = []
    reply: Any = None
    try:
        reply = _create(client, high)
    except openai.OpenAIError as exc:
        store = f"rejected[{SdkFailure.to_model_error(exc)}]"
    else:
        store = "accepted"
        report.extend(_answer_facts(reply))
    report.insert(0, f"store=false on {high}: {store}")
    facts = _model_facts(client, targets)
    efforts = _effort_verdicts(client, high)
    for model_facts in facts:
        report.extend(model_facts.lines())
    report.extend(
        f"reasoning.effort={effort} on {high}: {verdict}"
        for effort, verdict in efforts.items()
    )
    plain = _plain_problem(client, high)
    report.append(f"plain-text probe on {high}: {plain or 'completed with text'}")
    with capsys.disabled():
        print("\n--- live OpenAI facts (no key, no reply bodies) ---")
        print(f"base url host: {base_url.split('/')[2]}")
        print("\n".join(report))
        print("--- end ---")
    assert store == "accepted", f"store=false was not accepted: {store}"
    problem = _reply_problem(reply)
    assert problem is None, f"store=false probe: {problem}"
    wrong = _mismatches(facts, efforts)
    wrong += [] if plain is None else [plain]
    assert not wrong, "facts differ from the adapter's profiles: " + "; ".join(wrong)
