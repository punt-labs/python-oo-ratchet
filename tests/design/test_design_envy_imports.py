"""feature-envy interface detection through conditional imports and decorators."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.design.test_design_data import scan, symbols

CONSUMER = "from .model import Item\n"
READ = "def read(x: Item):\n return x.a + x.b + x.c"
FIELDS = " a: int\n b: int\n c: int\n"

CONDITIONAL = [
    (
        "try:\n from typing import Protocol\nexcept ImportError:\n"
        " from typing_extensions import Protocol\n"
    ),
    (
        "import sys\nif sys.version_info >= (3, 8):\n from typing import Protocol\n"
        "else:\n from typing_extensions import Protocol\n"
    ),
]


def envy(tmp_path: Path, model: str) -> set[str]:
    rows = scan(tmp_path, {"model.py": model, "consumer.py": CONSUMER + READ})
    return symbols(rows, "feature-envy")


@pytest.mark.parametrize("imports", CONDITIONAL)
def test_skips_conditionally_imported_protocol(tmp_path: Path, imports: str) -> None:
    assert envy(tmp_path, imports + "class Item(Protocol):\n" + FIELDS) == set()


def test_reports_ambiguous_protocol_binding(tmp_path: Path) -> None:
    model = (
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n from typing import Protocol\n"
        "else:\n Protocol = object\n"
        "class Item(Protocol):\n" + FIELDS
    )
    assert envy(tmp_path, model) == {"read"}


@pytest.mark.parametrize(
    ("imports", "decorator"),
    [
        ("import abc\n", "abc.abstractproperty"),
        ("from abc import abstractclassmethod\n", "abstractclassmethod"),
        ("from abc import abstractstaticmethod\n", "abstractstaticmethod"),
        ("from abc import abstractmethod as am\n", "am"),
        ("import abc as a\n", "a.abstractmethod"),
    ],
)
def test_skips_abc_with_any_abstract_decorator(
    tmp_path: Path, imports: str, decorator: str
) -> None:
    model = (
        "from abc import ABC\n"
        + imports
        + "class Item(ABC):\n"
        + FIELDS
        + f" @{decorator}\n def run(self): ...\n"
    )
    assert envy(tmp_path, model) == set()


def test_reports_lookalike_abstract_decorator(tmp_path: Path) -> None:
    model = (
        "from abc import ABC\n"
        "def not_abstractmethod(f): return f\n"
        "class Item(ABC):\n" + FIELDS + " @not_abstractmethod\n def run(self): ...\n"
    )
    assert envy(tmp_path, model) == {"read"}
