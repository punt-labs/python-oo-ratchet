"""feature-envy skips parameters typed as a project Protocol or ABC."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_design_data import scan, symbols

CONSUMER = "from .model import Item\n"
READ = "def read(x: Item):\n return x.a + x.b + x.c"
FIELDS = " a: int\n b: int\n c: int\n"


@pytest.mark.parametrize(
    ("imports", "bases", "expected"),
    [
        ("", "", {"read"}),
        ("from typing import Protocol\n", "(Protocol)", set()),
        ("import typing\n", "(typing.Protocol)", set()),
        (
            "from typing import Protocol, TypeVar\nT = TypeVar('T')\n",
            "(Protocol[T])",
            set(),
        ),
        ("from abc import ABC\n", "(ABC)", set()),
        ("import abc\n", "(abc.ABC)", set()),
    ],
)
def test_feature_envy_skips_protocol_and_abc_parameters(
    tmp_path: Path, imports: str, bases: str, expected: set[str]
) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": imports + f"class Item{bases}:\n" + FIELDS,
            "consumer.py": CONSUMER + READ,
        },
    )
    assert symbols(rows, "feature-envy") == expected


def test_feature_envy_skips_class_declaring_abstractmethod(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": (
                "from abc import abstractmethod\n"
                "class Item:\n" + FIELDS + " @abstractmethod\n def run(self): ...\n"
            ),
            "consumer.py": CONSUMER + READ,
        },
    )
    assert symbols(rows, "feature-envy") == set()


def test_feature_envy_still_reported_for_concrete_sibling_parameter(
    tmp_path: Path,
) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": (
                "from typing import Protocol\n"
                "class Port(Protocol):\n" + FIELDS + "class Item:\n" + FIELDS
            ),
            "consumer.py": (
                "from .model import Item, Port\n"
                "def abstract(x: Port): return x.a + x.b + x.c\n"
                "def concrete(x: Item): return x.a + x.b + x.c\n"
            ),
        },
    )
    assert symbols(rows, "feature-envy") == {"concrete"}
