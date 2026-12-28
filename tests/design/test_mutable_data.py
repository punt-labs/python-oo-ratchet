"""A value a function changes for its caller, and the changes that are left alone."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.domain.findings import Rules
from tests.design_runs import design_json

if TYPE_CHECKING:
    from pathlib import Path


def found(tmp_path: Path, source: str, **others: str) -> dict[str, str]:
    """Scan ``model.py`` holding ``source``; return each finding's detail by symbol.

    ``others`` maps a further module name to its source.
    """
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(source)
    for name, text in others.items():
        (root / f"{name}.py").write_text(text)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    return {
        str(row["symbol"]): str(row["detail"])
        for row in rows
        if row["rule"] == "mutable-data"
    }


@pytest.mark.parametrize(
    ("annotation", "change", "detail"),
    [
        ("list[str]", "names.remove('a')", "removes an entry of names"),
        ("set[str]", "names.discard('a')", "removes an entry of names"),
        ("dict[str, str]", "names.pop('a')", "removes an entry of names"),
        ("dict[str, str]", "del names['a']", "removes an entry of names"),
        ("list[str]", "names.clear()", "removes an entry of names"),
        ("dict[str, str]", "names['PWD'] = '/'", "overwrites an entry of names"),
    ],
)
def test_an_entry_of_a_collection_removed_or_overwritten(
    tmp_path: Path, annotation: str, change: str, detail: str
) -> None:
    source = f"def prepare(names: {annotation}):\n    {change}\n"
    assert found(tmp_path, source) == {"prepare.names": detail}


def test_the_finding_points_at_the_first_change(tmp_path: Path) -> None:
    source = (
        "def prepare(names: list[str]):\n    print()\n"
        "    names.remove('a')\n    names.remove('b')\n"
    )
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(source)
    rows = json.loads(design_json(root))["findings"]
    assert [row["line"] for row in rows if row["rule"] == "mutable-data"] == [3]


@pytest.mark.parametrize(
    "name",
    [
        "add_to",
        "fill",
        "_update_names",
        "apply",
        "prune_old",
        "strip",
        "__call__",
    ],
)
def test_a_name_that_says_it_changes_its_argument(tmp_path: Path, name: str) -> None:
    source = f"def {name}(names: list[str]):\n    names.remove('a')\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    "source",
    [
        # Collecting into an argument: an accumulator, a registry, a cache.
        "def walk(seen: list[str]):\n    seen.append('a')\n",
        "def walk(seen: dict[str, int], key: str):\n    seen[key] = 1\n",
        "def walk(seen: set[str]):\n    seen.add('a')\n",
        # A function that also adds to it is building it.
        "def walk(seen: dict[str, int]):\n    seen.pop('a')\n    seen.update(a=1)\n",
        "def walk(seen: list[str]):\n    seen.remove('a')\n    seen += ['b']\n",
        (
            "def walk(seen: list[str]):\n    seen[:] = []\n    seen.remove('a')\n"
            "    seen.insert(0, 'b')\n"
        ),
        # A worklist is there to be emptied.
        "def walk(todo: list[str]):\n    while todo:\n        todo.pop()\n",
        # What it takes out is what it hands back.
        "def take(todo: list[str]):\n    return todo.pop()\n",
        # It hands the collection back.
        "def less(names: list[str]):\n    names.remove('a')\n    return names\n",
        # The parameter is rebound, so the change is to a copy.
        "def less(names: list[str]):\n    names = list(names)\n    names.remove('a')\n",
        # No annotation, or not a collection: the evidence is unclear.
        "def less(names):\n    names.remove('a')\n",
        "from os import environ\ndef less(names: environ):\n    names.pop('a')\n",
        "def less(names: list[str] | set[str]):\n    names.remove('a')\n",
        # A change inside a field of the parameter is not an entry of it.
        "def less(box: object):\n    box.names.remove('a')\n",
        "def less(*names: str, **more: dict[str, str]):\n    more.pop('a')\n",
    ],
)
def test_a_change_a_collection_is_passed_for(tmp_path: Path, source: str) -> None:
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    "annotation", ["list[str] | None", "Optional[list[str]]", "'list[str]'"]
)
def test_an_optional_or_quoted_collection_is_that_collection(
    tmp_path: Path, annotation: str
) -> None:
    source = f"def less(names: {annotation}):\n    names.remove('a')\n"
    assert list(found(tmp_path, source)) == ["less.names"]


def test_a_class_named_like_a_collection_is_not_one(tmp_path: Path) -> None:
    source = (
        "class Counter:\n    def pop(self):\n        pass\n\n"
        "def less(names: Counter):\n    names.pop()\n"
    )
    assert found(tmp_path, source) == {}


def test_a_field_assigned_on_a_parameter_is_not_reported(tmp_path: Path) -> None:
    """Measured right 3 times in 20 on unseen code, so the shape is not read."""
    source = (
        "class Frame:\n    active = 0\n\n"
        "def paint(frame: Frame):\n    frame.active = 1\n"
    )
    assert found(tmp_path, source) == {}


def test_a_nested_function_is_read_as_its_own(tmp_path: Path) -> None:
    source = (
        "def outer():\n    def helper(names: list[str]):\n"
        "        names.remove('a')\n    return helper\n"
    )
    assert list(found(tmp_path, source)) == ["outer.helper.names"]


def test_design_check_never_fails_on_it() -> None:
    rule = Rules.MUTABLE_DATA
    assert rule not in Rules.GATE_CAPABLE | Rules.TIER0
