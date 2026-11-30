"""feature-envy skips parameters typed as a project Protocol or ABC."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.design.test_design_data import scan, symbols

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
        ("from abc import ABC\n", "(ABC)", {"read"}),
    ],
)
def test_feature_envy_skips_protocol_parameters(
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


def test_feature_envy_skips_abc_declaring_abstractmethod(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": (
                "from abc import ABC, abstractmethod\n"
                "class Item(ABC):\n"
                + FIELDS
                + " @abstractmethod\n def run(self): ...\n"
            ),
            "consumer.py": CONSUMER + READ,
        },
    )
    assert symbols(rows, "feature-envy") == set()


@pytest.mark.parametrize(
    "imports",
    [
        "from typing import Protocol as P\n",
        "from typing_extensions import Protocol as P\n",
    ],
)
def test_feature_envy_skips_aliased_protocol(tmp_path: Path, imports: str) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": imports + "class Item(P):\n" + FIELDS,
            "consumer.py": CONSUMER + READ,
        },
    )
    assert symbols(rows, "feature-envy") == set()


@pytest.mark.parametrize(
    "header",
    [
        "import asyncio\nclass Item(asyncio.Protocol):\n",
        "from asyncio import Protocol\nclass Item(Protocol):\n",
        "from twisted.internet.protocol import Protocol\nclass Item(Protocol):\n",
        "import twisted.internet.protocol as tp\nclass Item(tp.Protocol):\n",
        "import mylib\nclass Item(mylib.ABC):\n",
        "from abc import ABC\nclass Item(ABC):\n",
    ],
)
def test_feature_envy_reported_for_non_interface_bases(
    tmp_path: Path, header: str
) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": header
            + " def __init__(self):\n  self.a = 1\n  self.b = 2\n  self.c = 3\n"
            + " def go(self):\n  return self.a\n",
            "consumer.py": CONSUMER + READ,
        },
    )
    assert symbols(rows, "feature-envy") == {"read"}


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
