"""A field packed into a private bundle scores as the field on the class itself."""

from __future__ import annotations

import ast
import textwrap

import pytest

from oo_ratchet.coupling.metrics import _lcom_values

_BUNDLE = """
class _B:
    x: int
    y: int
"""


def _scores(source: str, stateless_values: str = "dataclass") -> list[float]:
    return _lcom_values(ast.parse(textwrap.dedent(source)), stateless_values)


def _class(header: str, body: str, x: str, y: str) -> str:
    """Return a class whose two more methods write through or read ``x`` and ``y``."""
    return (
        f"{header}\n"
        + textwrap.indent(textwrap.dedent(body), "    ")
        + f"""
    def a(self):
        {x} = 1

    def b(self):
        {y} = 2

    def c(self):
        return {x}
"""
    )


@pytest.mark.parametrize(
    ("header", "mode"),
    [("@dataclass\nclass C:", "dataclass"), ("class C:", "any")],
    ids=["mutable dataclass", "stateless-values any"],
)
def test_writes_through_a_bundle_only_are_stores(header: str, mode: str) -> None:
    bundle = _BUNDLE.replace("x: int", "_x: int").replace("y: int", "_y: int")
    packed = bundle + _class(header, "_b: _B\n", "self._b._x", "self._b._y")
    unpacked = _class(header, "_x: int\n_y: int\n", "self._x", "self._y")
    assert _scores(unpacked, mode)
    assert _scores(packed, mode) == _scores(unpacked, mode)


def test_writes_through_a_nested_bundle_are_stores() -> None:
    bundle = _BUNDLE.replace("x: int", "_x: int").replace("y: int", "_y: int")
    source = bundle + "class _Outer:\n    inner: _B\n"
    packed = source + _class(
        "class C:", "_b: _Outer\n", "self._b.inner._x", "self._b.inner._y"
    )
    unpacked = _class("class C:", "_x: int\n_y: int\n", "self._x", "self._y")
    assert _scores(packed, "any") == _scores(unpacked, "any")


def test_a_write_past_a_field_of_a_bundle_is_no_store() -> None:
    """``self._x.name = 1`` stores nothing on the class, packed or not."""
    packed = _BUNDLE + _class("class C:", "_b: _B\n", "self._b.x.p", "self._b.y.p")
    unpacked = _class("class C:", "_x: int\n_y: int\n", "self._x.p", "self._y.p")
    assert _scores(unpacked, "any") == []
    assert _scores(packed, "any") == []


_UNPACKED = """
class C:
    def __new__(cls, x, y):
        self = super().__new__(cls)
        self._x = x
        self._y = y
        return self

    def a(self):
        return self._x

    def b(self):
        return self._y
"""


def _holder(store: str, signature: str = "cls, c", above: str = "") -> str:
    """Return a module whose class stores ``_f`` as ``store`` and reads through it."""
    return (
        _BUNDLE
        + above
        + f"""
class C:
    def __new__({signature}):
        self = super().__new__(cls)
        {store}
        return self

    def a(self):
        return self._f.x

    def b(self):
        return self._f.y
"""
    )


def _assert_read_as_the_fields(source: str) -> None:
    assert _scores(source) == _scores(_UNPACKED) == [0.333]


def _assert_not_read(source: str) -> None:
    assert _scores(source) == [0.0]


@pytest.mark.parametrize("annotation", ["_B", '"_B"', "_B | None", "Optional[_B]"])
def test_a_parameter_annotated_with_the_bundle_holds_it(annotation: str) -> None:
    signature = f"cls, value: {annotation}"
    _assert_read_as_the_fields(_holder("self._f = value", signature))


@pytest.mark.parametrize(
    ("store", "signature"),
    [
        ("self._f = value", "cls, value"),
        ("self._f = value", "cls, value: list[_B]"),
        ("self._f = value", "cls, *value: _B"),
        ("value = c\n        self._f = value", "cls, c, value: _B"),
    ],
    ids=["unannotated", "container", "variadic", "rebound"],
)
def test_a_parameter_of_unknown_class_is_not_read(store: str, signature: str) -> None:
    _assert_not_read(_holder(store, signature))


