"""The rules that judge a small class by who uses it."""

from __future__ import annotations

import ast
import json
import time
from pathlib import Path

import pytest

from oo_ratchet.core.domain.code_lines import code_lines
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

    @pytest.mark.parametrize(
        "line",
        [
            "try:\n    from math import *\nexcept ImportError:\n    pass\n",
            "EVEN = [y for v in range(9) if (y := v * 2) > 3]\n",
        ],
        ids=["star-in-try", "walrus"],
    )
    def test_code_only_a_module_may_hold_is_read(
        self, tmp_path: Path, line: str
    ) -> None:
        assert scan(tmp_path, rate=f"{line}\n\n{RATE}", bill=BILL) == MISPLACED

    @pytest.mark.parametrize(
        "bill",
        [
            "def bill(amount):\n    from .rate import Rate\n    return Rate(5)\n",
            "try:\n    from .rate import Rate\nexcept ImportError:\n    Rate = None\n",
            (
                "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
                "    from .rate import Rate\n\n\ndef bill() -> Rate:\n"
                "    from .rate import Rate\n    return Rate(5)\n"
            ),
            "import sys\n\nif sys.flags.dev_mode:\n    from .rate import Rate\n",
        ],
        ids=["in-function", "in-try", "typed", "in-if"],
    )
    def test_a_class_its_user_loads_on_demand_is_in_place(
        self, tmp_path: Path, bill: str
    ) -> None:
        assert not scan(tmp_path, rate=RATE, bill=bill)

    def test_a_name_both_modules_define_differently_blocks_the_move(
        self, tmp_path: Path
    ) -> None:
        rate, bill = f"_MOST = 5\n\n\n{RATE}", f"{BILL}\n\n_MOST = 9\n"
        assert not scan(tmp_path, rate=rate, bill=bill)

    def test_a_name_both_modules_define_alike_does_not(self, tmp_path: Path) -> None:
        rate, bill = f"_MOST = 5\n\n\n{RATE}", f"{BILL}\n\n_MOST = 5\n"
        assert scan(tmp_path, rate=rate, bill=bill) == MISPLACED

    def test_imports_both_modules_make_are_no_clash(self, tmp_path: Path) -> None:
        head = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
        one = "    from collections.abc import Callable\n"
        rate = f"{head}{one}\n\n{RATE}"
        bill = f"{head}{one}    from pathlib import Path\n\n{BILL}"
        assert scan(tmp_path, rate=rate, bill=bill) == MISPLACED

    @pytest.mark.parametrize(
        ("mine", "theirs"),
        [
            ("_A = {'a': 1}\n", '_A = {"a": 1}\n'),
            (
                "def _now():\n    return [1]\n",
                "def _now():\n    # one\n    return [1]\n",
            ),
            (
                "try:\n    import yaml\nexcept ImportError:\n    yaml = None\n",
                "try:\n    import yaml\nexcept ImportError:\n    yaml = None\n",
            ),
        ],
        ids=["quotes", "comment", "fallback"],
    )
    def test_layout_alone_is_no_clash(
        self, tmp_path: Path, mine: str, theirs: str
    ) -> None:
        rate, bill = f"{mine}\n\n{RATE}", f"{BILL}\n\n{theirs}"
        assert scan(tmp_path, rate=rate, bill=bill) == MISPLACED

    def test_a_decorator_on_one_of_two_helpers_blocks_the_move(
        self, tmp_path: Path
    ) -> None:
        now = "def _now():\n    return [1]\n"
        rate = f"from functools import cache\n\n\n@cache\n{now}\n\n{RATE}"
        assert not scan(tmp_path, rate=rate, bill=f"{BILL}\n\n{now}")

    @pytest.mark.parametrize(
        "guard",
        ['__name__ in {"__main__", "__mp_main__"}', '__name__ == "__main__" and _ON'],
        ids=["multiprocessing", "and"],
    )
    def test_every_script_guard_is_read(self, tmp_path: Path, guard: str) -> None:
        bill = f"_ON = True\n{BILL}\n\nif {guard}:\n    bill(1)\n"
        assert not scan(tmp_path, rate=RATE, bill=bill)

    def test_a_comprehension_variable_is_no_clash(self, tmp_path: Path) -> None:
        rate = f"_A = [x for x in (1, 2)]\n\n\n{RATE}"
        bill = f"{BILL}\n\n_B = [x for x in (3, 4)]\n"
        assert scan(tmp_path, rate=rate, bill=bill) == MISPLACED

    def test_a_very_long_expression_is_read(self, tmp_path: Path) -> None:
        long = "LONG = " + " + ".join(["1"] * 700) + "\n"
        found = scan(
            tmp_path,
            rate=RATE,
            bill=f"{BILL}\n\n{long}",
            table=long,
            user="from .table import *\n",
        )
        assert found == MISPLACED

    def test_another_condition_on_the_name_is_no_script(self, tmp_path: Path) -> None:
        rate = f'{RATE}\n\nif __name__ == "pkg.rate":\n    _LOUD = True\n'
        assert scan(tmp_path, rate=rate, bill=BILL) == MISPLACED

    def test_a_class_its_user_only_names_in_hints_is_misplaced(
        self, tmp_path: Path
    ) -> None:
        bill = (
            "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
            "    from .rate import Rate\n\n\n"
            "def bill(rate: 'Rate'):\n    return rate.of(5)\n"
        )
        assert scan(tmp_path, rate=RATE, bill=bill) == MISPLACED

    def test_a_class_that_names_its_user_in_a_hint_can_move(
        self, tmp_path: Path
    ) -> None:
        hint = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
        rate = f"{hint}    from .bill import Bill\n\n\n{RATE}"
        bill = f"{BILL}\n\nclass Bill:\n    pass\n"
        assert ("misplaced-class", "Rate") in scan(tmp_path, rate=rate, bill=bill)

    def test_a_name_two_imports_give_two_meanings_blocks_the_move(
        self, tmp_path: Path
    ) -> None:
        kept = "loads = staticmethod(loads)\n"
        rate = f"from json import loads\n\n{kept}\n\n{RATE}"
        bill = f"from marshal import loads\n{BILL}\n\n{kept}"
        assert not scan(tmp_path, rate=rate, bill=bill)

    def test_a_name_one_defines_and_the_other_imports_blocks_the_move(
        self, tmp_path: Path
    ) -> None:
        rate = f"{RATE}\n\ndef _scale(n):\n    return n + 1\n"
        bill = f"from .other import _scale\n{BILL}"
        other = "def _scale(n):\n    return n * 100\n"
        assert not scan(tmp_path, rate=rate, bill=bill, other=other)

    def test_a_module_run_as_a_script_keeps_its_class(self, tmp_path: Path) -> None:
        rate = RATE + '\n\nif __name__ == "__main__":\n    print(Rate(1))\n'
        assert not scan(tmp_path, rate=rate, bill=BILL)

    def test_what_a_condition_imports_counts(self, tmp_path: Path) -> None:
        extra = "from .low import Low\n\nif Low:\n    KIND = Low\n"
        low = "from .bill import bill\n\n\nclass Low: ...\n\n\nLow.of = bill\n"
        found = scan(tmp_path, rate=f"{extra}\n\n{RATE}", bill=BILL, low=low)
        assert not MISPLACED & found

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

    @pytest.mark.parametrize(
        "bodies",
        [
            ("[up(self)]", "[down(self), 1]", "[self.go()]"),
            ('{"a": self.a}', '{"b": self.b}', '{"c": self.c}'),
            ("[send()]", "[launch(), 1]", "[stop()]"),
            ("[os.getcwd()]", "[time.time()]", "[shutil.which('x')]"),
            ("[now().year]", "[now().month]", "[now().isoweekday()]"),
            ("[Spec('a').up()]", "[Spec('a').down()]", "[Spec('a').left()]"),
        ],
        ids=["calls", "fields", "functions", "library", "results", "methods"],
    )
    def test_code_in_a_collection_is_not_data(
        self, tmp_path: Path, bodies: tuple[str, ...]
    ) -> None:
        text = "\n\n".join(
            f"class C{n}:\n    def run(self):\n        return {body}\n"
            for n, body in enumerate(bodies)
        )
        assert not {r for r, _ in scan(tmp_path, runs=text)} & {"near-copy"}

    def test_classes_named_in_a_collection_are_data(self, tmp_path: Path) -> None:
        body = "class C{0}:\n    _ALL = (K{0}, Kind.A{0})\n\n    def all(self):\n"
        texts = [body.format(n) + "        return self._ALL\n" for n in range(3)]
        found = scan(tmp_path, runs="\n\n".join(texts))
        assert {("near-copy", f"C{n}") for n in range(3)} <= found

    def test_a_table_of_one_function_is_data(self, tmp_path: Path) -> None:
        tables = (
            "re.compile('a')",
            "re.compile('b'), re.compile('c')",
            "re.compile('')",
        )
        body = (
            "import re\n\n\nclass C{n}:\n    PATTERNS = [{t}]\n\n"
            "    def match(self, text):\n"
            "        return [p.findall(text) for p in self.PATTERNS]\n\n"
            "    def has(self, text):\n        return bool(self.match(text))\n"
        )
        modules = {f"c{n}": body.format(n=n, t=t) for n, t in enumerate(tables)}
        found = scan(tmp_path, **modules)
        assert {("near-copy", f"C{n}") for n in range(3)} <= found

    def test_one_constant_reads_like_several(self, tmp_path: Path) -> None:
        body = (
            "class C{n}:\n    def matches(self, path):\n"
            "        return path.lower().endswith({ends})\n\n"
            "    def label(self, path):\n        return path.strip().title()\n"
        )
        ends = ("'.py'", "'.go'", "('.js', '.ts')")
        modules = {f"c{n}": body.format(n=n, ends=e) for n, e in enumerate(ends)}
        found = scan(tmp_path, **modules)
        assert {("near-copy", f"C{n}") for n in range(3)} <= found

    def test_a_table_built_from_classes_is_data(self, tmp_path: Path) -> None:
        body = "class C{0}:\n    @staticmethod\n    def specs():\n        return "
        rows = (
            "[Spec('a', A().run)]",
            "[Spec('b', B, make=build_b), Tree.spec()]",
            "[*C0.specs()]",
        )
        texts = [body.format(n) + f"{row}\n" for n, row in enumerate(rows)]
        found = scan(tmp_path, runs="\n\n".join(texts))
        assert {("near-copy", f"C{n}") for n in range(3)} <= found

    def test_classes_of_different_metaclasses_are_not_copies(
        self, tmp_path: Path
    ) -> None:
        text = "\n\n".join(
            f"class C{n}(metaclass=M{n}):\n    def run(self):\n        return 1\n"
            for n in range(3)
        )
        assert not {r for r, _ in scan(tmp_path, runs=text)} & {"near-copy"}

    def test_a_copy_in_the_init_of_a_package_is_in_that_package(
        self, tmp_path: Path
    ) -> None:
        found = scan(
            tmp_path,
            kinds____init__=KINDS.format(name="Leaf"),
            kinds__box=KINDS.format(name="Box"),
            kinds__menu=KINDS.format(name="Menu"),
        )
        assert {s for r, s in found if r == "near-copy"} == {
            "LeafKinds",
            "BoxKinds",
            "MenuKinds",
        }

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
            "def big[T: Cache](x: T) -> T:\n    return x\n",
            "class Box[T: Cache]:\n    pass\n",
            '__all__ = ["Cache"]\n\n\ndef get():\n    return Cache().a()\n',
        ],
        ids=[
            "returned",
            "quoted",
            "annotated",
            "listed",
            "alias",
            "base",
            "bound",
            "box",
            "all",
        ],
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

    @pytest.mark.parametrize(
        ("api", "found"),
        [
            ("from .cache import Cache\n", set()),
            ('from .cache import Cache\n\n__all__ = ["Cache"]\n', set()),
            ("from .cache import *\n", set()),
            ("from .cache import get\n", {("too-visible", "Cache")}),
        ],
        ids=["imported", "listed", "star", "left-out"],
    )
    def test_a_star_import_offers_what_its_module_exports(
        self, tmp_path: Path, api: str, found: set[tuple[str, str]]
    ) -> None:
        text = HELD + "\n\ndef get():\n    return Cache().a()\n"
        offer = "from .api import *\n"
        assert scan(tmp_path, __init__=offer, cache=text, api=api) == found

    def test_modules_that_star_import_each_other_are_read_once(
        self, tmp_path: Path
    ) -> None:
        count = 9
        stars = "".join(f"from .m{n} import *\n" for n in range(count))
        held = HELD + "\n\ndef get():\n    return Cache().a()\n"
        modules = {f"m{n}": stars for n in range(count)}
        start = time.monotonic()
        found = scan(tmp_path, __init__=stars, **{**modules, "m0": stars + held})
        assert not found
        assert time.monotonic() - start < 10

    def test_a_list_extended_by_a_call_is_read(self, tmp_path: Path) -> None:
        listed = "__all__ = ['get']\n__all__.extend(['other'])\n"
        used = "\n\ndef get():\n    held = Cache()\n    return held.a() + held.b()\n"
        api = f"{listed}{HELD}{used}\n\ndef other():\n    return 1\n"
        found = scan(tmp_path, api=api, user="from .api import *\n")
        assert ("too-visible", "Cache") in found

    def test_a_list_a_call_builds_is_computed(self, tmp_path: Path) -> None:
        listed = "__all__: list[str] = []\n__all__.extend('Rate Other'.split())\n"
        bill = BILL.replace("import Rate", "import *")
        assert scan(tmp_path, rate=f"{listed}\n\n{RATE}", bill=bill) == MISPLACED

    def test_a_star_import_does_not_offer_what_all_leaves_out(
        self, tmp_path: Path
    ) -> None:
        text = '__all__ = ["get"]\n' + HELD + "\n\ndef get():\n    return Cache().a()\n"
        found = scan(tmp_path, __init__="from .cache import *\n", cache=text)
        assert found == {("too-visible", "Cache")}

    @pytest.mark.parametrize(
        "text",
        ["-" * 6000, "a" + ".b" * 3000, "0x1for x in y", "\\d"],
        ids=["dashes", "dots", "number", "escape"],
    )
    def test_a_string_that_is_no_annotation_is_passed_over(
        self, tmp_path: Path, text: str, recwarn: pytest.WarningsRecorder
    ) -> None:
        assert not scan(tmp_path, cache=f"RULER = {text!r}\n")
        assert not recwarn.list

    def test_a_class_nothing_uses_is_not_judged(self, tmp_path: Path) -> None:
        assert not scan(tmp_path, cache=HELD)


