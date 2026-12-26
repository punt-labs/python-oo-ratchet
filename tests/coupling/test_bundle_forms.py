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
    packed = _BUNDLE + _class(header, "_b: _B\n", "self._b.x", "self._b.y")
    unpacked = _class(header, "_x: int\n_y: int\n", "self._x", "self._y")
    assert _scores(unpacked, mode)
    assert _scores(packed, mode) == _scores(unpacked, mode)


def test_writes_through_a_nested_bundle_are_stores() -> None:
    source = _BUNDLE + "class _Outer:\n    inner: _B\n"
    packed = source + _class(
        "class C:", "_b: _Outer\n", "self._b.inner.x", "self._b.inner.y"
    )
    unpacked = _class("class C:", "_x: int\n_y: int\n", "self._x", "self._y")
    assert _scores(packed, "any") == _scores(unpacked, "any")


def test_a_write_past_a_field_of_a_bundle_is_no_store() -> None:
    """``self._x.name = 1`` stores nothing on the class, packed or not."""
    packed = _BUNDLE + _class("class C:", "_b: _B\n", "self._b.x.p", "self._b.y.p")
    unpacked = _class("class C:", "_x: int\n_y: int\n", "self._x.p", "self._y.p")
    assert _scores(unpacked, "any") == []
    assert _scores(packed, "any") == []
