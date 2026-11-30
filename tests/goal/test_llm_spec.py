"""The ``[tool.oo-ratchet.goal.llm]`` table: defaults, every key, every refusal."""

from __future__ import annotations

import pytest

from oo_ratchet.core.domain.goalspec import GoalConfigError, GoalSpec
from oo_ratchet.core.domain.llmspec import LlmConfigError, LlmSpec
from oo_ratchet.core.domain.planlimits import DEFAULT_PROTECTED


def spec(llm: object) -> LlmSpec:
    """Return the settings ``llm`` declares."""
    return LlmSpec.from_table(llm)


def test_a_goal_without_an_llm_table_has_the_defaults() -> None:
    llm = LlmSpec()
    assert llm.enabled is True
    assert llm.model is None
    assert llm.effort is None
    assert llm.api_key_env == "OPENAI_API_KEY"
    assert (llm.timeout_seconds, llm.max_prompt_bytes) == (60.0, 60000)
    assert (llm.max_reply_bytes, llm.max_steps, llm.attempts) == (1048576, 12, 2)


def test_an_empty_llm_table_is_the_defaults_and_declares_no_target() -> None:
    assert spec({}) == LlmSpec()
    with pytest.raises(GoalConfigError, match="declare at least one target"):
        GoalSpec.from_table({"llm": {}})


def test_every_key_is_read() -> None:
    llm = spec(
        {
            "enabled": False,
            "model": "medium",
            "effort": "low",
            "api-key-env": "MY_KEY",
            "timeout-seconds": 5,
            "max-prompt-bytes": 100,
            "max-reply-bytes": 200,
            "max-steps": 3,
            "attempts": 1,
            "exclude": ["**/*.cfg"],
            "protected": ["docs/**"],
        }
    )
    assert llm.enabled is False
    assert (llm.model, llm.effort, llm.api_key_env) == ("medium", "low", "MY_KEY")
    assert (llm.timeout_seconds, llm.max_prompt_bytes) == (5.0, 100)
    assert (llm.max_reply_bytes, llm.max_steps, llm.attempts) == (200, 3, 1)
    assert "**/*.cfg" in llm.exclude
    assert "**/*.pem" in llm.exclude  # configured globs add to the defaults
    assert "docs/**" in llm.protected
    assert set(DEFAULT_PROTECTED) <= set(llm.protected)


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ({"enabled": "yes"}, "enabled must be true or false"),
        ({"model": ""}, "model must be a non-empty string"),
        ({"model": 3}, "model must be a non-empty string"),
        ({"effort": "extreme"}, "effort must be one of low, medium, high"),
        ({"api-key-env": "has space"}, "api-key-env must be an environment variable"),
        ({"api-key-env": ""}, "api-key-env must be an environment variable"),
        ({"timeout-seconds": 0}, "timeout-seconds must be more than 0"),
        ({"timeout-seconds": "5"}, "timeout-seconds must be more than 0"),
        ({"timeout-seconds": True}, "timeout-seconds must be more than 0"),
        ({"max-prompt-bytes": 0}, "max-prompt-bytes must be at least 1"),
        ({"max-reply-bytes": -1}, "max-reply-bytes must be at least 1"),
        ({"max-steps": 0}, "max-steps must be at least 1"),
        ({"attempts": 1.5}, "attempts must be at least 1"),
        ({"exclude": "all"}, "exclude must be a list of strings"),
        ({"protected": [1]}, "protected must be a list of strings"),
        ({"timeout-seconds": float("nan")}, "timeout-seconds must be more than 0"),
        ({"timeout-seconds": float("inf")}, "timeout-seconds must be more than 0"),
        ({"timeout-seconds": 3601}, "timeout-seconds must be more than 0"),
        ({"max-prompt-bytes": 2**63 - 1}, "max-prompt-bytes must be at least 1"),
        ({"max-reply-bytes": 2**40}, "max-reply-bytes must be at least 1"),
        ({"max-steps": 1001}, "max-steps must be at least 1"),
        ({"attempts": 11}, "attempts must be at least 1"),
        ({"base-url": "https://x"}, "unknown key 'base-url'"),
    ],
)
def test_a_bad_key_is_refused_by_name(table: dict[str, object], message: str) -> None:
    with pytest.raises(LlmConfigError, match=message):
        spec(table)


def test_the_llm_table_must_be_a_table() -> None:
    with pytest.raises(LlmConfigError, match=r"\[tool.oo-ratchet.goal.llm\] must be"):
        spec("on")


def test_the_base_url_is_not_a_setting() -> None:
    """A repository file must not choose where the key and source go (R14)."""
    with pytest.raises(LlmConfigError, match="unknown key 'base_url'"):
        spec({"base_url": "https://evil.example"})
