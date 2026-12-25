"""Small classes the design rules used to miss, each with the change they ask for."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.design_runs import design_json


def scan(tmp_path: Path, source: str) -> list[dict[str, object]]:
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(source)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    return rows


def hollow(rows: list[dict[str, object]]) -> dict[str, str]:
    """Return the detail of each hollow-class finding, by symbol."""
    found = [row for row in rows if row["rule"] == "hollow-class"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


ONE_READ = (
    "class Price:\n def __init__(self, items):\n  self._total = sum(items)\n"
    " @property\n def total(self): return self._total\n"
)
READ_ONCE = "every use is Price(...).total: a function"


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ("def bill(items): return Price(items).total\n", {"Price": READ_ONCE}),
        (
            "def bill(items):\n p = Price(items)\n return p.total\n",
            {"Price": READ_ONCE},
        ),
        (
            "def bill(rows): return [Price(items).total for items in rows]\n",
            {"Price": READ_ONCE},
        ),
        ("def bill(items):\n p = Price(items)\n return p.total + p.total\n", {}),
        ("def bill(items):\n p = Price(items)\n return [p.total for _ in items]\n", {}),
        ("def bill(items): return Price(items)\n", {}),
        (
            (
                "def bill(items): return Price(items).total\n\n"
                "def keep(price: Price): return price\n"
            ),
            {},
        ),
        ("", {}),
    ],
)
def test_hollow_class_is_only_built_and_read_on_the_spot(
    tmp_path: Path, tail: str, expected: dict[str, str]
) -> None:
    assert hollow(scan(tmp_path, ONE_READ + tail)) == expected


def test_hollow_class_read_on_the_spot_is_kept_when_too_wide(tmp_path: Path) -> None:
    source = (
        "class Price:\n def __init__(self, a, b, c, d, e):\n  self._total = a\n"
        " @property\n def total(self): return self._total\n"
        "def bill(): return Price(1, 2, 3, 4, 5).total\n"
    )
    assert hollow(scan(tmp_path, source)) == {}


def test_hollow_class_with_a_property_and_a_method_is_not_one_function(
    tmp_path: Path,
) -> None:
    source = ONE_READ + (
        " def count(self): return 1\ndef bill(items): return Price(items).total\n"
    )
    assert hollow(scan(tmp_path, source)) == {}
