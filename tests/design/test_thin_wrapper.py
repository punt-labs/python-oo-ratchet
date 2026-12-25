"""A class that wraps one value for one holder, and the ones that are left alone."""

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


def thin(rows: list[dict[str, object]]) -> dict[str, str]:
    """Return the detail of each thin-wrapper finding, by symbol."""
    found = [row for row in rows if row["rule"] == "thin-wrapper"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


HEAD = "from dataclasses import dataclass\n\n"
STRENGTH = "@dataclass\nclass Strength:\n    value: int\n\n"
PERSON = (
    "@dataclass\n"
    "class Person:\n"
    "    health: int\n"
    "    strength: Strength\n"
    "    def lifts(self, weight): return self.strength.value >= weight\n"
    "    def trains(self): self.strength = Strength(self.strength.value + 1)\n\n"
)
INIT = "    def __init__(self, value):\n        self.value = value\n\n"
FIELD = "    value: int\n\n"
FOUND = {"Strength": "one field and no behaviour, held only by Person"}


def test_a_class_of_one_field_held_by_one_class_is_reported(tmp_path: Path) -> None:
    assert thin(scan(tmp_path, HEAD + STRENGTH + PERSON)) == FOUND


@pytest.mark.parametrize(
    "wrapper",
    [
        "@dataclass(frozen=True)\nclass Strength:\n    value: int\n\n",
        '@dataclass\nclass Strength:\n    """How strong."""\n\n    value: int = 0\n\n',
        "class Strength:\n" + INIT,
        (
            "class Strength:\n"
            "    value: int\n\n"
            "    def __new__(cls, value):\n"
            "        self = super().__new__(cls)\n"
            "        self.value = value\n"
            "        return self\n\n"
        ),
        (
            "class Strength:\n"
            "    _value: int\n\n"
            "    def __init__(self, value: int) -> None:\n"
            '        """Keep ``value``."""\n'
            "        self._value = value\n\n"
            "    @property\n"
            "    def value(self) -> int:\n"
            "        return self._value\n\n"
        ),
    ],
    ids=["frozen", "docstring-and-default", "init", "new", "init-and-property"],
)
def test_each_way_to_hold_one_value_is_reported(tmp_path: Path, wrapper: str) -> None:
    assert thin(scan(tmp_path, HEAD + wrapper + PERSON)) == FOUND


def test_a_thin_wrapper_is_reported_by_no_other_rule(tmp_path: Path) -> None:
    rows = scan(tmp_path, HEAD + STRENGTH + PERSON)
    rules = [row["rule"] for row in rows if row["symbol"] == "Strength"]
    assert rules == ["thin-wrapper"]


def test_a_private_thin_wrapper_is_not_also_a_private_bundle(tmp_path: Path) -> None:
    source = (HEAD + STRENGTH + PERSON).replace("Strength", "_Strength")
    rows = scan(tmp_path, source)
    rules = [row["rule"] for row in rows if row["symbol"] == "_Strength"]
    assert rules == ["thin-wrapper"]


def test_a_wrapper_in_another_module_than_its_holder_is_reported(
    tmp_path: Path,
) -> None:
    people = HEAD + "from .model import Strength\n\n" + PERSON
    assert thin(scan(tmp_path, HEAD + STRENGTH, people=people)) == FOUND


@pytest.mark.parametrize(
    "wrapper",
    [
        (
            "class Strength:\n"
            "    def __init__(self, value):\n"
            "        if value < 0:\n"
            "            raise ValueError(value)\n"
            "        self.value = value\n\n"
        ),
        "class Strength:\n" + INIT.replace("= value", "= int(value)"),
        (
            "def usual(): return 3\n\n"
            "class Strength:\n"
            "    def __init__(self, value=usual()):\n"
            "        self.value = value\n\n"
        ),
        (
            "from dataclasses import field\n\n"
            "@dataclass\nclass Strength:\n"
            "    value: int = field(default_factory=int)\n\n"
        ),
        (
            "class Strength:\n"
            "    def __init__(self, value):\n"
            "        self.value = value\n"
            "        self.seen = True\n\n"
        ),
    ],
    ids=["check", "conversion", "computed-default", "default-factory", "second-store"],
)
def test_a_constructor_that_does_more_than_store_is_left_alone(
    tmp_path: Path, wrapper: str
) -> None:
    assert thin(scan(tmp_path, HEAD + wrapper + PERSON)) == {}


@pytest.mark.parametrize(
    "member",
    [
        "    def __eq__(self, other): return self.value == other.value\n",
        "    def __hash__(self): return hash(self.value)\n",
        "    def __lt__(self, other): return self.value < other.value\n",
        "    def __str__(self): return str(self.value)\n",
        "    def __post_init__(self): assert self.value >= 0\n",
        "    def doubled(self): return self.value * 2\n",
        "    @property\n    def doubled(self): return self.value * 2\n",
        "    unit: str\n",
        "    LIMIT = 10\n",
    ],
    ids=[
        "eq",
        "hash",
        "lt",
        "str",
        "post-init",
        "method",
        "computing-property",
        "second-field",
        "constant",
    ],
)
def test_a_class_with_anything_else_in_it_is_left_alone(
    tmp_path: Path, member: str
) -> None:
    assert thin(scan(tmp_path, HEAD + STRENGTH.rstrip() + "\n" + member + PERSON)) == {}


@pytest.mark.parametrize(
    "wrapper",
    [
        "@dataclass(order=True)\nclass Strength:\n    value: int\n\n",
        "@dataclass(unsafe_hash=True)\nclass Strength:\n    value: int\n\n",
        "@dataclass\nclass Strength:\n    pass\n\n",
        "class Strength(Exception):\n" + INIT,
        "from enum import Enum\n\nclass Strength(Enum):\n    value: int\n\n",
        "from typing import Protocol\n\nclass Strength(Protocol):\n    value: int\n\n",
        "from typing import TypedDict\n\nclass Strength(TypedDict):\n" + FIELD,
        "from typing import NamedTuple\n\nclass Strength(NamedTuple):\n" + FIELD,
        "@dataclass\nclass Force:\n    unit: str\n\n"
        "@dataclass\nclass Strength(Force):\n" + FIELD,
        "def mark(cls): return cls\n\n@mark\n@dataclass\nclass Strength:\n" + FIELD,
        "from attrs import define\n\n@define\nclass Strength:\n    value: int\n\n",
        "@dataclass\nclass Strength(metaclass=type):\n    value: int\n\n",
    ],
    ids=[
        "order",
        "unsafe-hash",
        "no-field",
        "exception",
        "enum",
        "protocol",
        "typed-dict",
        "named-tuple",
        "base-of-the-tree",
        "decorator",
        "attrs",
        "keyword",
    ],
)
def test_a_class_of_another_kind_is_left_alone(tmp_path: Path, wrapper: str) -> None:
    assert thin(scan(tmp_path, HEAD + wrapper + PERSON)) == {}


@pytest.mark.parametrize(
    "use",
    [
        "def strong(s: Strength): return s.value > 3\n",
        "def strongest(people) -> Strength: return max(p.strength for p in people)\n",
        "def strong(s: 'Strength'): return s.value > 3\n",
        "@dataclass\nclass Animal:\n    strength: Strength\n",
        "@dataclass\nclass Animal:\n    strengths: list[Strength]\n",
        "def strong(s): return isinstance(s, Strength)\n",
        "@dataclass\nclass Grip(Strength):\n    hand: str = 'left'\n",
        (
            "def strong(s):\n"
            "    match s:\n"
            "        case Strength():\n            return True\n"
            "    return False\n"
        ),
        "TABLE: dict[Strength, str] = {}\n",
        "SEEN: set[Strength] = set()\n",
        "KIND = Strength\n",
    ],
    ids=[
        "parameter",
        "return",
        "quoted",
        "second-holder",
        "field-of-a-list",
        "isinstance",
        "base",
        "match",
        "dictionary-key",
        "set-member",
        "the-class-as-a-value",
    ],
)
def test_a_name_used_as_a_type_elsewhere_is_left_alone(
    tmp_path: Path, use: str
) -> None:
    assert thin(scan(tmp_path, HEAD + STRENGTH + PERSON + use)) == {}


def test_a_public_method_of_the_holder_that_takes_it_keeps_it(tmp_path: Path) -> None:
    method = "    def beats(self, other: Strength): return self.strength.value > 1\n"
    source = HEAD + STRENGTH + PERSON.rstrip() + "\n" + method
    assert thin(scan(tmp_path, source)) == {}


def test_a_field_that_may_be_none_is_left_alone(tmp_path: Path) -> None:
    source = HEAD + STRENGTH + PERSON.replace(": Strength", ": Strength | None")
    assert thin(scan(tmp_path, source)) == {}


def test_a_class_nothing_holds_is_left_alone(tmp_path: Path) -> None:
    source = HEAD + STRENGTH + "def strong(v): return Strength(v).value > 3\n"
    assert thin(scan(tmp_path, source)) == {}


def test_a_use_in_a_third_module_keeps_it(tmp_path: Path) -> None:
    other = "from .model import Strength\n\ndef weak(): return Strength(0)\n"
    assert thin(scan(tmp_path, HEAD + STRENGTH + PERSON, other=other)) == {}


@pytest.mark.parametrize(
    "others",
    [
        {"__init__": "from .model import Strength\n"},
        {"__init__": "from .model import *\n"},
        {"other": '__all__ = ["Strength"]\nfrom .model import Strength\n'},
    ],
    ids=["init-imports", "init-star-imports", "all-lists"],
)
def test_a_class_the_package_offers_is_left_alone(
    tmp_path: Path, others: dict[str, str]
) -> None:
    assert thin(scan(tmp_path, HEAD + STRENGTH + PERSON, **others)) == {}


def test_all_in_its_own_module_keeps_it(tmp_path: Path) -> None:
    source = '__all__ = ["Person", "Strength"]\n\n' + HEAD + STRENGTH + PERSON
    assert thin(scan(tmp_path, source)) == {}


@pytest.mark.parametrize(
    "extra",
    [
        "class Outer:\n    class Strength:\n        pass\n",
        "class Outer:\n    class Person:\n        pass\n",
    ],
    ids=["two-of-its-name", "two-of-the-holder's-name"],
)
def test_a_name_two_classes_share_is_left_alone(tmp_path: Path, extra: str) -> None:
    assert thin(scan(tmp_path, HEAD + STRENGTH + PERSON + extra)) == {}


def test_a_nested_class_is_left_alone(tmp_path: Path) -> None:
    nested = "class Outer:\n    @dataclass\n    class Strength:\n        value: int\n\n"
    assert thin(scan(tmp_path, HEAD + nested + PERSON)) == {}


def test_a_holder_of_an_outside_class_of_the_same_name_is_no_holder(
    tmp_path: Path,
) -> None:
    other = HEAD + "from thirdparty import Strength\n\n" + PERSON
    assert thin(scan(tmp_path, HEAD + STRENGTH, other=other)) == {}


def test_a_holder_that_imports_the_class_from_the_tree_holds_it(tmp_path: Path) -> None:
    other = HEAD + "from .model import Strength\n\n" + PERSON
    assert thin(scan(tmp_path, HEAD + STRENGTH, other=other)) == FOUND


@pytest.mark.parametrize("held", ["list[Strength]", "Strength | None"])
def test_a_field_that_is_not_the_bare_class_is_no_holder(
    tmp_path: Path, held: str
) -> None:
    person = PERSON.replace("strength: Strength\n", f"strength: {held}\n")
    assert thin(scan(tmp_path, HEAD + STRENGTH + person)) == {}
