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
        "delete_user",
        "updateNames",
        "HTTPAddRoute",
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


@pytest.mark.parametrize(
    "body",
    [
        "item = todo.pop()\n    return item",
        "item = todo.pop('a')\n    print(item)\n    return item",
        "item: str = todo.pop()\n    return item",
        "if (item := todo.pop()):\n        return item",
        "key, value = todo.popitem()\n    return key",
        "item = todo.pop() if todo else None\n    return item",
        "item = todo.pop()\n    yield item",
        "return todo.pop() if todo else None",
        "return todo.pop() or ''",
        "return (item := todo.pop())",
        "return [todo.pop('a'), todo.pop('b')]",
    ],
)
def test_a_taken_entry_handed_back_however_it_is_written(
    tmp_path: Path, body: str
) -> None:
    source = f"def take(todo: dict[str, str]):\n    {body}\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    "body",
    [
        "return Loan(todo.pop('days'))",
        "item = todo.pop('days')\n    return Loan(item)",
        "item = todo.pop('days')\n    return item.lower()",
    ],
)
def test_a_call_around_a_taken_entry_is_not_handing_it_back(
    tmp_path: Path, body: str
) -> None:
    source = f"def take(todo: dict[str, str]):\n    {body}\n"
    assert list(found(tmp_path, source)) == ["take.todo"]


@pytest.mark.parametrize(
    "handed",
    [
        "return names if names else None",
        "return names or []",
        "return [names]",
        "yield names",
        "yield from names",
    ],
)
def test_the_collection_handed_back_however_it_is_written(
    tmp_path: Path, handed: str
) -> None:
    source = f"def less(names: list[str]):\n    names.remove('a')\n    {handed}\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    ("annotation", "body"),
    [
        ("deque[str]", "names.popleft()\n    names.extendleft(['b'])"),
        ("deque[str]", "names.popleft()\n    names.appendleft('b')"),
        ("dict[str, str]", "names.pop('a')\n    names.setdefault('b', 'c')"),
    ],
)
def test_adding_to_the_collection_is_building_it(
    tmp_path: Path, annotation: str, body: str
) -> None:
    source = f"def less(names: {annotation}):\n    {body}\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    "store",
    ["names[len(names):] = ['b']", "names[:0] = ['b']", "names[1:2] = ['b']"],
)
def test_a_store_into_a_slice_is_adding(tmp_path: Path, store: str) -> None:
    source = f"def less(names: list[str]):\n    names.remove('a')\n    {store}\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    "body",
    [
        "old = env.pop('A')\n    print()\n    env['A'] = old",
        "old = env.pop('A', None)\n    env['A'] = old",
        "del env['A']\n    env['A'] = '1'",
        "env.pop('A'); env['A'] = '1'",
        "env['A'] = env.pop('A').strip()",
        (
            "old = env.pop('A')\n    try:\n        print()\n    finally:\n"
            "        env['A'] = old"
        ),
    ],
)
def test_an_entry_stored_back_under_the_key_it_was_removed_from(
    tmp_path: Path, body: str
) -> None:
    source = f"def less(env: dict[str, str]):\n    {body}\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ("env.pop('A')\n    env['B'] = '1'", "removes an entry of env"),
        ("env['A'] = '1'\n    env.pop('A')", "overwrites an entry of env"),
        (
            "env.pop('A')\n    env['A'] = '1'\n    env.pop('B')",
            "removes an entry of env",
        ),
        ("env.pop(key)\n    env['A'] = '1'", "removes an entry of env"),
    ],
)
def test_only_the_entry_stored_back_is_left_alone(
    tmp_path: Path, body: str, detail: str
) -> None:
    source = f"def less(env: dict[str, str], key: str):\n    {body}\n"
    assert found(tmp_path, source) == {"less.env": detail}


