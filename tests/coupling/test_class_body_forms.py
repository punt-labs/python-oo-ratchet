"""What a class body binds, and what a module exposes, as the scores see them."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.metrics import module_coupling_metrics
from oo_ratchet.coupling.packagemodules import PackageModules


def _score(source: str) -> dict[str, float | int]:
    modules = PackageModules(frozenset({"mod"}), "pkg", flat=False)
    return module_coupling_metrics(ast.parse(source), ImportResolver("mod", modules))


@pytest.mark.parametrize(
    ("body", "is_field"),
    [
        ("x = 1", True),
        ("x: int = 1", True),
        ("x: int", False),
        ("x = 1; del x", False),
        ("__slots__ = ('x',)", True),
        ("__slots__ = ['x']", True),
        ("__slots__ = {'x': 'doc'}", True),
        ("__slots__ = 'x'", True),
        ("__slots__ = ('x',); __slots__ = ('y',)", False),
        ("__slots__ = ('x',); del __slots__", False),
        ("x = run", False),
        ("x = 1; x = run", False),
        ("x = run; x = 1", True),
        ("y = run; x = y", False),
        ("x = other", True),
        ("x = Base.run", False),
        ("x = Other.run", True),
        ("x = property(other)", False),
        ("x = functools.partialmethod(other)", False),
        ("x = wrap(run)", False),
        ("x = wrap(other)", True),
        ("x = wrap(size=1)(run)", False),
        ("x = wrap(run)(size=1)", False),
        ("x = partial(run)", True),
        ("x = functools.partial(run)", True),
        ("x = partial(run)(run)", False),
    ],
)
def test_a_called_name_is_shared_state_only_when_it_is_data(
    body: str, *, is_field: bool
) -> None:
    source = (
        "class A(Base):\n"
        "    def run(self): return 1\n"
        f"    {body}\n"
        "    def a(self): return self.x()\n"
        "    def b(self): return self.x()\n"
    )
    assert _score(source)["max_lcom"] == (0.667 if is_field else 1.0)


@pytest.mark.parametrize(
    ("store", "is_field"),
    [
        ("self.x = 1", True),
        ("self.x: int = 1", True),
        ("self.x: int", False),
        ("other.x = 1", False),
        ("def g(): self.x = 1", True),
        ("def g(self): self.x = 1", False),
    ],
)
def test_a_method_stores_a_field_on_its_own_self(store: str, *, is_field: bool) -> None:
    source = (
        "class A:\n"
        "    @classmethod\n"
        f"    def make(cls, self):\n        {store}\n"
        "    def a(self): return self.x()\n"
        "    def b(self): return self.x()\n"
    )
    assert _score(source)["max_lcom"] == (0.0 if is_field else 1.0)


@pytest.mark.parametrize(
    ("source", "count"),
    [
        ("__all__ = ['a', '_b']\nc = 1", 2),
        ("__all__ = ('a',)\nc = d = 1", 1),
        ("x = __all__ = ['a']", 1),
        ("__all__ = names()\nc = 1", 1),
        ("__all__: list[str] = ['a']\nc = d = 1", 2),
        ("a = _b = c = 1", 2),
        ("a, b = 1, 2", 0),
        ("a.b = 1", 0),
        ("a: int = 1", 0),
        ("def f(): ...\nasync def g(): ...\nclass C: ...\ndef _h(): ...", 3),
        ("a = 1\na = 2", 2),
    ],
)
def test_public_names_counts_what_the_module_exposes(source: str, count: int) -> None:
    assert _score(source)["public_names"] == count


@pytest.mark.parametrize(
    ("declared", "exempt"),
    [
        ("__slots__ = ()", True),
        ("other = __slots__ = ()", True),
        ("__slots__ = []", False),
        ("__slots__ = ('x',)", False),
        ("slots = ()", False),
    ],
)
def test_only_an_empty_slots_tuple_marks_a_stateless_value(
    declared: str, *, exempt: bool
) -> None:
    source = (
        f"class A:\n    {declared}\n"
        "    def a(self): return 1\n"
        "    def b(self): return 2\n"
    )
    assert _score(source)["max_lcom"] == (0.0 if exempt else 1.0)