_MAKE = "\ndef make() -> _B:\n    return _B()\n"


def test_a_factory_annotated_to_return_the_bundle_holds_it() -> None:
    _assert_read_as_the_fields(_holder("self._f = make()", above=_MAKE))


@pytest.mark.parametrize(
    ("factory", "store"),
    [
        ("\ndef make():\n    return _B()\n", "self._f = make()"),
        ("\n@wrap\ndef make() -> _B:\n    return _B()\n", "self._f = make()"),
        ("\nasync def make() -> _B:\n    return _B()\n", "self._f = make()"),
        (_MAKE + "make = dict\n", "self._f = make()"),
        (_MAKE, "make = c\n        self._f = make()"),
    ],
    ids=["unannotated", "decorated", "async", "bound twice", "local name"],
)
def test_a_factory_of_unknown_result_is_not_read(factory: str, store: str) -> None:
    _assert_not_read(_holder(store, above=factory))


def test_a_conditional_of_two_bundles_holds_them() -> None:
    _assert_read_as_the_fields(_holder("self._f = _B() if c else _B()"))


@pytest.mark.parametrize("other", ["None", "dict()", "c"])
def test_a_conditional_with_another_branch_is_not_read(other: str) -> None:
    _assert_not_read(_holder(f"self._f = _B() if c else {other}"))


@pytest.mark.parametrize(
    "store",
    [
        "self._f, self._g = _B(), 1",
        "[self._g, self._f] = [1, _B()]",
        "(self._g, (self._f, self._h)) = 1, (_B(), 2)",
    ],
    ids=["tuple", "list", "nested"],
)
def test_an_element_of_an_unpacked_assignment_holds_the_bundle(store: str) -> None:
    _assert_read_as_the_fields(_holder(store))


@pytest.mark.parametrize(
    "store",
    ["self._f, self._g = pair", "self._f, *self._g = _B(), 1, 2"],
    ids=["opaque value", "starred"],
)
def test_an_assignment_that_cannot_be_paired_is_not_read(store: str) -> None:
    _assert_not_read(_holder(store, "cls, pair"))


_READERS = """
    def a(self):
        return self._f.x

    def b(self):
        return self._f.y
"""
_TWO_FIELDS = """
class C:
    _x = 0
    _y = 0

    def a(self):
        return self._x

    def b(self):
        return self._y
"""


@pytest.mark.parametrize(
    ("value", "above"),
    [("_B()", ""), ("make()", _MAKE), ("_B() if ON else _B()", "")],
    ids=["call", "factory", "conditional"],
)
def test_a_class_body_value_holds_the_bundle(value: str, above: str) -> None:
    packed = _BUNDLE + above + f"class C:\n    _f = {value}\n" + _READERS
    assert _scores(packed) == _scores(_TWO_FIELDS) == [1.0]


_HOLDING_BASE = "class Base:\n    _f: _B\n"


@pytest.mark.parametrize(
    ("above", "header"),
    [
        (_HOLDING_BASE, "class C(Base):"),
        (_HOLDING_BASE + "class Middle(Base):\n    pass\n", "class C(Middle):"),
        (_HOLDING_BASE, "class C(Base[int], Other):"),
    ],
    ids=["base", "base of a base", "subscripted base"],
)
def test_a_field_annotated_on_a_base_holds_the_bundle(above: str, header: str) -> None:
    packed = _BUNDLE + above + header + _READERS
    assert _scores(packed) == _scores(_TWO_FIELDS) == [1.0]


@pytest.mark.parametrize(
    ("above", "header", "body"),
    [
        (_HOLDING_BASE, "class C(mod.Base):", ""),
        (_HOLDING_BASE + "Base = object\n", "class C(Base):", ""),
        (_HOLDING_BASE, "class C(Base):", "    _f: object\n"),
        ("class C1(C2):\n    pass\nclass C2(C1):\n    pass\n", "class C(C1):", ""),
    ],
    ids=["dotted base", "bound twice", "redeclared", "cycle"],
)
def test_a_base_field_of_unknown_class_is_not_read(
    above: str, header: str, body: str
) -> None:
    assert _scores(_BUNDLE + above + header + "\n" + body + _READERS) == [0.0]