def test_a_bare_annotation_is_not_a_store(tmp_path: Path) -> None:
    source = "def less(names: dict[str, int]):\n    names['a']: int\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    "annotation",
    ["type[dict[str, str]]", "Type[dict]", "type[dict] | None", "'type[dict]'"],
)
def test_a_class_object_is_not_a_collection(tmp_path: Path, annotation: str) -> None:
    source = f"def less(names: {annotation}):\n    names.pop('a')\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    ("imports", "annotation"),
    [
        ("from prometheus_client import Counter", "Counter"),
        ("from .queues import deque", "deque[str]"),
        ("import prometheus_client as metrics", "metrics.Counter"),
    ],
)
def test_a_collection_name_imported_from_elsewhere_is_not_one(
    tmp_path: Path, imports: str, annotation: str
) -> None:
    source = f"{imports}\n\ndef less(hits: {annotation}):\n    hits.remove('a')\n"
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    ("imports", "annotation"),
    [
        ("from collections import Counter", "Counter"),
        ("from collections import deque", "deque[str]"),
        ("from collections import defaultdict", "defaultdict[str, int]"),
        ("from collections import OrderedDict", "OrderedDict[str, int]"),
        ("from collections.abc import MutableMapping", "MutableMapping[str, str]"),
        ("from collections.abc import MutableSequence", "MutableSequence[str]"),
        ("from typing import MutableSet", "MutableSet[str]"),
        ("import collections.abc", "collections.abc.MutableSet[str]"),
        ("import typing as t", "t.Dict[str, int]"),
    ],
)
def test_each_collection_from_the_standard_library(
    tmp_path: Path, imports: str, annotation: str
) -> None:
    source = f"{imports}\n\ndef less(names: {annotation}):\n    names.remove('a')\n"
    assert list(found(tmp_path, source)) == ["less.names"]


@pytest.mark.parametrize("method", ["popitem", "popleft"])
def test_each_way_of_taking_an_entry_is_a_removal(tmp_path: Path, method: str) -> None:
    source = f"def less(names: dict[str, int]):\n    names.{method}()\n"
    assert found(tmp_path, source) == {"less.names": "removes an entry of names"}


@pytest.mark.parametrize(
    ("first", "second", "detail"),
    [
        ("env.pop('A')", "env['B'] = '1'", "removes an entry of env"),
        ("env['B'] = '1'", "env.pop('A')", "overwrites an entry of env"),
    ],
)
def test_of_two_changes_on_one_line_the_first_is_reported(
    tmp_path: Path, first: str, second: str, detail: str
) -> None:
    source = f"def less(env: dict[str, str]):\n    {first}; {second}\n"
    assert found(tmp_path, source) == {"less.env": detail}


def test_a_method_of_a_builder_is_left_alone(tmp_path: Path) -> None:
    source = (
        "class TermsBuilder:\n    def build(self, terms: dict[str, int]):\n"
        "        terms.pop('a')\n"
    )
    assert found(tmp_path, source) == {}


@pytest.mark.parametrize(
    "source",
    [
        "def less(*names: list):\n    names.remove('a')\n",
        "def load_terms(terms: list[str]):\n    terms.remove('a')\n",
    ],
)
def test_star_arguments_and_a_loading_name_are_left_alone(
    tmp_path: Path, source: str
) -> None:
    assert found(tmp_path, source) == {}


# Six cases that could be reported. The rule reads syntax, not the paths the
# program can take, so it stays quiet on them (docs/DESIGN.md).


def test_a_store_before_a_removal_on_one_line_is_not_read_as_being_in_that_order(
    tmp_path: Path,
) -> None:
    source = "def less(env: dict[str, str]):\n    env['A'] = '1'; env.pop('A')\n"
    assert found(tmp_path, source) == {}


def test_a_removal_under_a_condition_is_not_read_apart_from_the_store_after_it(
    tmp_path: Path,
) -> None:
    source = (
        "def less(env: dict[str, str], old: bool):\n"
        "    if old:\n        env.pop('A')\n    env['A'] = '1'\n"
    )
    assert found(tmp_path, source) == {}


def test_an_early_return_of_the_collection_is_not_read_as_one_path_only(
    tmp_path: Path,
) -> None:
    source = (
        "def less(names: list[str], done: bool):\n"
        "    if done:\n        return names\n    names.remove('a')\n"
    )
    assert found(tmp_path, source) == {}


def test_a_change_before_the_parameter_is_rebound_is_not_read(tmp_path: Path) -> None:
    source = "def less(names: list[str]):\n    names.remove('a')\n    names = []\n"
    assert found(tmp_path, source) == {}


def test_a_collection_imported_under_another_name_is_not_read(tmp_path: Path) -> None:
    source = (
        "from typing import List as Names\n\n"
        "def less(names: Names[str]):\n    names.remove('a')\n"
    )
    assert found(tmp_path, source) == {}


def test_a_while_test_that_only_mentions_the_parameter_is_read_as_a_worklist(
    tmp_path: Path,
) -> None:
    source = (
        "def less(names: dict[str, int], key: str):\n"
        "    while key in names:\n        key += '_'\n    names.pop('a')\n"
    )
    assert found(tmp_path, source) == {}
