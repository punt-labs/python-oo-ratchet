"""The hand-out rule reads names as the shared reader does."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.design.own_instance import handed_out

_METHOD = "class A:\n    @{kind}\n    def of({params}):\n{body}"


def _handed(body: str, kind: str = "classmethod", params: str = "cls") -> list[str]:
    source = _METHOD.format(kind=kind, params=params, body=body)
    return handed_out(ast.parse(source))


def test_a_nested_functions_own_local_is_not_the_instance() -> None:
    body = (
        "        made = cls()\n"
        "        def f():\n"
        "            made = other()\n"
        "            keep(made)\n"
        "        return made\n"
    )
    assert _handed(body) == []


@pytest.mark.parametrize(
    ("body", "kind", "params"),
    [
        ("        cls._one = cls()\n", "classmethod", "cls"),
        ("        cls._all[0] = cls.__new__(cls)\n", "classmethod", "cls"),
        ("        A._one = A()\n", "staticmethod", ""),
    ],
    ids=["on the class", "in an item", "by name"],
)
def test_a_new_instance_stored_without_a_name_is_handed_out(
    body: str, kind: str, params: str
) -> None:
    assert _handed(body, kind, params) == ["A"]


def test_another_instance_an_ordinary_method_builds_is_not_its_own() -> None:
    source = "class A:\n    def grow(self):\n        self.child = A()\n"
    assert handed_out(ast.parse(source)) == []


def test_a_static_factory_returning_its_instance_hands_nothing_out() -> None:
    body = "        made = A()\n        made._x = 1\n        return made\n"
    assert _handed(body, "staticmethod", "") == []
