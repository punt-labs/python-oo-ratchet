"""Which names of a method are the instance, as the gates' answers show it."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.core.domain.state import StateProbe
from oo_ratchet.coupling.metrics import _ClassState, _lcom_values

_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _class(source: str) -> ast.ClassDef:
    node = ast.parse(source).body[0]
    assert isinstance(node, ast.ClassDef)
    return node


def _stores(source: str) -> tuple[bool, bool, bool]:
    """Return what the coupling exemption and the design probe say is stored.

    A private attribute, any attribute, and any write the probe sees.
    """
    node = _class(source)
    methods = tuple(item for item in node.body if isinstance(item, _DEFS))
    state = _ClassState(node)
    return (
        not state.stores_none(),
        not state.stores_nothing(),
        StateProbe.writes_any(methods, node.name),
    )


_STORED = (True, True, True)
_UNSTORED = (False, False, False)

_IN_NEW = {
    "a local of another name": """
class A:
    def __new__(cls, x):
        error = super().__new__(cls, x)
        error._x = x
        return error
""",
    "a receiver not named self": """
class A:
    def f(this): this._x = 1
""",
    "a second allocation": """
class A:
    def __new__(cls, x):
        if x:
            one = super().__new__(cls)
            return one
        two = super().__new__(cls)
        two._x = x
        return two
""",
    "a computed subclass": """
class A:
    def __new__(cls, x):
        kind = cls._kind(x)
        made = object.__new__(kind)
        made._x = x
        return made
""",
}

_IN_FACTORIES = {
    # The five shapes of factory that were already counted.
    "cls called, named self": """
class A:
    __slots__ = ("_x",)
    @classmethod
    def of(cls, x):
        self = cls(f"{x}")
        self._x = x
        return self
""",
    "super().__new__, named self": """
class A:
    @classmethod
    def open(cls, x):
        if not x:
            return None
        self = super().__new__(cls)
        self._x = x
        return self
""",
    "object.__new__, named self": """
class A:
    @classmethod
    def create(cls, x):
        self = object.__new__(cls)
        self._x = x
        return self
""",
    "an async factory": """
class A:
    @classmethod
    async def begin(cls, x):
        self = super().__new__(cls)
        self._x = await x
        return self
""",
    "a self built by a helper": """
class A:
    @classmethod
    def of(cls, x):
        self = cls._built(x)
        self._x = x
        return self
""",
    # Shapes no reading counted.
    "cls called, another name": """
class A:
    @classmethod
    def of(cls, x):
        client = cls(x)
        client._x = x
        return client
""",
    "cls.__new__, another name": """
class A:
    @classmethod
    def of(cls, x):
        term = cls.__new__(cls)
        term._x = x
        return term
""",
    "a later allocation": """
class A:
    @classmethod
    def of(cls, x):
        if x:
            plain = cls()
            return plain
        full = cls()
        full._x = x
        return full
""",
    "one branch of a conditional": """
class A:
    @classmethod
    def of(cls, x):
        made = cls() if x else None
        made._x = x
        return made
""",
    "an operand of or": """
class A:
    @classmethod
    def of(cls, x):
        made = x or cls()
        made._x = x
        return made
""",
    "through a cast": """
class A:
    @classmethod
    def of(cls, x):
        made = cast("A", super().__new__(cls))
        made._x = x
        return made
""",
}

_NOT_THE_INSTANCE = {
    "a nested def with its own self": """
class A:
    def f(self):
        def helper(self): self._x = 1
        return helper
""",
    "a nested lambda with its own self": """
class A:
    def f(self):
        return lambda self: setattr(self, "_x", 1)
""",
    "super().__setattr__ in a nested def with its own self": """
class A:
    def f(self):
        def helper(self): super().__setattr__("_x", 1)
        return helper
""",
    "a helper of another class built in __new__": """
class A:
    def __new__(cls):
        helper = object.__new__(Helper)
        helper._x = 1
        return super().__new__(cls)
""",
    "a class attribute read in a factory": """
class A:
    @classmethod
    def of(cls):
        registry = cls._registry
        registry._x = 1
        return registry
""",
    "another object": """
class A:
    def f(self, other): other._x = 1
""",
}


@pytest.mark.parametrize("source", _IN_NEW.values(), ids=_IN_NEW)
def test_a_store_on_the_instance_counts_whatever_it_is_called(source: str) -> None:
    assert _stores(source) == _STORED


@pytest.mark.parametrize("source", _IN_FACTORIES.values(), ids=_IN_FACTORIES)
def test_a_store_on_what_a_classmethod_builds_counts(source: str) -> None:
    assert _stores(source) == _STORED


@pytest.mark.parametrize("source", _NOT_THE_INSTANCE.values(), ids=_NOT_THE_INSTANCE)
def test_a_store_on_anything_else_does_not(source: str) -> None:
    assert _stores(source) == _UNSTORED


_HANDED_TO_A_STATIC_METHOD = {
    "the first parameter": """
class A:
    def __new__(cls, x):
        self = super().__new__(cls)
        cls._fill(self, x)
        return self
    @staticmethod
    def _fill(self, x):
        self._x = x
        self._y = x
""",
    "a later parameter": """
class A:
    @staticmethod
    def _fill(x, self): self._x = x
""",
}


@pytest.mark.parametrize(
    "source", _HANDED_TO_A_STATIC_METHOD.values(), ids=_HANDED_TO_A_STATIC_METHOD
)
def test_a_static_methods_self_parameter_is_the_instance(source: str) -> None:
    assert _stores(source) == _STORED


def test_a_lambda_of_the_class_body_still_stores_on_its_instance() -> None:
    node = _class("class A:\n    f = property(lambda self: setattr(self, '_x', 1))\n")

    assert not _ClassState(node).stores_none()


_SCORES = {
    "a nested def's own self is no use of the field": (
        """
class A:
    def a(self): return self.v
    def b(self):
        def h(self): return self.v
        return h
""",
        [1.0],
    ),
    "a closure's self is one": (
        """
class A:
    def a(self): return self.v
    def b(self): return lambda: self.v
""",
        [0.0],
    ),
    "a receiver not named self": (
        """
class A:
    def a(this): return this.v
    def b(this): return this.v
""",
        [0.0],
    ),
    "a callable a factory stored is a field": (
        """
class A:
    @classmethod
    def of(cls, run):
        made = cls()
        made._run = run
        return made
    def a(self): return self._run()
    def b(self): return self._run()
""",
        [0.0],
    ),
}


@pytest.mark.parametrize(("source", "scores"), _SCORES.values(), ids=_SCORES)
def test_cohesion_reads_the_fields_of_the_instance(
    source: str, scores: list[float]
) -> None:
    assert _lcom_values(ast.parse(source), "dataclass") == scores
