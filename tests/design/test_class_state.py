"""A class whose methods change a value kept on the class is not stateless."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.design.test_stateless_layers import BAG, SINGLE, scan

MUTATORS = (
    "append",
    "add",
    "update",
    "pop",
    "clear",
    "setdefault",
    "extend",
    "remove",
    "discard",
    "insert",
)
WRITES = {
    "assigned": "cls._items = v",
    "augmented": "cls._count += 1",
    "deleted": "del cls._items",
    "assigned by name": "Box._items = v",
    "setattr": 'setattr(cls, "_items", v)',
    "setattr by name": 'setattr(Box, "_items", v)',
    "subscript store": "cls._items[v] = v",
    "subscript store by name": "Box._items[v] = v",
    "mutated by name": "Box._items.add(v)",
    "unpacked": "cls._items, other = v, v",
    **{name: f"cls._items.{name}(v)" for name in MUTATORS},
}
LAYERS = ("domain/box.py", "adapters/box.py")
USE = "def use(v):\n Box.put(v)\n return Box.get()\n"


def box(write: str) -> str:
    """Return a module whose class ``Box`` runs ``write`` in a class method."""
    return (
        "class Box:\n _items = {}\n _count = 0\n MAX = 1\n"
        " @classmethod\n def get(cls): return cls._items\n"
        f" @classmethod\n def put(cls, v):\n  {write}\n" + USE
    )


@pytest.mark.parametrize("module", LAYERS)
@pytest.mark.parametrize("write", WRITES.values(), ids=WRITES.keys())
def test_class_that_changes_its_own_value_is_not_stateless(
    tmp_path: Path, module: str, write: str
) -> None:
    found = scan(tmp_path, {module: box(write)})

    assert found == {SINGLE: set(), BAG: set()}


@pytest.mark.parametrize("module", LAYERS)
@pytest.mark.parametrize(
    "read",
    ["return cls._items.get(v)", "return cls.MAX + v", "return Box._items[v]"],
)
def test_class_that_only_reads_its_constants_is_still_reported(
    tmp_path: Path, module: str, read: str
) -> None:
    found = scan(tmp_path, {module: box(read)})

    assert found == {SINGLE: set(), BAG: {f"{module}:Box"}}


@pytest.mark.parametrize("module", LAYERS)
def test_one_method_class_that_changes_its_own_value_is_not_stateless(
    tmp_path: Path, module: str
) -> None:
    text = (
        "class Box:\n _pool = None\n"
        " @classmethod\n def install(cls, pool): cls._pool = pool\n"
        "def use(v): Box.install(v)\n"
    )

    found = scan(tmp_path, {module: text})

    assert found == {SINGLE: set(), BAG: set()}


@pytest.mark.parametrize("module", LAYERS)
def test_static_method_that_changes_the_class_by_name_counts(
    tmp_path: Path, module: str
) -> None:
    text = (
        "class Box:\n _pool = None\n"
        " @staticmethod\n def install(pool): Box._pool = pool\n"
        "def use(v): Box.install(v)\n"
    )

    found = scan(tmp_path, {module: text})

    assert found == {SINGLE: set(), BAG: set()}


@pytest.mark.parametrize("module", LAYERS)
def test_write_to_another_class_is_no_state_of_this_one(
    tmp_path: Path, module: str
) -> None:
    text = (
        "class Other:\n _pool = None\n def __init__(self): self.x = 1\n"
        "class Box:\n"
        " @staticmethod\n def install(pool): Other._pool = pool\n"
        "def use(v): Box.install(v)\n"
    )

    found = scan(tmp_path, {module: text})

    assert found == {SINGLE: {f"{module}:Box"}, BAG: set()}
