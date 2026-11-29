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
from functools import partial
from typing import Any

import openai
import pytest

from oo_ratchet.core.adapters.openaitext import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
    MODEL_TIERS,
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
# any text: a cap of 64 returned status "incomplete" and an empty reply on gpt-5.
PROBE_MAX_OUTPUT_TOKENS = 2048


def _create(client: openai.OpenAI, model: str, **extra: Any) -> Any:
    return client.responses.create(
        model=model,
        input=PROBE,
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
    known = {model for _, model in targets}
    return targets + [("extra", m) for m in extra if m not in known]


def _tier_facts(client: openai.OpenAI, targets: list[tuple[str, str]]) -> list[str]:
    lines: list[str] = []
    json_format = {"format": {"type": "json_object"}}
    for label, model in targets:
        exists = _verdict(partial(client.models.retrieve, model))
        temperature = _verdict(partial(_create, client, model, temperature=0.0))
        fmt = _verdict(partial(_create, client, model, text=json_format))
        lines.append(f"{label} -> {model}: model lookup {exists}")
        lines.append(f"  temperature=0: {temperature}")
        lines.append(f"  text.format=json_object: {fmt}")
    return lines


def _effort_facts(client: openai.OpenAI, model: str) -> list[str]:
    return [
        f"reasoning.effort={effort} on {model}: "
        + _verdict(partial(_create, client, model, reasoning={"effort": effort}))
        for effort in EFFORTS
    ]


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
    report.extend(_tier_facts(client, targets))
    report.extend(_effort_facts(client, high))
    with capsys.disabled():
        print("\n--- live OpenAI facts (no key, no reply bodies) ---")
        print(f"base url host: {base_url.split('/')[2]}")
        print("\n".join(report))
        print("--- end ---")
    assert store == "accepted", f"store=false was not accepted: {store}"
    problem = _reply_problem(reply)
    assert problem is None, f"store=false probe: {problem}"
