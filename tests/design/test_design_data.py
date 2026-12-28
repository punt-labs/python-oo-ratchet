"""Syntactic data-placement rules through the public advisory scanner."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.design_runs import design_json

RULES = {"envied-data", "feature-envy", "data-clump", "misplaced-function"}
MODEL = (
    "from dataclasses import dataclass\n@dataclass\n"
    "class Item:\n a: int\n b: int\n c: int\n"
)


def scan(
    tmp_path: Path, sources: dict[str, str], config: str = ""
) -> list[dict[str, object]]:
    root = tmp_path / "pkg"
    root.mkdir(exist_ok=True)
    (root / "__init__.py").write_text("")
    for name, source in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    if config:
        (tmp_path / "pyproject.toml").write_text(config)
    report = json.loads(design_json(root))
    return [row for row in report["findings"] if row["rule"] in RULES]


def symbols(rows: list[dict[str, object]], rule: str) -> set[str]:
    return {str(row["symbol"]) for row in rows if row["rule"] == rule}


@pytest.mark.parametrize(
    "function",
    [
        "def consume(x: Item):\n return x.a + x.b",
        "def consume():\n x: Item = unknown()\n return x.a + x.b",
        "def consume():\n x = Item()\n return x.a + x.b",
    ],
)
def test_envied_receiver_sources(tmp_path: Path, function: str) -> None:
    rows = scan(
        tmp_path,
        {"model.py": MODEL, "consumer.py": "from .model import Item\n" + function},
    )
    assert symbols(rows, "envied-data") == {"Item"}


@pytest.mark.parametrize(
    "body",
    [
        "x = Item()\n x = Item()\n return x.a + x.b + x.c",
        "x: Item = Item()\n x = unknown()\n return x.a + x.b + x.c",
        "x = factory()\n return x.a + x.b + x.c",
        "x = Item()\n y = x\n return y.a + y.b + y.c",
        "def nested(x: Item):\n  return x.a + x.b + x.c\n return 0",
    ],
)
def test_no_inferred_or_reassigned_receivers(tmp_path: Path, body: str) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL,
            "consumer.py": "from .model import Item\ndef consume():\n " + body,
        },
    )
    if "nested" not in body:
        assert symbols(rows, "envied-data") == set()
        assert symbols(rows, "feature-envy") == set()
    else:
        assert symbols(rows, "feature-envy") == {"consume.nested"}


@pytest.mark.parametrize(
    "declaration",
    [
        "from typing import NamedTuple\nclass Item(NamedTuple):\n a: int\n b: int",
        "import attrs\n@attrs.define\nclass Item:\n a: int\n b: int",
        "class Item:\n __slots__ = ('a', 'b')",
    ],
)
def test_data_class_shapes(tmp_path: Path, declaration: str) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": declaration,
            "consumer.py": (
                "from .model import Item\ndef read(x: Item): return x.a + x.b"
            ),
        },
    )
    assert symbols(rows, "envied-data") == {"Item"}


@pytest.mark.parametrize(
    "accessors",
    [
        "",
        " @total.setter\n def total(self, value): self.a = value\n",
        " @total.deleter\n def total(self): del self.a\n",
        (
            " @total.setter\n def total(self, value): self.a = value\n"
            " @total.deleter\n def total(self): del self.a\n"
        ),
    ],
)
@pytest.mark.parametrize("behavior", [False, True])
def test_envied_data_property_accessors(
    tmp_path: Path, accessors: str, *, behavior: bool
) -> None:
    declaration = (
        MODEL + " @property\n def total(self): return self.a + self.b\n" + accessors
    )
    if behavior:
        declaration += " def adjust(self, value): self.a += value\n"
    rows = scan(
        tmp_path,
        {
            "model.py": declaration,
            "consumer.py": (
                "from .model import Item\ndef read(x: Item): return x.a + x.b"
            ),
        },
    )
    assert symbols(rows, "envied-data") == (set() if behavior else {"Item"})


@pytest.mark.parametrize(
    "declaration",
    [
        MODEL + " def total(self): return self.a + self.b",
        "class Item:\n a: int\n b: int",
    ],
)
def test_behavior_and_ordinary_classes_not_envied_data(
    tmp_path: Path, declaration: str
) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": declaration,
            "consumer.py": (
                "from .model import Item\ndef read(x: Item): return x.a + x.b"
            ),
        },
    )
    assert symbols(rows, "envied-data") == set()


def test_same_module_and_single_field_not_envied(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL + "def read(x: Item): return x.a + x.b\n",
            "consumer.py": (
                "from .model import Item\ndef read(x: Item): return x.a + x.a"
            ),
        },
    )
    assert symbols(rows, "envied-data") == set()


@pytest.mark.parametrize(
    "source,expected",
    [
        ("def read(x: Item): return x.a + x.b + x.c", {"read"}),
        (
            "class Reader:\n def read(self, x: Item): return x.a + x.b + x.c + self.a",
            {"Reader.read"},
        ),
        (
            (
                "class Reader:\n def read(self, x: Item):\n"
                "  return x.a + x.b + x.c + self.a + self.b + self.c"
            ),
            set(),
        ),
        (
            (
                "class Reader:\n @classmethod\n"
                " def from_wire(cls, x: Item): return x.a + x.b + x.c"
            ),
            set(),
        ),
        (
            (
                "class Reader:\n @staticmethod\n"
                " def from_wire(x: Item): return x.a + x.b + x.c"
            ),
            {"Reader.from_wire"},
        ),
        ("def read(x: Item):\n x.c = 0\n return x.a + x.b + x.a", set()),
        ("def read(x): return x.a + x.b + x.c", set()),
        ("def read(x: Item):\n x = Item()\n return x.a + x.b + x.c", set()),
    ],
)
def test_feature_envy_threshold_and_exemptions(
    tmp_path: Path, source: str, expected: set[str]
) -> None:
    rows = scan(
        tmp_path,
        {"model.py": MODEL, "consumer.py": "from .model import Item\n" + source},
    )
    assert symbols(rows, "feature-envy") == expected


def test_project_aliases_forward_annotations_and_reexports(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL,
            "exports.py": "from .model import Item as Record",
            "consumer.py": (
                "from .exports import Record as Value\n"
                "def read(x: 'Value'): return x.a + x.b + x.c"
            ),
        },
    )
    assert symbols(rows, "envied-data") == {"Item"}
    assert symbols(rows, "feature-envy") == {"read"}


def test_clump_prunes_infrequent_names_before_pairwise_intersection(
    tmp_path: Path,
) -> None:
    source = "\n".join(
        f"class {name}:\n" + "\n".join(f" {field}: int" for field in fields)
        for name, fields in [("A", "abcdxy"), ("B", "abcdxz"), ("C", "abcdyz")]
    )
    rows = [
        row
        for row in scan(tmp_path, {"records.py": source})
        if row["rule"] == "data-clump"
    ]
    assert {row["symbol"] for row in rows} == {"A", "B", "C"}
    assert [row["detail"] for row in rows] == ["a, b, c, d"] * 3


@pytest.mark.parametrize("decorator", ["overload", "typing.overload"])
@pytest.mark.parametrize("prefix", ["def", "async def"])
def test_clump_excludes_overload_stubs(
    tmp_path: Path, decorator: str, prefix: str
) -> None:
    source = "\n".join(
        f"@{decorator}\n{prefix} make(a: int,b: int,c: int,d: int): ..."
        for _ in range(3)
    )
    assert not symbols(scan(tmp_path, {"api.py": source}), "data-clump")


@pytest.mark.parametrize("base", ["Protocol", "typing.Protocol", "Protocol[T]"])
def test_clump_excludes_protocol_methods(tmp_path: Path, base: str) -> None:
    source = "\n".join(
        f"class {name}({base}):\n def send(self,a:int,b:int,c:int,d:int): ..."
        for name in ("A", "B", "C")
    )
    assert not symbols(scan(tmp_path, {"ports.py": source}), "data-clump")


@pytest.mark.parametrize("extra_owner", ["", "def external(a,b,c,d): pass"])
def test_clump_class_and_methods_cannot_support_each_other(
    tmp_path: Path, extra_owner: str
) -> None:
    source = (
        "class Record:\n a:int\n b:int\n c:int\n d:int\n"
        " def __init__(self,a,b,c,d): pass\n"
        " def __new__(cls,a,b,c,d): pass\n"
        " @classmethod\n def create(cls,a,b,c,d): pass\n" + extra_owner
    )
    assert not symbols(scan(tmp_path, {"records.py": source}), "data-clump")


def test_clump_reports_each_class_family_once(tmp_path: Path) -> None:
    source = "\n".join(
        f"class {name}:\n a:int\n b:int\n c:int\n d:int\n"
        " def __init__(self,a,b,c,d): pass\n"
        " @classmethod\n def create(cls,a,b,c,d): pass\n"
        for name in ("A", "B", "C")
    )
    rows = [
        r for r in scan(tmp_path, {"records.py": source}) if r["rule"] == "data-clump"
    ]
    assert [r["symbol"] for r in rows] == ["A", "B", "C"]


def test_clump_does_not_union_separate_signatures_in_class_family(
    tmp_path: Path,
) -> None:
    source = (
        "class A:\n def first(self,a,b): pass\n def second(self,c,d): pass\n"
        "class B:\n a:int\n b:int\n c:int\n d:int\n"
        "class C:\n a:int\n b:int\n c:int\n d:int\n"
    )
    assert not symbols(scan(tmp_path, {"records.py": source}), "data-clump")


@pytest.mark.parametrize("complement", [False, True], ids=["one-extra", "all-but-one"])
def test_clump_adversarial_thirty_owners_under_one_second(
    tmp_path: Path, *, complement: bool
) -> None:
    root = tmp_path / "pkg"
    root.mkdir()
    extras = {f"extra_{i}" for i in range(30)}
    classes = []
    for i, extra in enumerate(sorted(extras)):
        fields = {"a", "b", "c", "d"} | (extras - {extra} if complement else {extra})
        classes.append(
            f"class Owner{i}:\n" + "\n".join(f" {name}: int" for name in sorted(fields))
        )
    (root / "records.py").write_text("\n".join(classes))
    code = (
        "import sys\nfrom pathlib import Path\n"
        "from tests.design_runs import design_json\n"
        "print(design_json(Path(sys.argv[1])))"
    )
    start = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-c", code, str(root)],
        capture_output=True,
        text=True,
        timeout=1,
        check=True,
    )
    assert time.monotonic() - start < 1
    rows = [
        r for r in json.loads(result.stdout)["findings"] if r["rule"] == "data-clump"
    ]
    assert len(rows) == (0 if complement else 30)
    assert all(r["detail"] == "a, b, c, d" for r in rows)


def test_clump_keeps_subsets_with_different_owners(tmp_path: Path) -> None:
    source = (
        "class A:\n a:int\n b:int\n c:int\n d:int\n e:int\n"
        "class B(A):\n a:int\n b:int\n c:int\n d:int\n e:int\n"
        "class C(B):\n a:int\n b:int\n c:int\n d:int\n e:int\n"
        "class D:\n a:int\n b:int\n c:int\n d:int"
    )
    rows = [
        row
        for row in scan(tmp_path, {"records.py": source})
        if row["rule"] == "data-clump"
    ]
    assert len(rows) == 6
    assert sum(row["detail"] == "a, b, c, d, e" for row in rows) == 3
    assert sum(row["detail"] == "a, b, c, d; D holds them" for row in rows) == 3


HOLDER = "class A:\n a:int\n b:int\n c:int\n d:int\n"
SPREAD = "def first(a,b,c,d): pass\nclass Service:\n def second(self,a,b,c,d): pass\n"


def test_clump_names_the_signatures_and_not_the_class_that_holds_the_names(
    tmp_path: Path,
) -> None:
    """The class whose fields are the shared names is the cure, not the smell."""
    rows = [
        row
        for row in scan(tmp_path, {"data.py": HOLDER + SPREAD})
        if row["rule"] == "data-clump"
    ]
    assert {row["symbol"] for row in rows} == {"first", "Service.second"}
    assert {row["detail"] for row in rows} == {"a, b, c, d; A holds them"}


@pytest.mark.parametrize("ctor", ["__init__", "__new__"])
def test_clump_knows_a_class_that_keeps_the_names_in_private_fields(
    tmp_path: Path, ctor: str
) -> None:
    """A class built from exactly the names holds them, whatever it calls them."""
    receiver = "self" if ctor == "__init__" else "cls"
    private = (
        "class A:\n _a: int\n _b: int\n _c: int\n _d: int\n"
        f" def {ctor}({receiver}, a, b, c, d): pass\n"
    )
    rows = [
        row
        for row in scan(tmp_path, {"data.py": private + SPREAD})
        if row["rule"] == "data-clump"
    ]
    assert {row["symbol"] for row in rows} == {"first", "Service.second"}
    assert {row["detail"] for row in rows} == {"a, b, c, d; A holds them"}


def clumps(tmp_path: Path, source: str) -> dict[str, str]:
    rows = scan(tmp_path, {"data.py": source + SPREAD})
    found = [r for r in rows if r["rule"] == "data-clump"]
    return {str(r["symbol"]): str(r["detail"]) for r in found}


def test_clump_finds_the_constructor_behind_an_earlier_method(tmp_path: Path) -> None:
    source = (
        "class A:\n def apply(self, a, b, c, d): pass\n"
        " def __init__(self, a, b, c, d): pass\n"
    )
    held = "a, b, c, d; A holds them"
    assert clumps(tmp_path, source) == {"first": held, "Service.second": held}


def test_clump_finds_the_constructor_of_a_class_with_more_fields(
    tmp_path: Path,
) -> None:
    source = (
        "class A:\n a: int\n b: int\n c: int\n d: int\n e: int\n"
        " def __init__(self, a, b, c, d): pass\n"
    )
    held = "a, b, c, d; A holds them"
    assert clumps(tmp_path, source) == {"first": held, "Service.second": held}


def test_clump_does_not_take_a_nested_function_for_a_constructor(
    tmp_path: Path,
) -> None:
    source = "def build():\n def __init__(a, b, c, d): pass\n"
    found = clumps(tmp_path, source)
    assert set(found.values()) == {"a, b, c, d"}
    assert len(found) == 3


def test_clump_reports_a_larger_class_beside_the_one_that_holds_the_names(
    tmp_path: Path,
) -> None:
    source = HOLDER + "class Wide:\n a:int\n b:int\n c:int\n d:int\n e:int\n" + SPREAD
    assert symbols(scan(tmp_path, {"data.py": source}), "data-clump") == {
        "Wide",
        "first",
        "Service.second",
    }


def test_clump_reports_two_classes_that_both_hold_the_names(tmp_path: Path) -> None:
    """Two classes with the same fields repeat each other: neither is the cure."""
    twin = HOLDER.replace("class A", "class B")
    source = HOLDER + twin + "def first(a,b,c,d): pass\n"
    rows = [
        row
        for row in scan(tmp_path, {"data.py": source})
        if row["rule"] == "data-clump"
    ]
    assert {row["symbol"] for row in rows} == {"A", "B", "first"}
    assert {row["detail"] for row in rows} == {"a, b, c, d"}


@pytest.mark.parametrize(
    "source",
    [
        "def a(w,x,y,z): pass\ndef b(w,x,y,z): pass",
        "def a(x,y,z): pass\ndef b(x,y,z): pass\ndef c(x,y,z): pass",
    ],
)
def test_clump_minima(tmp_path: Path, source: str) -> None:
    assert symbols(scan(tmp_path, {"data.py": source}), "data-clump") == set()


@pytest.mark.parametrize(
    "source,expected",
    [
        ("def read(x: Item): return x.a", {"read"}),
        ("def read(x: Item): return 0", set()),
        ("def read(n: int) -> Item:\n x = Item()\n return Item(x.a, x.b, n)", {"read"}),
        ("def read(n: int) -> Item: return Item()", set()),
        ("def create_item(x: Item) -> Item: return x", set()),
        ("def _read(x: Item): return x.a", set()),
        ("class Reader:\n def read(self, x: Item): return x.a", set()),
        ("def read(x: 'broken['): return 0", set()),
    ],
)
def test_misplaced_function(tmp_path: Path, source: str, expected: set[str]) -> None:
    rows = scan(
        tmp_path,
        {"model.py": MODEL, "consumer.py": "from .model import Item\n" + source},
    )
    assert symbols(rows, "misplaced-function") == expected


def test_misplaced_function_must_use_its_first_argument(tmp_path: Path) -> None:
    source = (
        "from .model import Item\n"
        "def passed(x: Item): return str(x)\n"
        "def kept(x: Item): return [x]\n"
        "def used(x: Item): return x.a\n"
        "def called(x: Item): return x.total()\n"
        "def wrote(x: Item): x.a = 0\n"
        "def later(x: Item): return lambda: x.a\n"
    )
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "misplaced-function") == {"used", "called", "wrote", "later"}


@pytest.mark.parametrize(
    "port",
    [
        "from typing import Protocol\nclass Port(Protocol):\n def open(self): ...\n",
        "from abc import ABC\nclass Port(ABC):\n def open(self): return 1\n",
        (
            "from abc import abstractmethod\nclass Port:\n"
            " @abstractmethod\n def open(self): ...\n"
        ),
    ],
)
def test_misplaced_function_is_not_placed_on_an_interface(
    tmp_path: Path, port: str
) -> None:
    source = "from .ports import Port\ndef run(p: Port): return p.open()\n"
    rows = scan(tmp_path, {"ports.py": port, "consumer.py": source})
    assert symbols(rows, "misplaced-function") == set()


def test_misplaced_function_is_not_placed_where_it_would_import_in_a_circle(
    tmp_path: Path,
) -> None:
    """``Item`` cannot hold a function using a class whose module imports it."""
    sources = {
        "model.py": MODEL,
        "rules.py": (
            "from .model import Item\n"
            "class Rule:\n def check(self, x: Item): return x.a\n"
        ),
        "plain.py": "class Plain:\n def check(self, n): return n\n",
        "typed.py": (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n from .model import Item\n"
            "class Typed:\n def check(self, x: 'Item'): return 1\n"
        ),
        "consumer.py": (
            "from .model import Item\nfrom .rules import Rule\n"
            "from .plain import Plain\nfrom .typed import Typed\n"
            "def circular(x: Item): return Rule().check(x) + x.a\n"
            "def movable(x: Item): return Plain().check(x.a)\n"
            "def typed(x: Item): return Typed().check(x) + x.a\n"
            "def noted(x: Item, rule: Rule) -> Rule: return x.a\n"
        ),
    }
    rows = scan(tmp_path, sources)
    assert symbols(rows, "misplaced-function") == {"movable", "typed", "noted"}


def test_misplaced_function_circle_through_a_module_import_or_a_return_type(
    tmp_path: Path,
) -> None:
    sources = {
        "model.py": MODEL,
        "rules.py": (
            "from . import model\n"
            "class Rule:\n def check(self, x: model.Item): return x.a\n"
        ),
        "consumer.py": (
            "from .model import Item\nfrom .rules import Rule\n"
            "def by_module(x: Item): return Rule().check(x) + x.a\n"
            "def by_return(n: int) -> Item:\n"
            " x = Item()\n return Item(x.a, Rule().check(x), n)\n"
            "def returned(n: int) -> Item:\n x = Item()\n return Item(x.a, x.b, n)\n"
        ),
    }
    rows = scan(tmp_path, sources)
    assert symbols(rows, "misplaced-function") == {"returned"}


CONSUMER = (
    "from .model import Item\nfrom .rules import Rule\n"
    "def f(x: Item): return Rule().check(x) + x.a\n"
)


@pytest.mark.parametrize(
    "rules,expected",
    [
        (
            (
                "from typing import TYPE_CHECKING\n"
                "if TYPE_CHECKING:\n from .model import Item\n"
                "class Rule:\n def check(self, x):\n"
                "  from .model import Item\n  return isinstance(x, Item)\n"
            ),
            {"f"},
        ),
        (
            "from .model import Other\nclass Rule:\n def check(self, x): return 1\n",
            set(),
        ),
        ("from .model import *\nclass Rule:\n def check(self, x): return 1\n", set()),
        ("import pkg.model\nclass Rule:\n def check(self, x): return 1\n", set()),
    ],
)
def test_misplaced_function_circle_is_decided_by_the_module_an_import_loads(
    tmp_path: Path, rules: str, expected: set[str]
) -> None:
    sources = {
        "model.py": MODEL + "class Other:\n pass\n",
        "rules.py": rules,
        "consumer.py": CONSUMER,
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == expected


def test_misplaced_function_circle_through_a_chain_of_imports(tmp_path: Path) -> None:
    sources = {
        "model.py": MODEL,
        "bridge.py": "from .model import Item\nLIMIT = Item\n",
        "rules.py": "from . import bridge\nclass Rule:\n def check(self, x): 1\n",
        "consumer.py": CONSUMER,
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


@pytest.mark.parametrize(
    "beside,body",
    [
        ("LIMIT = 2\n", "return x.a + LIMIT"),
        ("def twice(n): return n * 2\n", "return twice(x.a)"),
        ("class Helper:\n def run(self, n): return n\n", "return Helper().run(x.a)"),
        ("try:\n LIMIT = 2\nexcept ValueError:\n LIMIT = 0\n", "return x.a + LIMIT"),
        ("COUNT = 0\n", "global COUNT\n COUNT += x.a\n return x.b"),
    ],
    ids=["a constant", "a function", "a class", "a name under try", "a global write"],
)
def test_misplaced_function_using_a_name_of_its_module_would_import_it_back(
    tmp_path: Path, beside: str, body: str
) -> None:
    """``model`` would import ``consumer``, which imports ``model``."""
    consumer = f"from .model import Item\n{beside}def f(x: Item):\n {body}\n"
    sources = {"model.py": MODEL, "consumer.py": consumer}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


HINTED = (
    "from __future__ import annotations\n"
    "from typing import TYPE_CHECKING\n"
    "if TYPE_CHECKING:\n from .model import Item\n"
)


@pytest.mark.parametrize(
    "imports,expected",
    [("from . import bridge\n", set()), ("", {"f"})],
    ids=["its module loads the class's module through another", "it never loads it"],
)
def test_misplaced_function_import_back_is_a_circle_only_when_the_class_is_loaded(
    tmp_path: Path, imports: str, expected: set[str]
) -> None:
    """``consumer`` imports ``bridge``, which imports ``model``."""
    consumer = f"{HINTED}{imports}LIMIT = 2\ndef f(x: Item): return x.a + LIMIT\n"
    sources = {
        "model.py": MODEL,
        "bridge.py": "from .model import Item\n",
        "consumer.py": consumer,
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == expected


@pytest.mark.parametrize(
    "body",
    [
        "return x.a",
        "LIMIT = x.b\n return x.a + LIMIT",
        "total: LIMIT = x.a\n return total",
        "return x.a + f(x)",
    ],
    ids=["no name", "a local of the same name", "an annotation only", "itself"],
)
def test_misplaced_function_needing_nothing_of_its_module_is_reported(
    tmp_path: Path, body: str
) -> None:
    consumer = f"from .model import Item\nLIMIT = int\ndef f(x: Item):\n {body}\n"
    sources = {"model.py": MODEL, "consumer.py": consumer}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


def _hinted(module: str, imports: str = "", used: str = "L") -> str:
    """Return a module that names ``Item`` of ``module`` only in an annotation."""
    hint = HINTED.replace(".model", module)
    return f"{hint}{imports}L = 2\ndef f(x: Item): return x.a + {used}\n"


@pytest.mark.parametrize(
    "sources,expected",
    [
        (
            {
                "model.py": MODEL,
                "s/__init__.py": "from .runner import run\n",
                "s/runner.py": "from ..model import Item\ndef run(): return Item\n",
                "s/consumer.py": _hinted("..model"),
            },
            set(),
        ),
        (
            {
                "a/__init__.py": "from .model import Item\n",
                "a/model.py": MODEL,
                "a/other.py": "V = 1\n",
                "consumer.py": _hinted(".a.model", "from .a.other import V\n"),
            },
            set(),
        ),
        (
            {
                "model.py": MODEL,
                "a/__init__.py": "from ..model import Item\n",
                "a/other.py": "V = 1\n",
                "consumer.py": _hinted(".model", "from .a.other import V\n", "V"),
            },
            set(),
        ),
        (
            {
                "__init__.py": "from .model import Item\n",
                "model.py": MODEL,
                "consumer.py": _hinted(".model"),
            },
            {"f"},
        ),
        (
            {
                "a/__init__.py": "from .model import Item\n",
                "a/model.py": MODEL,
                "a/other.py": "V = 1\n",
                "consumer.py": _hinted(".a.model", "from .a.other import V\n", "V"),
            },
            {"f"},
        ),
    ],
    ids=[
        "the package of the function's module",
        "the package of a module it imports, around the class",
        "the package of a module the function takes along",
        "a package around both is already loading",
        "a package around the class and what the function takes is loading",
    ],
)
def test_misplaced_function_circle_through_a_parent_package(
    tmp_path: Path, sources: dict[str, str], expected: set[str]
) -> None:
    assert symbols(scan(tmp_path, sources), "misplaced-function") == expected


@pytest.mark.parametrize(
    "beside",
    [
        "def init():\n global CACHE\n CACHE = 5\ninit()\n",
        "match (1, 2):\n case (CACHE, M): pass\n",
        "match [1]:\n case [*CACHE]: pass\n",
        "match {}:\n case {**CACHE}: pass\n",
        "IDS = [n for n in range(3) if (CACHE := n)]\n",
    ],
    ids=["global elsewhere", "match as", "match star", "match rest", "walrus inside"],
)
def test_misplaced_function_name_its_module_binds_indirectly_is_its_own(
    tmp_path: Path, beside: str
) -> None:
    consumer = f"from .model import Item\n{beside}def f(x: Item): return x.a + CACHE\n"
    sources = {"model.py": MODEL, "consumer.py": consumer}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


def test_misplaced_function_comprehension_variable_is_no_name_of_its_module(
    tmp_path: Path,
) -> None:
    """``f`` calls the builtin ``id``."""
    consumer = (
        "from .model import Item\nIDS = [id for id in range(3)]\n"
        "def f(x: Item): return id(x.a)\n"
    )
    sources = {"model.py": MODEL, "consumer.py": consumer}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


def test_misplaced_function_in_the_class_module_makes_no_new_circle(
    tmp_path: Path,
) -> None:
    sources = {
        "model.py": (
            "from . import rules\n"
            + MODEL
            + "def g(x: Item): return rules.Rule().check(x) + x.a\n"
        ),
        "rules.py": "from . import model\nclass Rule:\n def check(self, x): return 1\n",
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"g"}


@pytest.mark.parametrize(
    "outer,expected",
    [("application", set()), ("domain", {"f"})],
)
def test_misplaced_function_is_not_placed_in_a_layer_that_may_not_import_what_it_uses(
    tmp_path: Path, outer: str, expected: set[str]
) -> None:
    config = (
        "[tool.oo-ratchet.layers]\n"
        'domain = ["pkg.model"]\n'
        f'{outer} = ["pkg.rules", "pkg.consumer"]\n'
    )
    if outer == "domain":
        config = '[tool.oo-ratchet.layers]\ndomain = ["pkg.*"]\n'
    sources = {
        "model.py": MODEL,
        "rules.py": "class Rule:\n def check(self, x): return 1\n",
        "consumer.py": CONSUMER,
    }
    assert symbols(scan(tmp_path, sources, config), "misplaced-function") == expected


@pytest.mark.parametrize(
    "consumer",
    [
        (
            "from .model import Item\n"
            "def f(x: Item):\n from .rules import Rule\n"
            " return Rule().check(x) + x.a\n"
        ),
        (
            "from .model import Item\nfrom .rules import Rule\n"
            "def f(x: Item, r: Rule): return r.check(x) + x.a\n"
        ),
    ],
    ids=["import inside the function", "annotation only"],
)
def test_misplaced_function_layer_check_counts_every_import_the_move_adds(
    tmp_path: Path, consumer: str
) -> None:
    config = (
        "[tool.oo-ratchet.layers]\n"
        'domain = ["pkg.model"]\n'
        'application = ["pkg.rules", "pkg.consumer"]\n'
    )
    sources = {
        "model.py": MODEL,
        "rules.py": "class Rule:\n def check(self, x): return 1\n",
        "consumer.py": consumer,
    }
    assert symbols(scan(tmp_path, sources, config), "misplaced-function") == set()


def test_misplaced_function_layer_check_reads_a_child_module_not_its_package(
    tmp_path: Path,
) -> None:
    config = (
        "[tool.oo-ratchet.layers]\n"
        'domain = ["pkg.model", "pkg.app.dep"]\n'
        'application = ["pkg.app", "pkg.consumer"]\n'
    )
    sources = {
        "model.py": MODEL,
        "app/__init__.py": "",
        "app/dep.py": "LIMIT = 1\n",
        "consumer.py": (
            "from .model import Item\n"
            "def f(x: Item):\n from .app import dep\n return dep.LIMIT + x.a\n"
        ),
    }
    assert symbols(scan(tmp_path, sources, config), "misplaced-function") == {"f"}


@pytest.mark.parametrize("layer", ["entry", "adapters"])
def test_layers_skip_data_rules(tmp_path: Path, layer: str) -> None:
    config = f'[tool.oo-ratchet.layers]\n{layer} = ["pkg.*"]'
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL,
            "consumer.py": (
                "from .model import Item\ndef read(x: Item): return x.a + x.b + x.c"
            ),
        },
        config,
    )
    assert rows == []


def test_empty_and_invalid_modules_are_advisory(tmp_path: Path) -> None:
    assert scan(tmp_path, {"empty.py": "", "broken.py": "def invalid("}) == []


def test_nested_body_does_not_type_or_read_outer_receivers(tmp_path: Path) -> None:
    source = (
        "from .model import Item\ndef read(x: Item):\n"
        " def nested(): return x.a + x.b + x.c\n return 0"
    )
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "envied-data") == set()
    assert symbols(rows, "feature-envy") == set()


def test_local_project_class_and_async_keyword_annotations(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        {"model.py": MODEL + "async def read(*, x: 'Item'):\n return x.a + x.b + x.c"},
    )
    assert symbols(rows, "feature-envy") == {"read"}
    assert symbols(rows, "misplaced-function") == set()


def test_qualified_annotation_but_not_qualified_constructor(tmp_path: Path) -> None:
    source = (
        "from . import model\n"
        "def read(x: model.Item): return x.a + x.b + x.c\n"
        "def untyped():\n x = model.Item()\n return x.a + x.b + x.c"
    )
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "feature-envy") == {"read"}
    assert symbols(rows, "envied-data") == {"Item"}


def test_import_cycles_and_ambiguous_names_do_not_resolve(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL,
            "cycle.py": "from .cycle import Again as Again\n",
            "consumer.py": (
                "from .model import Item\nfrom .external import Item\n"
                "from .cycle import Again\ndef read(x: Item, y: Again):\n"
                " return x.a + x.b + x.c + y.a + y.b + y.c"
            ),
        },
    )
    assert rows == []


def test_skipped_owners_do_not_support_clumps(tmp_path: Path) -> None:
    config = '[tool.oo-ratchet.layers]\nadapters = ["pkg.edge"]'
    rows = scan(
        tmp_path,
        {
            "data.py": "def first(a,b,c,d): pass\ndef second(a,b,c,d): pass",
            "edge.py": "def third(a,b,c,d): pass",
        },
        config,
    )
    assert symbols(rows, "data-clump") == set()


@pytest.mark.parametrize(
    "config",
    ["", '[tool.oo-ratchet.layers]\ndomain = ["pkg.*"]', "[tool.oo-ratchet.layers]"],
)
def test_no_config_domain_and_unlayered_are_eligible(
    tmp_path: Path, config: str
) -> None:
    source = "from .model import Item\ndef read(x: Item): return x.a + x.b + x.c"
    rows = scan(tmp_path, {"model.py": MODEL, "edge.py": source}, config)
    assert symbols(rows, "envied-data") == {"Item"}
    assert symbols(rows, "feature-envy") == {"read"}
    assert symbols(rows, "misplaced-function") == {"read"}


@pytest.mark.parametrize(
    "local",
    [
        "def load():\n from .model import Item\n",
        "class Namespace:\n from .model import Item\n",
        "async def load():\n from .model import Item\n",
    ],
)
def test_module_imports_ignore_nested_declarations(tmp_path: Path, local: str) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL,
            "consumer.py": local + "def read(x: Item): return x.a + x.b + x.c",
        },
    )
    assert rows == []


def test_module_imports_ignore_function_local_constructor_import(
    tmp_path: Path,
) -> None:
    source = (
        "def read():\n from .model import Item\n x = Item()\n return x.a + x.b + x.c"
    )
    assert scan(tmp_path, {"model.py": MODEL, "consumer.py": source}) == []


@pytest.mark.parametrize(
    "imports",
    [
        "if TYPE_CHECKING:\n from .model import Item\n",
        "try:\n from .model import Item\nexcept ImportError:\n pass\n",
        "from .model import Item\ndef load():\n from external import Item\n",
    ],
)
def test_module_imports_include_top_level_blocks(tmp_path: Path, imports: str) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL,
            "consumer.py": imports + "def read(x: Item): return x.a + x.b + x.c",
        },
    )
    assert symbols(rows, "envied-data") == {"Item"}
    assert symbols(rows, "feature-envy") == {"read"}


@pytest.mark.parametrize(
    "binding",
    [
        "Item = object()",
        "def Item(): pass",
        "class Item: pass",
        "from .model import Item",
        "if flag:\n Item = object()",
        "try:\n Item = object()\nexcept Exception:\n pass",
        "for Item in values:\n pass",
        "with resource() as Item:\n pass",
        "def nested(arg=(Item := None)): pass",
    ],
)
def test_repeated_module_bindings_are_ambiguous(tmp_path: Path, binding: str) -> None:
    source = (
        "from .model import Item\n"
        + binding
        + "\ndef read(x: Item): return x.a + x.b + x.c"
    )
    assert scan(tmp_path, {"model.py": MODEL, "consumer.py": source}) == []


def test_repeated_module_bindings_block_imported_class_target(tmp_path: Path) -> None:
    source = "from .model import Item\ndef read(x: Item): return x.a + x.b + x.c"
    assert (
        scan(tmp_path, {"model.py": MODEL + "Item = unknown()", "consumer.py": source})
        == []
    )


def test_repeated_module_bindings_block_module_alias(tmp_path: Path) -> None:
    source = (
        "import pkg.model as models\nmodels = unknown()\n"
        "def read(x: models.Item): return x.a + x.b + x.c"
    )
    assert scan(tmp_path, {"model.py": MODEL, "consumer.py": source}) == []


@pytest.mark.parametrize(
    "binding",
    [
        "Item = factory",
        "Item: object",
        "def Item(): pass",
        "class Item: pass",
        "from external import Item",
        "for Item in values:\n pass",
        "with resource() as Item:\n pass",
        "try:\n pass\nexcept Exception as Item:\n pass",
        "(Item := factory)",
    ],
)
@pytest.mark.parametrize("later", [False, True])
def test_locally_bound_constructor_name_has_no_receiver_type(
    tmp_path: Path, binding: str, *, later: bool
) -> None:
    statements = ["x = Item()", binding] if later else [binding, "x = Item()"]
    body = "\n".join(" " + line for s in statements for line in s.splitlines())
    source = "from .model import Item\ndef read():\n" + body + "\n return x.a + x.b"
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "envied-data") == set()


def test_parameter_bound_constructor_name_has_no_receiver_type(tmp_path: Path) -> None:
    source = "from .model import Item\ndef read(Item):\n x = Item()\n return x.a + x.b"
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "envied-data") == set()


def test_nested_parameter_does_not_bind_constructor_name(tmp_path: Path) -> None:
    source = (
        "from .model import Item\ndef read():\n"
        " def nested(Item): pass\n x = Item()\n return x.a + x.b"
    )
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "envied-data") == {"Item"}


@pytest.mark.parametrize(
    "binding",
    [
        "try:\n pass\nexcept Exception as x:\n pass",
        "try:\n pass\nexcept* Exception as x:\n pass",
        "for x in values:\n pass",
        "with resource() as x:\n pass",
        "[x for x in values]",
        "{x for x in values}",
        "{x: 0 for x in values}",
        "(x for x in values)",
        "(x := unknown())",
        "import external as x",
        "import x.submodule",
        "from external import value as x",
        "from external import x",
        "def x(): pass",
        "async def x(): pass",
        "class x: pass",
        "match value:\n case x:\n  pass",
        "match value:\n case [*x]:\n  pass",
        "match value:\n case {'key': _, **x}:\n  pass",
        "match value:\n case {'key': x}:\n  pass",
        "del x",
        "def nested(arg=(x := None)): pass",
        "class Nested((x := Base)): pass",
        "@decorate(x := None)\ndef nested(): pass",
        "fn = lambda arg=(x := None): arg",
    ],
)
def test_other_receiver_bindings_remove_type(tmp_path: Path, binding: str) -> None:
    body = "\n".join(" " + line for line in binding.splitlines())
    source = (
        "from .model import Item\ndef read(x: Item):\n"
        + body
        + "\n return x.a + x.b + x.c"
    )
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "envied-data") == set()
    assert symbols(rows, "feature-envy") == set()


@pytest.mark.parametrize(
    "function",
    [
        "def read():\n global x\n x = Item()\n return x.a + x.b + x.c",
        (
            "def outer():\n x = None\n def read():\n  nonlocal x\n"
            "  x = Item()\n  return x.a + x.b + x.c"
        ),
    ],
)
def test_other_receiver_bindings_global_and_nonlocal(
    tmp_path: Path, function: str
) -> None:
    rows = scan(
        tmp_path,
        {
            "model.py": MODEL,
            "consumer.py": "from .model import Item\n" + function,
        },
    )
    assert symbols(rows, "envied-data") == set()


def test_other_receiver_bindings_do_not_leak_nested_bodies(tmp_path: Path) -> None:
    source = (
        "from .model import Item\ndef read(x: Item):\n"
        " def nested(x):\n  x = None\n"
        " class Nested:\n  x = None\n"
        " fn = lambda x: x\n return x.a + x.b + x.c"
    )
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "envied-data") == {"Item"}
    assert symbols(rows, "feature-envy") == {"read"}


@pytest.mark.parametrize(
    ("source", "envied", "feature"),
    [
        ("def read(x: Item):\n x.a += 1\n return x.b", {"Item"}, set()),
        ("def read(x: Item):\n x.a += 1\n return x.b + x.c", {"Item"}, {"read"}),
        ("def read(x: Item):\n x.a += 1\n x.b += 1\n x.c += 1", {"Item"}, {"read"}),
        ("def read(x: Item):\n x.a = 1\n return x.b", set(), set()),
        (
            (
                "class Reader:\n def read(self, x: Item):\n"
                "  self.a += 1\n  self.b += 1\n  self.c += 1\n"
                "  return x.a + x.b + x.c"
            ),
            {"Item"},
            set(),
        ),
    ],
)
def test_augmented_attribute_targets_are_reads(
    tmp_path: Path, source: str, envied: set[str], feature: set[str]
) -> None:
    rows = scan(
        tmp_path,
        {"model.py": MODEL, "consumer.py": "from .model import Item\n" + source},
    )
    assert symbols(rows, "envied-data") == envied
    assert symbols(rows, "feature-envy") == feature


def test_augmented_attribute_target_places_returning_function(tmp_path: Path) -> None:
    source = (
        "from .model import Item\ndef update(n: int) -> Item:\n"
        " x = Item()\n x.a += n\n return x"
    )
    rows = scan(tmp_path, {"model.py": MODEL, "consumer.py": source})
    assert symbols(rows, "misplaced-function") == {"update"}


@pytest.mark.parametrize(
    "imported,call",
    [
        ("from .rules import check\n", "check(x)"),
        ("from . import rules\n", "rules.check(x)"),
    ],
    ids=["a function by name", "a function through its module"],
)
def test_misplaced_function_circle_through_a_function_of_another_module(
    tmp_path: Path, imported: str, call: str
) -> None:
    """``Item`` cannot hold a function that calls into a module importing ``Item``."""
    sources = {
        "model.py": MODEL,
        "rules.py": "from .model import Item\ndef check(x): return x.a\n",
        "consumer.py": (
            f"from .model import Item\n{imported}def f(x: Item): return {call} + x.a\n"
        ),
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


def _helpers(count: int) -> dict[str, str]:
    return {f"h{i}.py": f"def run{i}(n): return n\n" for i in range(count)}


def _caller(count: int) -> str:
    imports = "".join(f"from .h{i} import run{i}\n" for i in range(count))
    calls = " + ".join(f"run{i}(x.a)" for i in range(count))
    return f"from .model import Item\n{imports}def f(x: Item): return {calls}\n"


@pytest.mark.parametrize("count,expected", [(10, {"f"}), (11, set())])
def test_misplaced_function_is_not_placed_where_it_adds_too_many_imports(
    tmp_path: Path, count: int, expected: set[str]
) -> None:
    """The coupling gate allows a module 10 imports of the package's modules."""
    sources = {"model.py": MODEL, **_helpers(count), "consumer.py": _caller(count)}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == expected


