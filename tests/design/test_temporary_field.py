"""A field one method sets and a small part of the class reads, and the quiet cases."""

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


def temporary(rows: list[dict[str, object]]) -> dict[str, str]:
    """Return the detail of each temporary-field finding, by symbol."""
    found = [row for row in rows if row["rule"] == "temporary-field"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


HEAD = "class Report:\n    def __init__(self, rows):\n        self._rows = rows\n"
BLANK = "        self._total = None\n"
PARSE = "    def parse(self):\n        self._total = sum(self._rows)\n"
TOTAL = "    def total(self):\n        return self._total\n"
REST = (
    "    def rows(self):\n"
    "        return list(self._rows)\n"
    "    def size(self):\n"
    "        return len(self._rows)\n"
    "    def first(self):\n"
    "        return self._rows[0]\n"
)
TEXTBOOK = HEAD + BLANK + PARSE + TOTAL + REST
FOUND = {"Report._total": "set only by parse, read only by total"}


def test_a_field_one_method_sets_and_one_reads_is_reported(tmp_path: Path) -> None:
    assert temporary(scan(tmp_path, TEXTBOOK)) == FOUND


def test_the_finding_points_at_the_line_that_sets_the_field(tmp_path: Path) -> None:
    rows = scan(tmp_path, TEXTBOOK)
    lines = [row["line"] for row in rows if row["rule"] == "temporary-field"]
    assert lines == [6]


def test_a_field_the_constructor_never_names_is_reported(tmp_path: Path) -> None:
    assert temporary(scan(tmp_path, HEAD + PARSE + TOTAL + REST)) == FOUND


def test_two_readers_of_six_methods_are_named(tmp_path: Path) -> None:
    extra = "    def double(self):\n        return self._total * 2\n"
    found = temporary(scan(tmp_path, TEXTBOOK + extra))
    assert found == {
        "Report._total": "set only by parse, read only by double and total"
    }


def test_a_dataclass_field_declared_none_is_reported(tmp_path: Path) -> None:
    source = (
        "from dataclasses import dataclass\n\n"
        "@dataclass\nclass Report:\n"
        "    _rows: list[int]\n"
        "    _total: int | None = None\n" + PARSE + TOTAL + REST
    )
    assert temporary(scan(tmp_path, source)) == FOUND


def test_a_field_set_in_new_is_not_reported(tmp_path: Path) -> None:
    head = (
        "class Report:\n"
        "    def __new__(cls, rows):\n"
        "        self = super().__new__(cls)\n"
        "        self._rows = rows\n"
        "        self._total = 0\n"
        "        return self\n"
    )
    assert temporary(scan(tmp_path, head + PARSE + TOTAL + REST)) == {}


@pytest.mark.parametrize(
    "built",
    [
        "        self._total = 0\n",
        "        self._total = len(rows)\n",
        "        self._rows, self._total = rows, 0\n",
    ],
)
def test_a_field_given_a_value_at_construction_is_not_reported(
    tmp_path: Path, built: str
) -> None:
    assert temporary(scan(tmp_path, HEAD + built + PARSE + TOTAL + REST)) == {}


def test_a_field_set_in_post_init_is_not_reported(tmp_path: Path) -> None:
    post = "    def __post_init__(self):\n        self._total = 0\n"
    assert temporary(scan(tmp_path, HEAD + post + PARSE + TOTAL + REST)) == {}


def test_a_dataclass_field_with_a_value_is_not_reported(tmp_path: Path) -> None:
    source = (
        "from dataclasses import dataclass\n\n"
        "@dataclass\nclass Report:\n"
        "    _rows: list[int]\n"
        "    _total: int = 0\n" + PARSE + TOTAL + REST
    )
    assert temporary(scan(tmp_path, source)) == {}


def test_a_field_two_methods_set_is_not_reported(tmp_path: Path) -> None:
    again = "    def reparse(self):\n        self._total = max(self._rows)\n"
    assert temporary(scan(tmp_path, TEXTBOOK + again)) == {}


@pytest.mark.parametrize(
    "undo",
    [
        "        self._total = None\n",
        "        del self._total\n",
        "        print(self._total)\n        self._total = None\n",
    ],
)
def test_a_field_a_method_sets_back_is_not_reported(tmp_path: Path, undo: str) -> None:
    clear = "    def clear(self):\n" + undo
    assert temporary(scan(tmp_path, TEXTBOOK + clear)) == {}


@pytest.mark.parametrize(
    "body",
    [
        "        self._total = total\n",
        '        """Set the total."""\n        self._total = total\n',
        "        self._total, self._rows = total, rows\n",
    ],
)
def test_a_field_a_plain_setter_sets_is_not_reported(tmp_path: Path, body: str) -> None:
    setter = "    def parse(self, total, rows=()):\n" + body
    assert temporary(scan(tmp_path, HEAD + BLANK + setter + TOTAL + REST)) == {}


def test_a_setter_that_computes_is_still_reported(tmp_path: Path) -> None:
    setter = "    def parse(self, total):\n        self._total = total + 1\n"
    assert temporary(scan(tmp_path, HEAD + BLANK + setter + TOTAL + REST)) == FOUND


@pytest.mark.parametrize("name", ["__call__", "__asynccontextmanager__", "__exit__"])
def test_a_field_a_dunder_method_sets_is_not_reported(
    tmp_path: Path, name: str
) -> None:
    dunder = f"    def {name}(self):\n        self._total = sum(self._rows)\n"
    assert temporary(scan(tmp_path, HEAD + BLANK + dunder + TOTAL + REST)) == {}


def test_a_field_three_methods_read_is_not_reported(tmp_path: Path) -> None:
    more = (
        "    def double(self):\n        return self._total * 2\n"
        "    def half(self):\n        return self._total / 2\n"
    )
    assert temporary(scan(tmp_path, TEXTBOOK + more)) == {}


def test_a_field_half_the_methods_read_is_not_reported(tmp_path: Path) -> None:
    four = (
        HEAD
        + PARSE
        + TOTAL
        + "    def double(self):\n        return self._total * 2\n"
        + "    def size(self):\n        return len(self._rows)\n"
    )
    assert temporary(scan(tmp_path, four)) == {}


def test_a_class_of_three_methods_is_not_reported(tmp_path: Path) -> None:
    small = HEAD + PARSE + TOTAL + "    def size(self):\n        return 1\n"
    assert temporary(scan(tmp_path, small)) == {}


def test_a_field_nothing_else_reads_is_not_reported(tmp_path: Path) -> None:
    assert temporary(scan(tmp_path, HEAD + PARSE + REST)) == {}


def test_a_lazy_value_is_not_reported(tmp_path: Path) -> None:
    lazy = (
        "    def summed(self):\n"
        "        if self._total is None:\n"
        "            self._total = sum(self._rows)\n"
        "        return self._total\n"
    )
    assert temporary(scan(tmp_path, HEAD + BLANK + lazy + TOTAL + REST)) == {}


def test_a_lazy_value_returned_inside_a_call_is_not_reported(tmp_path: Path) -> None:
    lazy = (
        "    def summed(self):\n"
        "        if self._total is None:\n"
        "            self._total = sum(self._rows)\n"
        "        return int(self._total)\n"
    )
    assert temporary(scan(tmp_path, HEAD + BLANK + lazy + TOTAL + REST)) == {}


def test_a_lazy_value_tested_for_truth_is_not_reported(tmp_path: Path) -> None:
    lazy = (
        "    def summed(self):\n"
        "        if not self._total:\n"
        "            self._total = sum(self._rows)\n"
        "        return self._total\n"
    )
    assert temporary(scan(tmp_path, HEAD + BLANK + lazy + TOTAL + REST)) == {}


@pytest.mark.parametrize("opener", ["__enter__", "__aenter__", "setUp", "asyncSetUp"])
def test_a_field_set_where_the_object_is_opened_is_not_reported(
    tmp_path: Path, opener: str
) -> None:
    opened = f"    def {opener}(self):\n        self._total = sum(self._rows)\n"
    assert temporary(scan(tmp_path, HEAD + opened + TOTAL + REST)) == {}


def test_a_field_a_property_hands_out_is_not_reported(tmp_path: Path) -> None:
    handed = "    @property\n" + TOTAL
    assert temporary(scan(tmp_path, TEXTBOOK.replace(TOTAL, handed))) == {}


@pytest.mark.parametrize("mark", ["property", "cached_property", "functools.cache"])
def test_a_field_a_cached_property_sets_is_not_reported(
    tmp_path: Path, mark: str
) -> None:
    source = "import functools\nfrom functools import cached_property\n\n"
    parse = f"    @{mark}\n" + PARSE
    assert temporary(scan(tmp_path, source + HEAD + parse + TOTAL + REST)) == {}


@pytest.mark.parametrize("name", ["_cache", "_total_cache", "_memo"])
def test_a_field_named_as_a_cache_is_not_reported(tmp_path: Path, name: str) -> None:
    source = (HEAD + PARSE + TOTAL + REST).replace("_total", name)
    assert temporary(scan(tmp_path, source)) == {}


def test_a_field_another_class_reads_is_not_reported(tmp_path: Path) -> None:
    other = "def show(report):\n    return report._total\n"
    assert temporary(scan(tmp_path, TEXTBOOK, view=other)) == {}


def test_a_field_a_subclass_reads_is_not_reported(tmp_path: Path) -> None:
    sub = "class Long(Report):\n    def wide(self):\n        return self._total\n"
    assert temporary(scan(tmp_path, TEXTBOOK + sub)) == {}


def test_a_class_attribute_a_classmethod_sets_is_not_reported(tmp_path: Path) -> None:
    parse = (
        "    @classmethod\n"
        "    def parse(cls):\n"
        "        cls._total = 1\n"
        "    def total(self):\n"
        "        return 1\n"
    )
    assert temporary(scan(tmp_path, HEAD + parse + REST)) == {}


CURSOR = (
    "class Cursor:\n"
    "    def __init__(self, text):\n"
    "        self._text = text\n"
    "        self.{first}()\n"
    "    def _start(self):\n"
    "        self._reset()\n"
    "    def _reset(self):\n"
    "        self._pos = 0\n"
    "    def peek(self):\n"
    "        return self._text[self._pos]\n"
    "    def size(self):\n"
    "        return len(self._text)\n"
    "    def text(self):\n"
    "        return self._text\n"
    "    def lower(self):\n"
    "        return self._text.lower()\n"
)


@pytest.mark.parametrize("first", ["_reset", "_start"])
def test_a_field_set_by_a_method_the_constructor_calls_is_not_reported(
    tmp_path: Path, first: str
) -> None:
    assert temporary(scan(tmp_path, CURSOR.format(first=first))) == {}


def test_a_method_the_constructor_does_not_call_is_no_construction(
    tmp_path: Path,
) -> None:
    found = {"Cursor._pos": "set only by _reset, read only by peek"}
    assert temporary(scan(tmp_path, CURSOR.format(first="size"))) == found


def test_a_method_an_opener_calls_counts_as_construction(tmp_path: Path) -> None:
    source = CURSOR.replace("__init__(self, text)", "__enter__(self, text=0)")
    assert temporary(scan(tmp_path, source.format(first="_start"))) == {}
