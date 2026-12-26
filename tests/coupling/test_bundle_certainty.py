"""A field is read as a bundle only when its class is certain."""

from __future__ import annotations

import ast
import textwrap

import pytest

from oo_ratchet.coupling.metrics import _lcom_values

_BUNDLE = "class _B:\n    x: int\n    y: int\n"


_PRIVATE = "class _P:\n    _x: int\n    _y: int\n"


_READERS = """
    def a(self):
        return self._f.x

    def b(self):
        return self._f.y
"""


def _scores(source: str, stateless_values: str = "dataclass") -> list[float]:
    return _lcom_values(ast.parse(textwrap.dedent(source)), stateless_values)


def _writer(header: str, field: str, x: str, y: str) -> str:
    """Return a class that only writes ``x`` and ``y`` and reads ``x``."""
    return f"""{header}
    {field}

    def a(self):
        {x} = 1

    def b(self):
        {y} = 2

    def c(self):
        return {x}
"""


@pytest.mark.parametrize(
    "body",
    [
        "if v == 0:\n    pass\n" + "elif v == 1:\n    pass\n" * 300,
        "v = " + " + ".join(["v"] * 400),
        "v = v" + ".m()" * 300,
    ],
    ids=["elif branches", "operands", "chained calls"],
)
def test_a_deep_method_of_a_class_that_holds_a_bundle_is_scored(body: str) -> None:
    deep = textwrap.indent(body, " " * 8)
    source = f"{_BUNDLE}class C:\n    _f: _B\n    def m(self, v):\n{deep}\n{_READERS}"
    assert _scores(source, "any") == []
    assert _scores(source)


@pytest.mark.parametrize(
    ("header", "mode"),
    [("@dataclass\nclass C:", "dataclass"), ("class C:", "any")],
    ids=["mutable dataclass", "stateless-values any"],
)
def test_a_write_through_a_local_alias_is_a_store(header: str, mode: str) -> None:
    packed = f"""{header}
    _f: _P

    def a(self):
        b = self._f
        b._x = 1

    def b(self):
        b = self._f
        b._y = 2

    def c(self):
        return self._f._x
"""
    unpacked = _writer(header, "_x: int", "self._x", "self._y")
    assert _scores(_PRIVATE + packed, mode) == _scores(unpacked, mode) == [0.667]


@pytest.mark.parametrize("holder", ["f", "_f"], ids=["public", "private"])
@pytest.mark.parametrize(
    ("bundle", "name", "scored"),
    [(_PRIVATE, "_x", [0.667]), (_BUNDLE, "x", [])],
    ids=["private field", "public field"],
)
def test_the_bundle_field_decides_whether_a_write_is_private(
    holder: str, bundle: str, name: str, scored: list[float]
) -> None:
    other = name.replace("x", "y")
    kind = "_P" if bundle is _PRIVATE else "_B"
    packed = _writer(
        "class C:",
        f"{holder}: {kind}",
        f"self.{holder}.{name}",
        f"self.{holder}.{other}",
    )
    unpacked = _writer("class C:", f"{name}: int", f"self.{name}", f"self.{other}")
    assert _scores(bundle + packed, "any") == _scores(unpacked, "any") == scored


def test_a_bundle_field_named_like_a_mutator_hides_no_mutation() -> None:
    source = """
class _H:
    add: object
    pop: object

class C:
    _h: _H

    def a(self):
        self._h.add(1)

    def b(self):
        self._h.pop()
"""
    assert _scores(source, "any") == [1.0]


@pytest.mark.parametrize(
    "child",
    [
        "class C(Base):\n    @property\n    def _f(self):\n        return 1\n",
        "class C(Base):\n    def _f(self):\n        return 1\n",
        'class C(Base):\n    __slots__ = ("_f",)\n',
        "class C(Base):\n    if FLAG:\n        _f = 1\n",
        "class M(Base):\n    def _f(self):\n        return 1\nclass C(M):\n    pass\n",
    ],
    ids=["property", "method", "slot", "assigned in an if", "intermediate"],
)
def test_a_name_bound_below_the_base_hides_its_annotation(child: str) -> None:
    held = _BUNDLE + "class Base:\n    _f: _B\n" + child + _READERS
    plain = _BUNDLE + "class Base:\n    _f: object\n" + child + _READERS
    assert _scores(held) == _scores(plain)


@pytest.mark.parametrize(
    "ancestry",
    [
        "class L(Root):\n    pass\nclass M(Root):\n    _f: object\nclass C(L, M):\n",
        "class C(External, Root):\n",
        "class C(Root, External):\n",
        "class M(External):\n    pass\nclass C(M):\n",
        "class M(Root, External):\n    pass\nclass C(M):\n",
        "from other import Root\nclass C(Root):\n",
        "if FLAG:\n    Root = object\nclass C(Root):\n",
    ],
    ids=[
        "diamond",
        "unknown base first",
        "unknown base last",
        "unknown grandparent",
        "two grandparents",
        "base imported again",
        "base rebound in an if",
    ],
)
def test_only_a_single_line_of_module_bases_is_followed(ancestry: str) -> None:
    held = _BUNDLE + "class Root:\n    _f: _B\n" + ancestry + _READERS
    plain = _BUNDLE + "class Root:\n    _f: object\n" + ancestry + _READERS
    assert _scores(held) == _scores(plain)


_MAKE = "def make() -> _B:\n    return _B()\n"


@pytest.mark.parametrize(
    ("factory", "body"),
    [
        (_MAKE, "def make():\n        return 1\n    _f = make()"),
        (_MAKE, "make = staticmethod(lambda: Other())\n    _f = make()"),
        (_MAKE + "if FLAG:\n    make = other\n", "_f = make()"),
        (_MAKE + "def patch():\n    global make\n    make = other\n", "_f = make()"),
        (_MAKE + "for make in ():\n    pass\n", "_f = make()"),
    ],
    ids=["class def", "class assignment", "in an if", "global", "loop target"],
)
def test_a_factory_name_bound_twice_is_not_resolved(factory: str, body: str) -> None:
    source = f"{_BUNDLE}{factory}class C:\n    {body}\n{_READERS}"
    assert _scores(source) == _scores(source.replace("() -> _B:", "():"))


def test_a_quoted_annotation_that_cannot_be_encoded_is_not_read() -> None:
    source = _BUNDLE + "class C:\n    def a(self, v: '\\ud800'):\n        self._f = v\n"
    assert _scores(source + _READERS)


@pytest.mark.parametrize(
    "value",
    ["_B(SIZE, 2)", "_B(SIZE, 2) if SIZE else _B(1, SIZE)"],
    ids=["argument", "conditional"],
)
def test_a_class_name_passed_to_the_bundle_call_is_no_call_of_it(value: str) -> None:
    source = f"{_BUNDLE}class C:\n    SIZE = 10\n    _f = {value}\n{_READERS}"
    assert _scores(source) == [1.0]


def test_a_write_through_an_alias_in_an_async_method_is_a_store() -> None:
    source = f"""{_PRIVATE}
@dataclass
class C:
    _f: _P

    async def a(self):
        b = self._f
        b._x = 1

    async def b(self):
        b = self._f
        b._y = 2

    def c(self):
        return self._f._x
"""
    assert _scores(source) == [0.667]