def test_misplaced_function_import_limit_is_the_cap_of_the_class_module(
    tmp_path: Path,
) -> None:
    """A file the coupling settings cap at 20 imports can take 11."""
    sources = {"model.py": MODEL, **_helpers(11), "consumer.py": _caller(11)}
    capped = (
        '[tool.oo-ratchet.coupling.caps]\n"pkg/model.py" = { efferent_coupling = 20 }\n'
    )
    assert symbols(scan(tmp_path, sources, capped), "misplaced-function") == {"f"}
    other = (
        '[tool.oo-ratchet.coupling.caps]\n"pkg/h0.py" = { efferent_coupling = 20 }\n'
    )
    assert symbols(scan(tmp_path, sources, other), "misplaced-function") == set()


def test_misplaced_function_import_count_starts_from_what_the_class_imports(
    tmp_path: Path,
) -> None:
    """Six imports of the class's module and five more from the function make 11."""
    held = "".join(f"from .h{i} import run{i}\n" for i in range(5, 11))
    sources = {"model.py": held + MODEL, **_helpers(11), "consumer.py": _caller(5)}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()
    sources["consumer.py"] = _caller(4)
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


def test_misplaced_function_adding_no_import_to_a_full_module_is_reported(
    tmp_path: Path,
) -> None:
    """A module already over the limit is no worse for a function it can hold."""
    held = "".join(f"from .h{i} import run{i}\n" for i in range(12))
    sources = {"model.py": held + MODEL, **_helpers(12), "consumer.py": _caller(3)}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


