"""Which classes let an instance a method holds leave the method."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.design.own_instance import handed_out

_FACTORY = "class A:\n    @classmethod\n    def of(cls, keep):\n"

_HANDED_OUT = {
    "a factory stores what it built": (
        "        made = cls()\n        keep.set(made)\n        return made\n"
    ),
    "a factory yields what it built": "        made = cls()\n        yield made\n",
    "a factory passes a self it allocated": (
        "        self = super().__new__(cls)\n        keep(self)\n        return self\n"
    ),
}

_KEPT_IN = {
    "a factory returns what it built": "        made = cls()\n        return made\n",
    "a factory returns it or another": (
        "        made = cls()\n        return keep or made\n"
    ),
    "a factory fills it and returns it": (
        "        made = cls.__new__(cls)\n        made._x = keep\n        return made\n"
    ),
    "a factory returns the first free one of many": (
        "        return next(made for n in keep if (made := cls(n)).free)\n"
    ),
    "a classmethod uses the class as a value": "        keep(cls)\n",
}


@pytest.mark.parametrize("body", _HANDED_OUT.values(), ids=_HANDED_OUT)
def test_an_instance_a_factory_built_can_be_handed_out(body: str) -> None:
    assert handed_out(ast.parse(_FACTORY + body)) == ["A"]


@pytest.mark.parametrize("body", _KEPT_IN.values(), ids=_KEPT_IN)
def test_a_factory_that_only_returns_it_hands_nothing_out(body: str) -> None:
    assert handed_out(ast.parse(_FACTORY + body)) == []
