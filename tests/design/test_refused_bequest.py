"""A subclass that rejects what it inherits, and the ones that are left alone."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.remedies import DESIGN_ADVICE
from oo_ratchet.core.domain.smallclasses import MOVES
from tests.design_runs import design_json

if TYPE_CHECKING:
    from pathlib import Path


def scan(tmp_path: Path, source: str, **others: str) -> list[dict[str, object]]:
    """Scan a package of ``model.py`` holding ``source`` and each of ``others``."""
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(source)
    for name, text in others.items():
        (root / f"{name}.py").write_text(text)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    return rows


def refused(rows: list[dict[str, object]]) -> dict[str, str]:
    """Return the detail of each refused-bequest finding, by symbol."""
    found = [row for row in rows if row["rule"] == "refused-bequest"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


READER = (
    "class Reader:\n"
    "    def __init__(self, text): self._text = text\n"
    "    def lines(self): return self._text.splitlines()\n"
    "    def words(self): return self._text.split()\n\n"
)
SHOUT = (
    "class Shout(Reader):\n"
    "    def lines(self): return [x.upper() for x in super().lines()]\n"
    "    def words(self):\n        {body}\n\n"
)
REFUSES = {"Shout": "overrides words to refuse it"}

TALLY = (
    "class Tally(Reader):\n"
    "    def add(self, n): self._n = n\n"
    "    def total(self): return self._n\n\n"
)
NOTHING = {"Tally": "uses nothing of Reader"}


@pytest.mark.parametrize(
    "body",
    [
        "raise NotImplementedError",
        'raise NotImplementedError("no words")',
        'raise TypeError("no words")',
        "pass",
        "...",
        "return None",
        "return",
        '"""Has no words."""\n        raise NotImplementedError',
    ],
    ids=[
        "raise",
        "raise-call",
        "other-error",
        "pass",
        "ellipsis",
        "return-none",
        "return",
        "docstring",
    ],
)
def test_an_override_that_only_refuses_is_reported(tmp_path: Path, body: str) -> None:
    assert refused(scan(tmp_path, READER + SHOUT.format(body=body))) == REFUSES


@pytest.mark.parametrize(
    "source",
    [
        READER + SHOUT.format(body="return [w.upper() for w in super().words()]"),
        READER + SHOUT.format(body="return []"),
        (
            "class Reader:\n"
            "    def lines(self): return []\n"
            "    def words(self): raise NotImplementedError\n\n"
            + SHOUT.format(body="pass")
        ),
        (
            "class Reader:\n"
            "    def lines(self): return []\n"
            "    def words(self): ...\n\n" + SHOUT.format(body="pass")
        ),
        (
            "class Reader:\n"
            "    def lines(self): return []\n"
            "    def _words(self): return [1]\n\n"
            "class Shout(Reader):\n"
            "    def lines(self): return super().lines()\n"
            "    def _words(self): pass\n"
        ),
    ],
    ids=["does-work", "returns-a-value", "base-raises", "base-is-a-stub", "private"],
)
def test_an_override_that_refuses_nothing_real_is_left_alone(
    tmp_path: Path, source: str
) -> None:
    assert refused(scan(tmp_path, source)) == {}


@pytest.mark.parametrize(
    "base",
    [
        (
            "from abc import ABC, abstractmethod\n\n"
            "class Reader(ABC):\n"
            "    def lines(self): return [1]\n"
            "    def words(self): return [2]\n"
            "    @abstractmethod\n    def chars(self): ...\n\n"
        ),
        (
            "from abc import ABC\n\n"
            "class Reader(ABC):\n"
            "    def lines(self): return [1]\n"
            "    def words(self): return [2]\n\n"
        ),
        (
            "from typing import Protocol\n\n"
            "class Reader(Protocol):\n"
            "    def lines(self): return [1]\n"
            "    def words(self): return [2]\n\n"
        ),
        "from io import StringIO as Reader\n\n",
        (
            "class Reader(Exception):\n"
            "    def lines(self): return [1]\n"
            "    def words(self): return [2]\n\n"
        ),
        (
            "from enum import Enum\n\n"
            "class Reader(Enum):\n"
            "    def lines(self): return [1]\n"
            "    def words(self): return [2]\n\n"
        ),
    ],
    ids=["abstract-method", "abc", "protocol", "outside-the-tree", "error", "enum"],
)
@pytest.mark.parametrize("subclass", [SHOUT.format(body="pass"), TALLY])
def test_a_base_that_is_an_interface_a_type_or_not_of_the_tree_is_left_alone(
    tmp_path: Path, base: str, subclass: str
) -> None:
    assert refused(scan(tmp_path, base + subclass)) == {}


def test_a_class_of_two_bases_is_left_alone(tmp_path: Path) -> None:
    mixin = "class Mixin:\n    pass\n\n"
    shout = SHOUT.format(body="pass").replace("(Reader)", "(Reader, Mixin)")
    tally = TALLY.replace("(Reader)", "(Reader, Mixin)")
    assert refused(scan(tmp_path, READER + mixin + shout + tally)) == {}


def test_a_subclass_that_uses_nothing_of_its_base_is_reported(tmp_path: Path) -> None:
    assert refused(scan(tmp_path, READER + TALLY)) == NOTHING


def test_refusing_one_method_is_the_detail_when_both_hold(tmp_path: Path) -> None:
    source = READER + TALLY.replace(
        "(Reader):\n", "(Reader):\n    def words(self): pass\n"
    )
    assert refused(scan(tmp_path, source)) == {"Tally": "overrides words to refuse it"}


@pytest.mark.parametrize(
    "subclass",
    [
        TALLY + "    def first(self): return self.lines()[0]\n\n",
        TALLY + "    def first(self): return super().lines()[0]\n\n",
        TALLY + "    @classmethod\n    def empty(cls): return cls('')\n\n",
        TALLY + "    def size(self): return len(self._text)\n\n",
        TALLY + "    def lines(self): return sorted(self._n)\n\n",
        TALLY + "    def __init__(self, text): self._n = len(text)\n\n",
        "class Tally(Reader):\n    def add(self, n): self._n = n\n\n",
        (
            "from dataclasses import dataclass\n\n"
            "@dataclass\nclass Tally(Reader):\n    n: int = 0\n\n"
        ),
    ],
    ids=[
        "calls-a-method",
        "calls-super",
        "builds-itself",
        "reads-a-field",
        "overrides-a-method",
        "overrides-the-constructor",
        "one-method",
        "dataclass-of-fields",
    ],
)
def test_a_subclass_that_uses_its_base_or_is_too_small_is_left_alone(
    tmp_path: Path, subclass: str
) -> None:
    assert refused(scan(tmp_path, READER + subclass)) == {}


def test_a_base_of_one_public_method_is_left_alone(tmp_path: Path) -> None:
    base = "class Reader:\n    def lines(self): return [1]\n\n"
    assert refused(scan(tmp_path, base + TALLY)) == {}


@pytest.mark.parametrize(
    "use",
    [
        "def count(text): return len(Tally(text).lines())\n",
        "def count(text):\n    tally = Tally(text)\n    return tally.words()\n",
        "def count(reader: Reader): return len(reader.lines())\n",
        "def count(reader: 'Reader | None'): return 0\n",
        "def make(text) -> Reader: return Tally(text)\n",
        "def is_reader(x): return isinstance(x, Reader)\n",
        "class Sub(Tally):\n    def first(self): return self.lines()[0]\n",
    ],
    ids=[
        "calls-on-a-new-one",
        "calls-on-a-variable",
        "base-annotates-a-parameter",
        "quoted-annotation",
        "base-annotates-a-return",
        "isinstance",
        "has-a-subclass",
    ],
)
def test_a_subclass_the_tree_uses_as_its_base_is_left_alone(
    tmp_path: Path, use: str
) -> None:
    assert refused(scan(tmp_path, READER + TALLY + use)) == {}


def test_a_use_in_another_module_counts(tmp_path: Path) -> None:
    other = "from .model import Tally\n\ndef count(t): return Tally(t).lines()\n"
    assert refused(scan(tmp_path, READER + TALLY, other=other)) == {}


def test_a_call_in_a_module_that_does_not_name_it_does_not_count(
    tmp_path: Path,
) -> None:
    other = "def count(text): return text.lines()\n"
    assert refused(scan(tmp_path, READER + TALLY, other=other)) == NOTHING


def test_refused_bequest_is_advisory_and_has_its_move_and_advice() -> None:
    assert Rules.REFUSED_BEQUEST not in Rules.GATE_CAPABLE
    assert Rules.REFUSED_BEQUEST.description == (
        "subclass that rejects what it inherits from its base"
    )
    assert MOVES[Rules.REFUSED_BEQUEST] == (
        "hold an object of its base instead of inheriting from it"
    )
    assert "refused-bequest" in DESIGN_ADVICE


STORE = (
    "class Store:\n"
    "    def __init__(self): self._rows = {}\n"
    "    def get(self, k): return self._rows[k]\n"
    "    def put(self, k, v): self._rows[k] = v\n"
    "    def __len__(self): return len(self._rows)\n"
    "    def __repr__(self): return repr(self._rows)\n\n"
)
TYPED = (
    "class Typed(Store):\n"
    "    def put(self, k, v): super().put(str(k), v)\n"
    "    {mark}\n    def get(self, k: int) -> int: ...\n"
    "    {mark}\n    def get(self, k: str) -> str: ...\n"
    "    def get(self, k): return super().get(k)\n\n"
)


@pytest.mark.parametrize(
    "source",
    [
        "from typing import overload\n\n" + STORE + TYPED.format(mark="@overload"),
        "import typing\n\n" + STORE + TYPED.format(mark="@typing.overload"),
        (
            "import typing_extensions\n\n"
            + STORE
            + TYPED.format(mark="@typing_extensions.overload")
        ),
        (
            STORE + "class Typed(Store):\n"
            "    def put(self, k, v): super().put(str(k), v)\n"
            "    def get(self, k): ...\n"
            "    def get(self, k): return super().get(k)\n\n"
        ),
        (
            "from typing import TYPE_CHECKING\n\n" + STORE + "if TYPE_CHECKING:\n"
            "    class Typed(Store):\n"
            "        def get(self, k: int) -> int: ...\n\n"
        ),
        (
            "import typing\n\n" + STORE + "if typing.TYPE_CHECKING:\n"
            "    class Typed(Store):\n"
            "        def __len__(self) -> int: ...\n\n"
        ),
    ],
    ids=[
        "overload",
        "typing-overload",
        "typing-extensions-overload",
        "defined-again",
        "class-for-the-type-checker",
        "dunder-for-the-type-checker",
    ],
)
def test_a_stub_for_the_type_checker_is_no_refusal(tmp_path: Path, source: str) -> None:
    assert refused(scan(tmp_path, source)) == {}


def test_an_overload_stub_is_not_the_work_of_the_base(tmp_path: Path) -> None:
    base = (
        "from typing import overload\n\n"
        "class Store:\n"
        "    def size(self): return 1\n"
        "    @overload\n    def get(self, k: int) -> int: ...\n"
        "    def get(self, k): return k\n\n"
    )
    sub = "class Typed(Store):\n    def size(self): return super().size()\n"
    refuses = sub + "    def get(self, k): raise NotImplementedError\n"
    found = refused(scan(tmp_path, base + refuses))
    assert found == {"Typed": "overrides get to refuse it"}


ROWS = "class Store:\n    def rows(self): return []\n"


@pytest.mark.parametrize(
    "name",
    ["__call__", "__iter__", "__len__", "__getitem__", "__contains__", "__enter__"],
)
def test_a_dunder_callers_use_counts_as_a_public_method(
    tmp_path: Path, name: str
) -> None:
    base = ROWS + f"    def {name}(self): return 1\n\n"
    sub = (
        "class Closed(Store):\n"
        "    def rows(self): return super().rows()\n"
        f"    def {name}(self): raise TypeError\n"
    )
    found = refused(scan(tmp_path, base + sub))
    assert found == {"Closed": f"overrides {name} to refuse it"}


@pytest.mark.parametrize(
    "name", ["__init__", "__new__", "__repr__", "__eq__", "__hash__", "__exit__"]
)
def test_any_other_dunder_is_left_alone(tmp_path: Path, name: str) -> None:
    base = ROWS + f"    def {name}(self): return 1\n\n"
    sub = (
        "class Closed(Store):\n"
        "    def rows(self): return super().rows()\n"
        f"    def {name}(self): pass\n"
    )
    assert refused(scan(tmp_path, base + sub)) == {}
