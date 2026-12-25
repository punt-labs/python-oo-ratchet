"""A module-level name that functions change, and the names that are left alone."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from tests.design_runs import design_json

if TYPE_CHECKING:
    from pathlib import Path


def scan(tmp_path: Path, source: str, **others: str) -> list[dict[str, object]]:
    """Scan a package of ``model.py`` holding ``source`` and each of ``others``.

    ``others`` maps a module name to its source: ``__init__`` is the package's.
    """
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(source)
    for name, text in others.items():
        (root / f"{name}.py").write_text(text)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    return rows


def changed(rows: list[dict[str, object]]) -> dict[str, str]:
    """Return the detail of each global-state finding, by symbol."""
    found = [row for row in rows if row["rule"] == "global-state"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


def test_a_name_a_function_rebinds_is_reported(tmp_path: Path) -> None:
    source = "_count = 0\n\ndef bump():\n    global _count\n    _count += 1\n"
    assert changed(scan(tmp_path, source)) == {"_count": "changed by bump"}


def test_the_finding_points_at_the_line_that_binds_the_name(tmp_path: Path) -> None:
    source = (
        "import os\n\n_count = 0\n\ndef bump():\n    global _count\n    _count = 1\n"
    )
    rows = scan(tmp_path, source)
    assert [row["line"] for row in rows if row["rule"] == "global-state"] == [3]


@pytest.mark.parametrize(
    "change",
    [
        "_seen[key] = 1",
        "_seen[key] += 1",
        "del _seen[key]",
        "_seen[key][0] = 1",
        "_seen.append(key)",
        "_seen.add(key)",
        "_seen.update(key)",
        "_seen.pop(key)",
        "_seen.clear()",
        "_seen.setdefault(key, 1)",
        "_seen.extend(key)",
        "_seen.remove(key)",
        "_seen.discard(key)",
        "_seen.insert(0, key)",
        "_seen[key].append(1)",
    ],
)
def test_a_name_a_function_changes_in_place_is_reported(
    tmp_path: Path, change: str
) -> None:
    source = f"_seen = {{}}\n\ndef note(key):\n    {change}\n"
    assert changed(scan(tmp_path, source)) == {"_seen": "changed by note"}


def test_every_function_that_changes_the_name_is_named(tmp_path: Path) -> None:
    source = (
        "_seen = []\n\n"
        "def note(key):\n    _seen.append(key)\n\n"
        "class Log:\n    def forget(self):\n        _seen.clear()\n"
    )
    assert changed(scan(tmp_path, source)) == {
        "_seen": "changed by Log.forget and note"
    }


def test_more_than_three_functions_are_counted(tmp_path: Path) -> None:
    source = "_seen = []\n\n" + "".join(
        f"def f{n}(key):\n    _seen.append(key)\n\n" for n in range(5)
    )
    assert changed(scan(tmp_path, source)) == {
        "_seen": "changed by f0, f1, f2 and 2 more"
    }


def test_a_nested_function_counts_for_the_function_around_it(tmp_path: Path) -> None:
    source = (
        "_seen = []\n\n"
        "def note(key):\n"
        "    def inner():\n"
        "        _seen.append(key)\n"
        "    return inner\n"
    )
    assert changed(scan(tmp_path, source)) == {"_seen": "changed by note"}


def test_a_name_only_a_global_statement_binds_is_reported(tmp_path: Path) -> None:
    source = "def start():\n    global _client\n    _client = object()\n"
    assert changed(scan(tmp_path, source)) == {"_client": "changed by start"}


@pytest.mark.parametrize(
    "source",
    [
        "LIMIT = 3\n\ndef over(n):\n    return n > LIMIT\n",
        "_seen = []\n_seen.append(1)\n_seen[0] = 2\n",
        "_seen = []\nfor n in range(3):\n    _seen.append(n)\n",
        "_seen = []\n\ndef note(key):\n    return [*_seen, key]\n",
        "_seen = []\n\ndef note(key):\n    global _seen\n    return _seen\n",
    ],
)
def test_a_name_no_function_changes_is_not_reported(
    tmp_path: Path, source: str
) -> None:
    assert changed(scan(tmp_path, source)) == {}


@pytest.mark.parametrize(
    "source",
    [
        "_seen = []\n\ndef note(_seen, key):\n    _seen.append(key)\n",
        "_seen = []\n\ndef note(key):\n    _seen = []\n    _seen.append(key)\n",
        "_seen = []\n\ndef note(key):\n    for _seen in key:\n        _seen.clear()\n",
        "_seen = []\n\ndef note(key):\n    return [_seen.pop() for _seen in key]\n",
    ],
)
def test_a_local_of_the_same_name_is_not_reported(tmp_path: Path, source: str) -> None:
    assert changed(scan(tmp_path, source)) == {}


@pytest.mark.parametrize(
    "source",
    [
        "__all__ = []\n\ndef export(name):\n    __all__.append(name)\n",
        "import logging\nlog = logging.getLogger()\n\ndef q():\n    log.remove()\n",
        "from typing import TypeVar\nT = TypeVar('T')\n\ndef odd():\n    T.update()\n",
        "import re\nWORD = re.compile('x')\n\ndef odd():\n    WORD.clear()\n",
    ],
)
def test_a_name_that_is_no_data_is_not_reported(tmp_path: Path, source: str) -> None:
    assert changed(scan(tmp_path, source)) == {}


def test_a_name_another_module_binds_is_not_reported(tmp_path: Path) -> None:
    source = "from pkg.store import seen\n\ndef note(key):\n    seen.append(key)\n"
    assert changed(scan(tmp_path, source, store="seen = []\n")) == {}


def test_an_attribute_of_another_object_is_not_reported(tmp_path: Path) -> None:
    source = (
        "import os\n_box = object()\n\n"
        "def note(key):\n    os.environ.update(key)\n    _box.items.append(key)\n"
    )
    assert changed(scan(tmp_path, source)) == {}


def test_a_class_attribute_its_methods_change_is_not_reported(tmp_path: Path) -> None:
    source = (
        "class Seen:\n"
        "    _all = []\n"
        "    @classmethod\n"
        "    def note(cls, key):\n"
        "        cls._all.append(key)\n"
    )
    assert changed(scan(tmp_path, source)) == {}


LAZY = (
    "_client = None\n\n"
    "def client():\n"
    "    global _client\n"
    "    if _client is None:\n"
    "        _client = object()\n"
    "    return _client\n"
)
CACHE = (
    "_seen = {}\n\n"
    "def get(key):\n"
    "    if key not in _seen:\n"
    "        _seen[key] = key\n"
    "    return _seen[key]\n"
)
GUARDED = (
    "_seen = {}\n\n"
    "def get(key):\n"
    "    try:\n"
    "        return _seen[key]\n"
    "    except KeyError:\n"
    "        _seen[key] = key\n"
    "        return key\n"
)
CALLED = LAZY.replace("return _client", "return _client()")


@pytest.mark.parametrize(
    "source",
    [
        LAZY,
        CACHE,
        LAZY.replace("_client is None", "not _client"),
        GUARDED,
        CALLED,
    ],
)
def test_a_lazy_value_one_function_owns_is_not_reported(
    tmp_path: Path, source: str
) -> None:
    assert changed(scan(tmp_path, source)) == {}


def test_a_cache_two_functions_change_is_reported(tmp_path: Path) -> None:
    source = CACHE + "\ndef forget():\n    _seen.clear()\n"
    assert changed(scan(tmp_path, source)) == {"_seen": "changed by forget and get"}


def test_a_name_tested_but_not_returned_is_reported(tmp_path: Path) -> None:
    source = "_seen = {}\n\ndef note(key):\n    if key not in _seen:\n"
    source += "        _seen[key] = key\n"
    assert changed(scan(tmp_path, source)) == {"_seen": "changed by note"}


STAR = "    match x:\n        case [a, *rest]:\n            rest.append(1)\n"
ALIAS = "    match x:\n        case [a] as rest:\n            rest.append(1)\n"
DOUBLE = "    match x:\n        case {'a': 1, **rest}:\n            rest.update(x)\n"
CAUGHT = "    try:\n        x()\n    except ValueError as rest:\n        rest[0] = 1\n"


@pytest.mark.parametrize(
    "body",
    [
        STAR,
        ALIAS,
        DOUBLE,
        CAUGHT,
        "    from os import environ as rest\n    rest.update(x)\n",
        "    from os import rest\n    rest.update(x)\n",
        "    import os as rest\n    rest.update(x)\n",
        "    import rest.path\n    rest.update(x)\n",
        "    def rest(): pass\n    rest[0] = x\n",
        "    async def rest(): pass\n    rest[0] = x\n",
        "    class rest: pass\n    rest[0] = x\n",
    ],
)
def test_a_name_the_function_binds_itself_is_a_local(tmp_path: Path, body: str) -> None:
    assert changed(scan(tmp_path, "rest = []\n\ndef fill(x):\n" + body)) == {}


def test_a_local_of_another_name_does_not_hide_the_change(tmp_path: Path) -> None:
    body = "    match x:\n        case [a, *others]:\n            rest.append(1)\n"
    source = "rest = []\n\ndef fill(x):\n" + body
    assert changed(scan(tmp_path, source)) == {"rest": "changed by fill"}
