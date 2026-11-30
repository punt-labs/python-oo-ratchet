"""Reads a model reply strictly: untrusted text in, a typed value or ModelError."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.plans import Plan, PlanStep


def _refuse_constant(name: str) -> None:
    raise ValueError(name)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Return the object, refusing a repeated key (the decoder keeps the last)."""
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("repeated key")
    return found


def read_json(reply: str, max_bytes: int) -> Any:
    """Return the JSON value in ``reply``; raise ModelError when it is not.

    Fail-closed: a reply over ``max_bytes`` is ``reply_too_large``; JSON
    constants such as NaN, a repeated key and nesting too deep to parse are
    ``bad_reply``.
    """
    if len(reply.encode("utf-8", "surrogatepass")) > max_bytes:
        raise ModelError("reply_too_large")
    try:
        return json.loads(
            reply, parse_constant=_refuse_constant, object_pairs_hook=_unique
        )
    except (ValueError, RecursionError):
        raise ModelError("bad_reply") from None


def read_plan(reply: str, max_bytes: int) -> Plan:
    """Return the plan in ``reply``, a JSON object of ``steps`` and ``summary``.

    Any other shape (a missing or extra key, at the top or in a step) is
    ``bad_reply``. The limits on the plan itself are ``PlanLimits``.
    """
    return _plan(read_json(reply, max_bytes))


def _step(raw: Any) -> PlanStep:
    keys = ("file", "change", "why")
    if (
        not isinstance(raw, Mapping)
        or set(raw) != set(keys)
        or not all(isinstance(raw[k], str) for k in keys)
    ):
        raise ModelError("bad_reply")
    return PlanStep(raw["file"], raw["change"], raw["why"])


def _plan(data: Any) -> Plan:
    if not isinstance(data, dict) or set(data) != {"steps", "summary"}:
        raise ModelError("bad_reply")
    if not isinstance(data["summary"], str) or not isinstance(data["steps"], list):
        raise ModelError("bad_reply")
    return Plan(tuple(_step(s) for s in data["steps"]), data["summary"])