def _aliasing(first: str, second: str) -> str:
    """Return a class whose two readers run ``first`` and ``second``."""
    return (
        _BUNDLE
        + f"""
class C:
    _f: _B

    def a(self):
        {first}

    def b(self):
        {second}
"""
    )


@pytest.mark.parametrize("assign", ["b = self._f", "b: _B = self._f"])
def test_a_local_alias_of_the_bundle_reads_one_field(assign: str) -> None:
    source = _aliasing(f"{assign}\n        return b.x", f"{assign}\n        return b.y")
    assert _scores(source) == _scores(_TWO_FIELDS) == [1.0]


@pytest.mark.parametrize(
    "first",
    [
        "b = self._f\n        return use(b)",
        "b = self._f\n        use(b)\n        return b.x",
        "b = self._f\n        b = other\n        return b.x",
        "b = self._f\n        return [b.x for b in self._f.x]",
        "b = self._f",
    ],
    ids=["passed on", "passed on and read", "rebound", "shadowed", "never read"],
)
def test_an_alias_that_may_be_the_whole_bundle_uses_every_field(first: str) -> None:
    assert _scores(_aliasing(first, "return self._f.y")) == [0.0]


def test_getattr_on_a_bundle_uses_every_field() -> None:
    """``getattr(self._f, "x")`` is read as the bundle handed on whole."""
    source = _aliasing('return getattr(self._f, "x")', 'return getattr(self._f, "y")')
    assert _scores(source) == [0.0]


@pytest.mark.parametrize(
    "bundle",
    [
        "class _B(object):\n    x: int\n    y: int\n",
        'class _B:\n    __slots__ = ("x", "y")\n',
        "class _B:\n    x: int\n    y: int\n    def m(self):\n        pass\n",
        "from other import _B\n",
    ],
    ids=["base", "slots only", "method", "imported"],
)
def test_a_class_that_is_no_bundle_stays_one_field(bundle: str) -> None:
    assert _scores(bundle + "class C:\n    _f: _B\n" + _READERS) == [0.0]


def test_a_public_class_stays_one_field() -> None:
    source = "class B:\n    x: int\n    y: int\nclass C:\n    _f: B\n" + _READERS
    assert _scores(source) == [0.0]


@pytest.mark.parametrize(
    ("store", "signature"),
    [
        ("_B = dict\n        self._f = _B()", "cls, c"),
        ("if c:\n            c = 1\n        self._f = _B()", "cls, c"),
    ],
    ids=["bundle name bound locally", "rebinding in an if"],
)
def test_a_contrived_rebinding_is_still_read_as_the_bundle(
    store: str, signature: str
) -> None:
    """A call spelled as the bundle's name counts, whatever a local rebinds."""
    _assert_read_as_the_fields(_holder(store, signature))


def test_a_literal_naming_a_bundle_counts_as_its_annotation() -> None:
    source = _BUNDLE + 'class C:\n    _f: Literal["_B"]\n' + _READERS
    assert _scores(source) == [1.0]


def test_the_left_base_decides_a_field_both_bases_name() -> None:
    bases = "class L:\n    _f: object\nclass R:\n    _f: _B\n"
    assert _scores(_BUNDLE + bases + "class C(L, R):" + _READERS) == [0.0]
    assert _scores(_BUNDLE + bases + "class C(R, L):" + _READERS) == [1.0]


@pytest.mark.parametrize(
    "line",
    [
        '__slots__ = tuple("ab")',
        "__hash__ = object()",
        "first, second = make_pair(), make_pair()",
    ],
    ids=["slots from a call", "dunder", "sequence"],
)
def test_a_class_body_name_the_declarations_leave_out_is_scored(line: str) -> None:
    source = f"class C:\n    {line}\n    _x = 0\n    _y = 0\n" + _READERS_OF_TWO
    assert _scores(source) == [1.0]


def test_a_sequence_in_the_class_body_holds_the_bundle() -> None:
    packed = _BUNDLE + "class C:\n    _f, _g = _B(), 1\n" + _READERS
    assert _scores(packed) == [1.0]


_READERS_OF_TWO = """
    def a(self):
        return self._x

    def b(self):
        return self._y
"""