RULES_PY = "from .model import Item\ndef check(x): return x.a\n"


def _consumer(imports: str, body: str) -> str:
    return f"from .model import Item\n{imports}\ndef f(x: Item):\n {body}\n"


@pytest.mark.parametrize(
    "extra,imports,body",
    [
        (
            {"sub/__init__.py": "", "sub/rules.py": "from ..model import Item\n"},
            "from .sub import rules",
            "return rules.check(x) + x.a",
        ),
        (
            {},
            "try:\n from .rules import check\nexcept ImportError:\n check = None",
            "return check(x) + x.a",
        ),
        ({}, "from .rules import *", "return check(x) + x.a"),
        (
            {"sub/__init__.py": "from ..model import Item\ndef thing(n): return n\n"},
            "from .sub import thing",
            "return thing(x.a)",
        ),
    ],
    ids=["a module of a sub-package", "inside try", "a star import", "a package name"],
)
def test_misplaced_function_circle_is_read_as_python_reads_the_import(
    tmp_path: Path, extra: dict[str, str], imports: str, body: str
) -> None:
    """Each import, moved to ``model.py``, loads a module that imports ``model``."""
    sources = {"model.py": MODEL, "rules.py": RULES_PY, **extra}
    sources["consumer.py"] = _consumer(imports, body)
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