def test_a_good_small_class_is_not_flagged(tmp_path: Path) -> None:
    use = "from .port import Port\n\n\ndef {0}(n):\n    return Port(n)\n"
    found = scan(tmp_path, port=PORT, a=use.format("a"), b=use.format("b"))
    assert not found


def sized(code: str, lines: int) -> str:
    """Return ``code`` padded with constants to ``lines`` code lines."""
    held = sum(1 for line in code.splitlines() if line.strip())
    return code + "".join(f"x{n} = {n}\n" for n in range(lines - held))


class TestMisplacedClassAndModuleSize:
    """A class split out to meet ``module_size`` is not sent back (PL-2575)."""

    RATE_60 = RATE + "".join(f"\n    k{n} = {n}" for n in range(51)) + "\n"

    def test_the_sizes_are_the_ones_the_oo_gate_counts(self) -> None:
        rate, bill = self.RATE_60, sized(BILL, 380)
        counted = [code_lines(text, ast.parse(text)) for text in (rate, bill)]
        assert counted == [60, 380]

    def test_a_class_split_from_a_380_line_user_stays(self, tmp_path: Path) -> None:
        assert not scan(tmp_path, rate=self.RATE_60, bill=sized(BILL, 380))

    def test_the_same_class_beside_a_100_line_user_is_misplaced(
        self, tmp_path: Path
    ) -> None:
        assert scan(tmp_path, rate=self.RATE_60, bill=sized(BILL, 100)) == MISPLACED

    def test_a_merge_that_would_fill_the_user_to_the_limit_is_not_asked_for(
        self, tmp_path: Path
    ) -> None:
        """Over 90% of the size target leaves no room for the next change."""
        assert not scan(tmp_path, rate=self.RATE_60, bill=sized(BILL, 301))

    def test_a_merge_that_leaves_a_tenth_of_the_limit_is_asked_for(
        self, tmp_path: Path
    ) -> None:
        assert scan(tmp_path, rate=self.RATE_60, bill=sized(BILL, 300)) == MISPLACED

    def test_the_finding_says_how_long_the_two_modules_are_together(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "pkg"
        root.mkdir()
        (root / "rate.py").write_text(self.RATE_60)
        (root / "bill.py").write_text(sized(BILL, 100))
        rows = json.loads(design_json(root))["findings"]
        assert [r["detail"] for r in rows if r["rule"] == "misplaced-class"] == [
            (
                "alone in its module, and only bill uses it; "
                "together they are 160 code lines, limit 400"
            )
        ]

    def test_a_user_already_too_complex_takes_no_class(self, tmp_path: Path) -> None:
        arms = "".join(f"    if n == {n}:\n        return {n}\n" for n in range(12))
        bill = f"{BILL}\n\ndef choose(n):\n{arms}"
        assert not scan(tmp_path, rate=RATE, bill=bill)
