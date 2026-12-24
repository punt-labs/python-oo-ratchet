"""The rules that judge a small class by who uses it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.design_runs import design_json

RULES = {"near-copy", "misplaced-class", "too-visible"}
RATE = """\
class Rate:
    def __new__(cls, percent):
        self = super().__new__(cls)
        self._percent = percent
        return self

    def of(self, amount):
        return amount * self._percent // 100

    def is_free(self):
        return self._percent == 0
"""
BILL = "from .rate import Rate\n\n\ndef bill(amount):\n    return Rate(5).of(amount)\n"
PORT = """\
from dataclasses import dataclass


@dataclass(frozen=True)
class Port:
    number: int

    def __post_init__(self):
        if not 0 < self.number < 65536:
            raise ValueError(self.number)
"""
KINDS = """\
class {name}Kinds:
    \"\"\"The kinds of {name}.\"\"\"

    _KINDS = frozenset({{"{name}"}})

    def holds(self, kind):
        return kind in self._KINDS
"""


def scan(tmp_path: Path, **modules: str) -> set[tuple[str, str]]:
    """Return ``(rule, symbol)`` of the findings in a package of ``modules``.

    A ``__`` between two names stands for the dot between them.
    """
    root = tmp_path / "pkg"
    for name, text in {"__init__": "", **modules}.items():
        parts = [name] if name.startswith("__") else name.split("__", 1)
        path = root.joinpath(*parts).with_suffix(".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        if not (path.parent / "__init__.py").exists():
            (path.parent / "__init__.py").write_text("")
        path.write_text(text)
    rows = json.loads(design_json(root))["findings"]
    return {(r["rule"], r["symbol"]) for r in rows if r["rule"] in RULES}


MISPLACED = {("misplaced-class", "Rate")}


class TestMisplacedClass:
    def test_a_class_alone_in_its_module_with_one_user_is_misplaced(
        self, tmp_path: Path
    ) -> None:
        assert scan(tmp_path, rate=RATE, bill=BILL) == MISPLACED

    @pytest.mark.parametrize(
        "second",
        [
            BILL,
            "def f():\n    from .rate import Rate\n    return Rate(1)\n",
            "from . import rate\n\nx = rate.Rate(1)\n",
            "from .rate import Rate as R\n\nx = R(1)\n",
            "from .rate import *\n\nx = Rate(1)\n",
            'import importlib\n\nx = importlib.import_module("pkg.rate"), "Rate"\n',
        ],
        ids=["import", "in-function", "attribute", "renamed", "star", "string"],
    )
    def test_a_second_user_leaves_it_in_place(
        self, tmp_path: Path, second: str
    ) -> None:
        assert not scan(tmp_path, rate=RATE, bill=BILL, other=second)

    def test_a_class_the_package_offers_is_in_place(self, tmp_path: Path) -> None:
        offer = "from .rate import Rate\n"
        assert not scan(tmp_path, __init__=offer, rate=RATE, bill=BILL)

    def test_another_use_of_its_module_leaves_it_in_place(self, tmp_path: Path) -> None:
        other = "from .rate import LIMIT\n\nprint(LIMIT)\n"
        rate = RATE + "\n\nLIMIT = 5\n"
        assert not scan(tmp_path, rate=rate, bill=BILL, other=other)

    def test_a_module_with_a_second_public_definition_is_in_place(
        self, tmp_path: Path
    ) -> None:
        rate = RATE + "\n\ndef parse(text):\n    return Rate(int(text))\n"
        assert not scan(tmp_path, rate=rate, bill=BILL)

    def test_an_interface_and_its_implementation_are_in_place(
        self, tmp_path: Path
    ) -> None:
        port = (
            "from typing import Protocol\n\n\nclass Rates(Protocol):\n"
            "    def of(self, amount): ...\n"
        )
        user = "from .port import Rates\n\n\ndef f(r: Rates):\n    return r.of(1)\n"
        assert not scan(tmp_path, rate=RATE, bill=BILL, port=port, user=user)

    def test_the_layers_win_over_closeness(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text(
            '[tool.oo-ratchet.layers]\nadapters = ["pkg.bill"]\n'
            'domain = ["pkg", "pkg.rate"]\n'
        )
        assert not scan(tmp_path, rate=RATE, bill=BILL)

    def test_a_user_that_would_get_too_large_does_not_take_it(
        self, tmp_path: Path
    ) -> None:
        big = BILL + "".join(f"x{n} = {n}\n" for n in range(390))
        assert not scan(tmp_path, rate=RATE, bill=big)

    def test_a_user_that_would_get_too_complex_does_not_take_it(
        self, tmp_path: Path
    ) -> None:
        arms = "".join(f"    if n == {n}:\n        return {n}\n" for n in range(7))
        rate = RATE + f"\n\ndef _pick(n):\n{arms}"
        bill = BILL + f"\n\ndef choose(n):\n{arms}"
        assert not scan(tmp_path, rate=rate, bill=bill)
        assert scan(tmp_path, rate=rate, bill=BILL) == MISPLACED

    def test_the_imports_count_as_they_are_written(self, tmp_path: Path) -> None:
        parts = {f"part{n}": f"class P{n}: ...\n" for n in range(10)}
        shown = "".join(f"from .part{n} import P{n}\n" for n in range(10))
        noted = "".join(f"\n    def f{n}(self, x: P{n}): ...\n" for n in range(10))
        rate = f"from __future__ import annotations\n\n{shown}\n\n{RATE}{noted}"
        assert not MISPLACED & scan(tmp_path, rate=rate, bill=BILL, **parts)

    def test_a_package_init_does_not_take_a_class(self, tmp_path: Path) -> None:
        user = "from ..rate import Rate\n\nx = Rate(1)\n"
        assert not scan(tmp_path, rate=RATE, sub____init__=user)


class TestNearCopy:
    def test_three_classes_that_differ_only_in_data_are_near_copies(
        self, tmp_path: Path
    ) -> None:
        found = scan(
            tmp_path,
            kinds__leaf=KINDS.format(name="Leaf"),
            kinds__box=KINDS.format(name="Box"),
            kinds__menu=KINDS.format(name="Menu"),
        )
        names = {symbol for rule, symbol in found if rule == "near-copy"}
        assert names == {"LeafKinds", "BoxKinds", "MenuKinds"}

    def test_an_empty_constructor_and_slots_make_no_difference(
        self, tmp_path: Path
    ) -> None:
        extra = (
            "\n    __slots__ = ()\n\n    def __new__(cls):\n"
            "        return super().__new__(cls)\n"
        )
        found = scan(
            tmp_path,
            kinds__leaf=KINDS.format(name="Leaf") + extra,
            kinds__box=KINDS.format(name="Box"),
            kinds__menu=KINDS.format(name="Menu"),
        )
        assert ("near-copy", "LeafKinds") in found

    def test_the_detail_names_three_others_and_counts_the_rest(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "pkg"
        root.mkdir()
        texts = [KINDS.format(name=f"K{n}") for n in range(6)]
        (root / "kinds.py").write_text("\n\n".join(texts))
        rows = json.loads(design_json(root))["findings"]
        first = next(r["detail"] for r in rows if r["symbol"] == "K0Kinds")
        assert first == (
            "differs only in its data from "
            "kinds.K1Kinds, kinds.K2Kinds, kinds.K3Kinds and 2 more"
        )

    def test_two_are_a_pair_and_not_several(self, tmp_path: Path) -> None:
        found = scan(
            tmp_path,
            kinds__leaf=KINDS.format(name="Leaf"),
            kinds__box=KINDS.format(name="Box"),
        )
        assert not {rule for rule, _ in found} & {"near-copy"}

    def test_copies_in_different_packages_are_apart(self, tmp_path: Path) -> None:
        found = scan(
            tmp_path,
            one__leaf=KINDS.format(name="Leaf"),
            two__box=KINDS.format(name="Box"),
            three__menu=KINDS.format(name="Menu"),
        )
        assert not {rule for rule, _ in found} & {"near-copy"}

    def test_classes_with_different_behaviour_are_not_copies(
        self, tmp_path: Path
    ) -> None:
        body = "class {0}:\n    def run(self, x):\n        return x.{1}()\n"
        text = "\n\n".join(
            body.format(n, m) for n, m in (("A", "up"), ("B", "down"), ("C", "stop"))
        )
        assert not {r for r, _ in scan(tmp_path, moves=text)} & {"near-copy"}

    def test_values_exceptions_and_interfaces_are_not_copies(
        self, tmp_path: Path
    ) -> None:
        value = (
            "@dataclass(frozen=True)\nclass {0}:\n    text: str\n\n"
            "    def shown(self):\n        return self.text\n"
        )
        error = (
            'class {0}Error(Exception):\n    def shown(self):\n        return "{0}"\n'
        )
        port = "class {0}Port(Protocol):\n    def go(self):\n        return None\n"
        names = ("One", "Two", "Three")
        parts = [t.format(n) for t in (value, error, port) for n in names]
        head = "from dataclasses import dataclass\nfrom typing import Protocol\n\n\n"
        found = scan(tmp_path, kinds=head + "\n\n".join(parts))
        assert not {rule for rule, _ in found} & {"near-copy"}


HELD = "class Cache:\n    size = 1\n\n    def a(self): ...\n\n    def b(self): ...\n"


class TestTooVisible:
    def test_a_public_class_only_its_module_uses_is_too_visible(
        self, tmp_path: Path
    ) -> None:
        text = HELD + "\n\ndef get():\n    return Cache().a()\n"
        assert scan(tmp_path, cache=text) == {("too-visible", "Cache")}

    @pytest.mark.parametrize(
        "rest",
        [
            "def get() -> Cache:\n    return Cache()\n",
            'def get() -> "list[Cache]":\n    return [Cache()]\n',
            "SHARED: Cache = Cache()\n",
            "KINDS = {1: Cache}\n",
            "type Caches = list[Cache]\n",
            "class Big(Cache):\n    pass\n",
            '__all__ = ["Cache"]\n\n\ndef get():\n    return Cache().a()\n',
        ],
        ids=["returned", "quoted", "annotated", "listed", "alias", "base", "all"],
    )
    def test_a_class_a_caller_can_meet_keeps_its_public_name(
        self, tmp_path: Path, rest: str
    ) -> None:
        assert ("too-visible", "Cache") not in scan(tmp_path, cache=f"{HELD}\n\n{rest}")

    def test_a_public_object_does_not_need_its_class_public(
        self, tmp_path: Path
    ) -> None:
        text = HELD + "\n\nSHARED = Cache()\n"
        assert scan(tmp_path, cache=text) == {("too-visible", "Cache")}

    def test_a_class_the_package_offers_keeps_its_public_name(
        self, tmp_path: Path
    ) -> None:
        text = HELD + "\n\ndef get():\n    return Cache().a()\n"
        assert not scan(tmp_path, __init__="from .cache import Cache\n", cache=text)

    def test_a_class_nothing_uses_is_not_judged(self, tmp_path: Path) -> None:
        assert not scan(tmp_path, cache=HELD)


def test_a_good_small_class_is_not_flagged(tmp_path: Path) -> None:
    use = "from .port import Port\n\n\ndef {0}(n):\n    return Port(n)\n"
    found = scan(tmp_path, port=PORT, a=use.format("a"), b=use.format("b"))
    assert not found
