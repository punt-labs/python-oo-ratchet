"""Average complexity is the same for a class and for the function it wraps."""

from __future__ import annotations

import ast

from oo_ratchet.oo.metrics import module_metrics

BODY = """
    if a:
        return 1
    if b:
        return 2
    if c:
        return 3
    return 0
"""

AS_FUNCTION = "from __future__ import annotations\n\ndef pick(a, b, c):" + BODY

AS_CLASS = (
    "from __future__ import annotations\n\nclass Pick:\n"
    "    def __new__(cls, a):\n"
    "        self = super().__new__(cls)\n"
    "        self._a = a\n"
    "        return self\n\n"
    "    def pick(self, b, c):\n"
    "        a = self._a" + BODY.replace("\n    ", "\n        ")
)


def _scores(source: str) -> dict[str, float | int]:
    """Parse ``source`` and score it, as the scorer does for a file."""
    return module_metrics(source, ast.parse(source))


def _average(source: str) -> float:
    return float(_scores(source)["avg_complexity"])


def test_a_storing_constructor_does_not_lower_the_average() -> None:
    assert _average(AS_FUNCTION) == 4.0
    assert _average(AS_CLASS) == _average(AS_FUNCTION)


def test_a_branching_constructor_counts() -> None:
    source = (
        "class A:\n"
        "    def __init__(self, a):\n"
        "        self._a = a if a else 0\n"
        "    def get(self):\n"
        "        return self._a\n"
    )
    assert _average(source) == 1.5


def test_a_function_named_like_a_constructor_counts() -> None:
    """Only a method of a class is a constructor; a plain ``__init__`` counts."""
    source = "def __init__(a):\n    return a\n\ndef pick(a, b, c):" + BODY
    assert _average(source) == 2.5
