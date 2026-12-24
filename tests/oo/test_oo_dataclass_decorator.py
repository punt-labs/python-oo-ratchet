"""A dataclass is recognised however its decorator is written."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.oo.metrics import module_metrics

BODY = "class A:\n    def __init__(self) -> None:\n        self._a = 1\n"


@pytest.mark.parametrize(
    "decorator",
    [
        "@dataclass",
        "@dataclass(frozen=True)",
        "@dataclasses.dataclass",
        "@dataclasses.dataclass(frozen=True)",
    ],
)
def test_an_init_on_a_dataclass_is_not_a_violation(decorator: str) -> None:
    source = f"{decorator}\n{BODY}"
    assert module_metrics(source, ast.parse(source))["init_violations"] == 0


def test_an_init_on_a_plain_class_is_a_violation() -> None:
    source = "@other(frozen=True)\n" + BODY
    assert module_metrics(source, ast.parse(source))["init_violations"] == 1
