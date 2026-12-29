"""Forms of the instance that a review of the shared reader found."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.core.domain.shape import ClassShape
from oo_ratchet.coupling.metrics import _ClassState, _lcom_values


def _class(source: str) -> ast.ClassDef:
    node = ast.parse(source).body[0]
    assert isinstance(node, ast.ClassDef)
    return node


def _stores(source: str) -> tuple[bool, bool, bool]:
    """Return the private store, any store and the design probe's answers."""
    node = _class(source)
    state = _ClassState(node)
    return (
        not state.stores_none(),
        not state.stores_nothing(),
        ClassShape(node).has_state,
    )


_NOT_A_METHOD = {
    "an enum member's value": """
class A(Enum):
    ADD = member(lambda p: p.x + p.y)
    SUB = member(lambda p: p.x - p.y)
    def low(self): return 1
    def high(self): return 2
""",
    "a registered callback": """
class A:
    KEY = register(lambda d: d._items.append(1))
""",
}

_A_METHOD = {
    "bound to a class name": "class A:\n    f = lambda me: setattr(me, '_x', 1)\n",
    "bound with an annotation": (
        "class A:\n    f: object = lambda me: setattr(me, '_x', 1)\n"
    ),
    "passed to property": (
        "class A:\n    f = property(fset=lambda me, v: setattr(me, '_x', v))\n"
    ),
}


@pytest.mark.parametrize("source", _NOT_A_METHOD.values(), ids=_NOT_A_METHOD)
def test_a_lambda_that_is_no_method_has_no_instance(source: str) -> None:
    assert _ClassState(_class(source)).stores_none()
    assert max(_lcom_values(ast.parse(source), "dataclass"), default=0.0) == 0.0


@pytest.mark.parametrize("source", _A_METHOD.values(), ids=_A_METHOD)
def test_a_lambda_that_becomes_a_method_has_one(source: str) -> None:
    assert not _ClassState(_class(source)).stores_none()


_FACTORY = "class A:\n    @{kind}\n    def of({params}):\n{body}        return made\n"


def _factory(kind: str, built: str, params: str) -> str:
    body = f"        made = {built}\n        made._x = 1\n"
    return _FACTORY.format(kind=kind, params=params, body=body)


_OWN = ("object.__new__(A)", "A()", "A.__new__(A)")
_FOREIGN = ("object.__new__(Other)", "Other.__new__(Other)", "Other()")


@pytest.mark.parametrize("built", _OWN)
@pytest.mark.parametrize(
    ("kind", "params"), [("staticmethod", ""), ("classmethod", "cls")]
)
def test_a_factory_naming_its_class_builds_its_instance(
    built: str, kind: str, params: str
) -> None:
    assert _stores(_factory(kind, built, params)) == (True, True, True)


@pytest.mark.parametrize("built", _FOREIGN)
@pytest.mark.parametrize(
    ("kind", "params"), [("staticmethod", ""), ("classmethod", "cls")]
)
def test_a_factory_building_another_class_does_not(
    built: str, kind: str, params: str
) -> None:
    assert _stores(_factory(kind, built, params)) == (False, False, False)


_STORED = {
    "a static factory naming self": """
class A:
    @staticmethod
    def of(x):
        self = object.__new__(A)
        self._x = x
        return self
""",
    "the first name unpacked from the arguments": """
class A:
    def __init__(*args):
        self, x = args
        self._x = x
""",
    "the first of the arguments": """
class A:
    def __init__(*args):
        self = args[0]
        self._x = args[1]
""",
    "a tuple of allocations": """
class A:
    @classmethod
    def of(cls, x):
        made, other = cls(), x
        made._x = other
        return made
""",
}


@pytest.mark.parametrize("source", _STORED.values(), ids=_STORED)
def test_a_store_on_the_instance_in_another_form_counts(source: str) -> None:
    assert _stores(source) == (True, True, True)


def test_the_other_half_of_a_tuple_is_no_instance() -> None:
    source = """
class A:
    @classmethod
    def of(cls, x):
        made, other = cls(), x
        other._x = 1
        return made
"""
    assert _stores(source) == (False, False, False)


def test_a_class_body_that_binds_self_has_its_own() -> None:
    source = """
class A:
    def f(self):
        class Inner:
            self = make()
            self._x = 1
        return Inner
"""
    assert _ClassState(_class(source)).stores_none()