@pytest.mark.parametrize(
    "imports,body",
    [
        ("from . import rules", "rules = x.b\n return rules + x.a"),
        ("from .rules import check", "return sum(check for check in (x.a, x.b))"),
        ("import pkg.rules\nimport pkg.other", "return pkg.other.go(x.a)"),
        ("import pkg.rules\nimport pkg.rules2", "return pkg.rules2.go(x.a)"),
        ("import logging", "logging.info(x.a)\n return x.b"),
    ],
    ids=[
        "a local of the same name",
        "a loop name",
        "another dotted import",
        "a longer name",
        "stdlib",
    ],
)
def test_misplaced_function_import_it_does_not_use_makes_no_circle(
    tmp_path: Path, imports: str, body: str
) -> None:
    """``f`` needs none of the imports that load a module importing ``model``."""
    sources = {
        "model.py": MODEL,
        "rules.py": RULES_PY,
        "logging.py": RULES_PY,
        "other.py": "def go(n): return n\n",
        "rules2.py": "def go(n): return n\n",
        "consumer.py": _consumer(imports, body),
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


def test_misplaced_function_parameter_named_as_an_import_makes_no_circle(
    tmp_path: Path,
) -> None:
    source = (
        "from .model import Item\nfrom . import rules\n"
        "def f(x: Item, rules): return rules + x.a\n"
    )
    sources = {"model.py": MODEL, "rules.py": RULES_PY, "consumer.py": source}
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


def test_misplaced_function_counts_one_import_for_names_of_one_package(
    tmp_path: Path,
) -> None:
    """Eleven classes imported from one package add one import, not eleven."""
    names = [f"S{i}" for i in range(11)]
    sources = {"model.py": MODEL, "shapes/__init__.py": ""}
    for name in names:
        sources[f"shapes/{name.lower()}.py"] = (
            f"class {name}:\n def go(self, n): return n\n"
        )
        sources["shapes/__init__.py"] += f"from .{name.lower()} import {name}\n"
    calls = " + ".join(f"{name}().go(x.a)" for name in names)
    sources["consumer.py"] = _consumer(
        f"from .shapes import {', '.join(names)}", f"return {calls}"
    )
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


@pytest.mark.parametrize(
    "imports,body",
    [
        (
            "from .edge import top\nfrom .edge.pure import go",
            "return go(x.a) + top(x.b)",
        ),
        (
            "import typing\nif typing.TYPE_CHECKING:\n from .edge import Rows",
            "rows: Rows = [x.a]\n return rows",
        ),
    ],
    ids=["a package and its child", "a type-only name"],
)
def test_misplaced_function_layer_check_reads_each_import_alone(
    tmp_path: Path, imports: str, body: str
) -> None:
    """``model`` is in the domain layer, which may not import ``pkg.edge``."""
    config = (
        "[tool.oo-ratchet.layers]\n"
        'domain = ["pkg.model", "pkg.edge.pure"]\n'
        'adapters = ["pkg.edge"]\n'
    )
    sources = {
        "model.py": MODEL,
        "edge/__init__.py": "Rows = list\ndef top(n): return n\n",
        "edge/pure.py": "def go(n): return n\n",
        "consumer.py": _consumer(imports, body),
    }
    assert symbols(scan(tmp_path, sources, config), "misplaced-function") == set()


def test_misplaced_function_name_bound_in_a_nested_scope_is_still_a_use(
    tmp_path: Path,
) -> None:
    """A lambda's parameter ``rules`` does not hide the function's own use."""
    body = "g = lambda rules: rules\n return rules.check(x) + g(x.a)"
    sources = {"model.py": MODEL, "rules.py": RULES_PY}
    sources["consumer.py"] = _consumer("from . import rules", body)
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


def test_misplaced_function_import_in_a_class_body_binds_no_module_name(
    tmp_path: Path,
) -> None:
    imports = "class K:\n from .rules import check"
    sources = {"model.py": MODEL, "rules.py": RULES_PY}
    sources["consumer.py"] = _consumer(imports, "return check(x.a) + x.b")
    assert symbols(scan(tmp_path, sources), "misplaced-function") == {"f"}


def test_misplaced_function_star_import_gives_a_name_defined_under_if(
    tmp_path: Path,
) -> None:
    rules = "from .model import Item\nif True:\n def check(x): return x.a\n"
    sources = {"model.py": MODEL, "rules.py": rules}
    sources["consumer.py"] = _consumer("from .rules import *", "return check(x) + x.a")
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


def test_misplaced_function_import_cap_is_matched_by_its_whole_path(
    tmp_path: Path,
) -> None:
    """A cap names a file from the pyproject's folder: ``model.py`` is not it."""
    sources = {"model.py": MODEL, **_helpers(11), "consumer.py": _caller(11)}
    cap = '[tool.oo-ratchet.coupling.caps]\n"model.py" = { efferent_coupling = 20 }\n'
    assert symbols(scan(tmp_path, sources, cap), "misplaced-function") == set()


@pytest.mark.parametrize(
    "imports,body,expected",
    [
        ("from . import rules", "g = lambda rules: rules\n return g(x.a) + x.b", {"f"}),
        (
            "from .rules import check",
            "return check(x) + sum(check for check in (x.a,))",
            set(),
        ),
        (
            "from . import rules",
            "class K:\n  rules = 1\n return rules.check(x) + x.a",
            set(),
        ),
        ("import pkg.rules", "return str(pkg) + str(x.a)", set()),
        ("import pkg.rules", "return pkg.rules.check(x) + x.a", set()),
        ("import pkg.rules as r", "return r.check(x) + x.a", set()),
    ],
)
def test_misplaced_function_reads_a_name_in_the_scope_python_gives_it(
    tmp_path: Path, imports: str, body: str, expected: set[str]
) -> None:
    """A name is a use of an import only where Python reads it from the module.

    A lambda's parameter is not one; a comprehension's target and a nested
    class's attribute do not hide the function's own use; the bare package
    name of ``import pkg.rules`` needs that import.
    """
    sources = {"model.py": MODEL, "rules.py": RULES_PY}
    sources["consumer.py"] = _consumer(imports, body)
    assert symbols(scan(tmp_path, sources), "misplaced-function") == expected


def _arms(count: int) -> str:
    return "".join(f"    if x.a == {n}:\n        return {n}\n" for n in range(count))


@pytest.mark.parametrize(
    ("held", "body", "expected"),
    [
        (390, "".join(f"    y{n} = x.a\n" for n in range(60)), set()),
        (10, "".join(f"    y{n} = x.a\n" for n in range(60)), {"f"}),
        (0, _arms(7), set()),
    ],
    ids=["too-long", "room", "too-complex"],
)
def test_misplaced_function_is_not_placed_where_it_would_break_a_size_target(
    tmp_path: Path, held: int, body: str, expected: set[str]
) -> None:
    """The class module stays within module size and complexity excess (PL-2575)."""
    lines = "".join(f"x{n} = {n}\n" for n in range(held))
    other = f"\ndef _pick(x):\n{_arms(7)}" if "if" in body else ""
    sources = {
        "model.py": MODEL + "\n" + lines + other,
        "consumer.py": f"from .model import Item\n\ndef f(x: Item):\n{body}",
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == expected


def test_misplaced_function_is_not_placed_in_a_module_already_over_a_target(
    tmp_path: Path,
) -> None:
    """That module is fixed first, even for a function with no excess (PL-2575)."""
    sources = {
        "model.py": f"{MODEL}\ndef _pick(x):\n{_arms(12)}",
        "consumer.py": "from .model import Item\n\ndef f(x: Item):\n    return x.a\n",
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()


def test_a_long_function_does_not_thin_out_a_module_over_the_excess_target(
    tmp_path: Path,
) -> None:
    """Excess is per 100 lines, so sixty plain lines would hide what is there."""
    lines = "".join(f"x{n} = {n}\n" for n in range(106))
    body = "".join(f"    y{n} = x.a\n" for n in range(60))
    sources = {
        "model.py": f"{MODEL}\n{lines}\ndef _pick(x):\n{_arms(11)}",
        "consumer.py": f"from .model import Item\n\ndef f(x: Item):\n{body}",
    }
    assert symbols(scan(tmp_path, sources), "misplaced-function") == set()
