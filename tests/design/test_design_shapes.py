"""Public-scanner checks for syntactic design shape rules and Tier 0 caps."""

from __future__ import annotations

import ast
import json
import textwrap
from pathlib import Path

import pytest

from oo_ratchet.core.domain.findings import Rules
from tests.design_runs import design_json

RULES = {
    "primitive-params",
    "tag-switch",
    "middle-man",
    "split-cohesion",
    "size-cap",
    "hollow-class",
    "private-bundle",
}


def scan_at(root: Path, source: str) -> list[dict[str, object]]:
    """Scan the package at ``root`` after writing ``source`` as its ``model.py``."""
    (root / "model.py").write_text(source)
    doc = json.loads(design_json(root))
    return [row for row in doc["findings"] if row["rule"] in RULES]


def scan(tmp_path: Path, source: str, layer: str = "") -> list[dict[str, object]]:
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(source)
    if layer:
        glob = "elsewhere.*" if layer == "unlayered" else "pkg.*"
        key = "domain" if layer == "unlayered" else layer
        (tmp_path / "pyproject.toml").write_text(
            f'[tool.oo-ratchet.layers]\n{key} = ["{glob}"]\n'
        )
    doc = json.loads(design_json(root))
    return [row for row in doc["findings"] if row["rule"] in RULES]


def symbols(rows: list[dict[str, object]], rule: str) -> set[str]:
    return {str(row["symbol"]) for row in rows if row["rule"] == rule}


@pytest.mark.parametrize(
    "decorator", ["property", "cached_property", "functools.cached_property"]
)
@pytest.mark.parametrize("mixed", [False, True])
def test_lcom4_callable_property_is_a_field(
    tmp_path: Path, decorator: str, *, mixed: bool
) -> None:
    source = (
        f"class C:\n @{decorator}\n def handler(self): return self._cb\n"
        " def a(self): return self.handler()\n"
        + (
            " def b(self): return self.handler\n"
            if mixed
            else " def b(self): self.handler(1)\n"
        )
        + " def c(self): return self.handler(2)"
    )
    assert not symbols(scan(tmp_path, source), "split-cohesion")


def test_lcom4_callable_property_with_setter_and_deleter(tmp_path: Path) -> None:
    source = (
        "class C:\n @property\n def handler(self): return self._cb\n"
        " @handler.setter\n def handler(self, value): self._cb=value\n"
        " @handler.deleter\n def handler(self): del self._cb\n"
        " def a(self): self.handler()\n def b(self): self.handler(1)\n"
        " def c(self): self.handler(2)"
    )
    assert not symbols(scan(tmp_path, source), "split-cohesion")


@pytest.mark.parametrize(
    "values,expected",
    [
        (["'a'", "'b'", "'c'", "fallback"], {"fee"}),
        (["fallback", "'a'", "'b'", "'c'", "fallback"], {"fee"}),
        (["Kind.A", "Kind.B", "Kind.C", "fallback"], {"fee"}),
        (["'a'", "'b'", "fallback", "'c'"], set()),
        (["'a'", "fallback", "'b'", "'c'"], set()),
        (["fallback", "'a'", "'b'", "'c'"], {"fee"}),
        ([], set()),
        (["fallback"] * 4, set()),
    ],
)
def test_tag_switch_consecutive_literal_runs(
    tmp_path: Path, values: list[str], expected: set[str]
) -> None:
    arms = "\n".join(
        f" {'if' if i == 0 else 'elif'} kind == {value}: return 1"
        for i, value in enumerate(values)
    )
    source = "def fee(kind, fallback):\n" + (arms or " pass")
    assert symbols(scan(tmp_path, source), "tag-switch") == expected


@pytest.mark.parametrize("mixed", [False, True])
def test_lcom4_shared_callable_field(tmp_path: Path, *, mixed: bool) -> None:
    body = (
        "class C:\n def a(self): return self._cb()\n"
        + (
            " def b(self): return self._cb\n"
            if mixed
            else " def b(self): self._cb(1)\n"
        )
        + " def c(self): return self._cb(2)"
    )
    assert not symbols(scan(tmp_path, body), "split-cohesion")


def test_lcom4_different_callable_fields_stay_disconnected(tmp_path: Path) -> None:
    body = "class C:\n" + "\n".join(
        f" def {name}(self): return self._{name}()" for name in ("a", "b", "c")
    )
    rows = scan(tmp_path, body)
    assert next(r["detail"] for r in rows if r["rule"] == "split-cohesion") == "LCOM4=3"


def context_source(kind: str, parameters: str) -> str:
    definition = f"def f({parameters}): pass"
    if kind == "function":
        return definition
    decorator = "" if kind == "instance" else f" @{kind}method\n"
    return "class C:\n" + decorator + " " + definition


@pytest.mark.parametrize("name", ["self", "cls"])
@pytest.mark.parametrize("kind", ["function", "static", "instance", "class"])
def test_size_cap_receiver_context(tmp_path: Path, name: str, kind: str) -> None:
    parameters = f"{name}:Value," + ",".join(f"p{i}:Value" for i in range(5))
    expected = (
        {"f" if kind == "function" else "C.f"}
        if kind in {"function", "static"}
        else set()
    )
    assert (
        symbols(scan(tmp_path, context_source(kind, parameters)), "size-cap")
        == expected
    )


@pytest.mark.parametrize("name", ["self", "cls"])
@pytest.mark.parametrize("kind", ["function", "static", "instance", "class"])
def test_primitive_receiver_context(tmp_path: Path, name: str, kind: str) -> None:
    source = context_source(kind, f"{name}:str,other:int,more:int")
    expected = (
        {"f" if kind == "function" else "C.f"}
        if kind in {"function", "static"}
        else set()
    )
    assert symbols(scan(tmp_path, source), "primitive-params") == expected


@pytest.mark.parametrize(
    "annotation,expected",
    [
        ("'dict[str, int]'", {"f"}),
        ("'dict[str, list[int]]'", {"f"}),
        ("'list[str]'", set()),
        ("'dict['", set()),
        ("''", set()),
    ],
)
def test_quoted_generic_primitive_annotations(
    tmp_path: Path, annotation: str, expected: set[str]
) -> None:
    source = f"def f(a:{annotation},b:str,c:str): pass"
    assert symbols(scan(tmp_path, source), "primitive-params") == expected


@pytest.mark.parametrize(
    "source,expected",
    [
        ("def f(a: str,b: int,c: float): pass", {"f"}),
        ("def f(a,b,c): pass", {"f"}),
        ("def f(a: 'str',b: dict[str,int],c: bool): pass", {"f"}),
        ("async def f(a: float,b: bool,c: int): pass", {"f"}),
        ("class C:\n def f(self,a:int,b:str,c:str): pass", {"C.f"}),
        ("class C:\n @classmethod\n def f(cls,a:int,b:str,c:str): pass", {"C.f"}),
        ("class C:\n @staticmethod\n def f(a:int,b:str,c:str): pass", {"C.f"}),
        ("def f(a: str,b: int): pass", set()),
        ("def f(name: str,default: str): pass", set()),
        ("def f(a: str,b: int,c: str = ''): pass", set()),
        ("def f(a: str,b: int,*,strict: bool): pass", set()),
        ("def f(a: str,*,b: int,strict: bool): pass", set()),
        ("def f(a: str,*,b: int,strict: 'bool'): pass", set()),
        ("def f(*,a: str,b: int,c: str): pass", {"f"}),
        ("def f(a: str,b: int,*,c: str): pass", {"f"}),
        ("def f(a: str,b: int,*,c: str = ''): pass", set()),
        ("class C:\n def f(self,*,a:int,b:str,c:str): pass", {"C.f"}),
        ("def f(a: str,b: int,/,c: str): pass", {"f"}),
        ("def f(a: str,b: int,*args,**kwargs): pass", set()),
        ("def f(a: str,b: Value,c: int): pass", set()),
        ("def f(): pass", set()),
        ("def _f(a: int,b: str,c: str): pass", set()),
        ("class C:\n def f(self,a:int,b:str): pass", set()),
        ("class C:\n def __init__(self,a:int,b:str,c:str): pass", set()),
        ("def outer():\n def inner(a:int,b:str,c:str): pass", set()),
    ],
)
def test_primitive_signatures(tmp_path: Path, source: str, expected: set[str]) -> None:
    assert symbols(scan(tmp_path, source), "primitive-params") == expected


@pytest.mark.parametrize(
    "layer,expected",
    [
        ("", {"f"}),
        ("domain", {"f"}),
        ("application", set()),
        ("entry", set()),
        ("adapters", set()),
        ("unlayered", set()),
    ],
)
def test_primitive_domain_only_when_configured(
    tmp_path: Path, layer: str, expected: set[str]
) -> None:
    rows = scan(tmp_path, "def f(a:int,b:str,c:str): pass", layer)
    assert symbols(rows, "primitive-params") == expected


CHAIN = (
    "if kind == 'a': return 1\n elif kind == 'b': return 2\n"
    " elif kind == 'c': return 3\n else: return 0"
)


@pytest.mark.parametrize(
    "body,expected",
    [
        (CHAIN, {"fee"}),
        (
            (
                "if K.A == obj.kind: pass\n elif obj.kind == K.B: pass\n"
                " elif obj.kind == K.C: pass"
            ),
            {"fee"},
        ),
        (
            (
                "match kind:\n  case 'a': pass\n  case 'b': pass\n"
                "  case 'c': pass\n  case _: pass"
            ),
            {"fee"},
        ),
        (
            "match obj.kind:\n  case K.A: pass\n  case K.B: pass\n  case K.C: pass",
            {"fee"},
        ),
        ("match kind:\n  case 1 | 2 | 3: pass\n  case _: pass", set()),
        ("if kind == 'a': pass\n elif kind == 'b': pass\n else: pass", set()),
        ("if x == 'a': pass\n elif y == 'b': pass\n elif z == 'c': pass", set()),
        ("if kind > 1: pass\n elif kind > 2: pass\n elif kind > 3: pass", set()),
        ("return 0", set()),
    ],
)
def test_tag_switch_forms(tmp_path: Path, body: str, expected: set[str]) -> None:
    assert symbols(scan(tmp_path, "def fee(kind):\n " + body), "tag-switch") == expected


@pytest.mark.parametrize("layer", ["", "domain", "entry", "application", "adapters"])
def test_tag_switch_adapter_exemption(tmp_path: Path, layer: str) -> None:
    expected = set() if layer == "adapters" else {"fee"}
    assert (
        symbols(scan(tmp_path, "def fee(kind):\n " + CHAIN, layer), "tag-switch")
        == expected
    )


FACADE = (
    "class Facade{base}:\n def first(self,x): return self._worker.first(x)\n"
    " def second(self,x): return self._worker.second(x)\n"
)


@pytest.mark.parametrize(
    "prelude,base,expected",
    [
        ("from typing import Protocol as P\n", "P", set()),
        ("from typing_extensions import Protocol as P\n", "P", set()),
        ("from typing import Protocol as P\n", "P[T]", set()),
        ("if TYPE_CHECKING:\n from typing import Protocol as P\n", "P", set()),
        ("from typing import Protocol as P\nclass Port(P): pass\n", "Port", set()),
        ("from typing import Protocol as P\nP = object\n", "P", {"Facade"}),
        ("def f():\n from typing import Protocol as P\n", "P", {"Facade"}),
        ("from .typing import Protocol as P\n", "P", {"Facade"}),
    ],
)
def test_middle_man_protocol_import_aliases(
    tmp_path: Path, prelude: str, base: str, expected: set[str]
) -> None:
    source = prelude + FACADE.format(base=f"({base})")
    assert symbols(scan(tmp_path, source), "middle-man") == expected


@pytest.mark.parametrize(
    "prelude,base,expected",
    [
        ("from typing import Protocol\n", "Protocol", set()),
        ("from typing_extensions import Protocol\n", "Protocol", set()),
        ("import typing\n", "typing.Protocol", set()),
        ("import typing as t\n", "t.Protocol[T]", set()),
        ("import typing_extensions as t\n", "t.Protocol", set()),
        ("import typing as t\nclass Port(t.Protocol): pass\n", "Port", set()),
        ("import typing as t\ndef helper(t): pass\n", "t.Protocol", set()),
        ("import typing as t\ndef helper(): t = None\n", "t.Protocol", set()),
        ("", "Protocol", {"Facade"}),
        ("class Protocol: pass\n", "Protocol", {"Facade"}),
        ("from other import Protocol\n", "Protocol", {"Facade"}),
        ("import other\n", "other.Protocol", {"Facade"}),
        ("import other as t\n", "t.Protocol", {"Facade"}),
        ("from .typing import Protocol\n", "Protocol", {"Facade"}),
        ("import typing as t\nt = object\n", "t.Protocol", {"Facade"}),
        ("from typing import Protocol\nProtocol = object\n", "Protocol", {"Facade"}),
        ("from typing import Protocol\nclass Protocol: pass\n", "Protocol", {"Facade"}),
        ("import typing\ndef typing(): pass\n", "typing.Protocol", {"Facade"}),
        ("import typing\nimport typing\n", "typing.Protocol", {"Facade"}),
        (
            "from typing import Protocol\nif True: Protocol = None\n",
            "Protocol",
            {"Facade"},
        ),
        (
            "from typing import Protocol\ntry:\n Protocol = object\nexcept: pass\n",
            "Protocol",
            {"Facade"},
        ),
        (
            "def helper():\n import typing as t\n",
            "t.Protocol",
            {"Facade"},
        ),
        (
            "class Protocol: pass\nclass Port(Protocol): pass\n",
            "Port",
            {"Facade"},
        ),
    ],
)
def test_middle_man_requires_standard_protocol_binding(
    tmp_path: Path, prelude: str, base: str, expected: set[str]
) -> None:
    source = prelude + FACADE.format(base=f"({base})")
    assert symbols(scan(tmp_path, source), "middle-man") == expected


@pytest.mark.parametrize(
    "base,prelude,expected",
    [
        ("", "", {"Facade"}),
        ("(Protocol)", "from typing import Protocol\n", set()),
        ("(typing.Protocol)", "import typing\n", set()),
        ("(Port)", "from typing import Protocol\nclass Port(Protocol): pass\n", set()),
        ("(Port)", "import typing\nclass Port(typing.Protocol[T]): pass\n", set()),
        ("(Base)", "class Base: pass\n", {"Facade"}),
    ],
)
def test_middle_man_and_protocol_exemptions(
    tmp_path: Path, base: str, prelude: str, expected: set[str]
) -> None:
    assert (
        symbols(scan(tmp_path, prelude + FACADE.format(base=base)), "middle-man")
        == expected
    )


WORKER = (
    "class Worker:\n"
    "    def first(self, x): return [x]\n"
    "    def second(self, x): return (x, x)\n\n"
)
FORWARDS = (
    "    def first(self, x): return self._worker.first(x)\n"
    "    def second(self, x): return self._worker.second(x)\n"
)
READS_TEXT = (
    "    def lines(self): return self._text.splitlines()\n"
    "    def words(self): return self._text.split()\n"
)


@pytest.mark.parametrize(
    "source",
    [
        "class Facade:\n    _text: str\n" + READS_TEXT,
        "class Facade:\n    _text: 'str | None'\n" + READS_TEXT,
        (
            "class Facade:\n"
            "    def __init__(self, text: str) -> None:\n        self._text = text\n"
            + READS_TEXT
        ),
        (
            "class Facade:\n"
            "    def __init__(self, text) -> None:\n        self._text: str = text\n"
            + READS_TEXT
        ),
        (
            "class Facade:\n    _text: str\n"
            "    def __new__(cls, text: str):\n"
            "        self = super().__new__(cls)\n"
            "        self._text = text\n"
            "        return self\n" + READS_TEXT
        ),
        "from pathlib import Path\n\nclass Facade:\n    _worker: Path\n" + FORWARDS,
        (
            WORKER + "class Facade:\n    _worker: list[Worker]\n"
            "    def first(self, x): return self._worker.append(x)\n"
            "    def second(self, x): return self._worker.remove(x)\n"
        ),
    ],
    ids=[
        "class-annotation",
        "quoted-optional",
        "constructor-parameter",
        "annotated-assignment",
        "new-parameter",
        "class-outside-the-tree",
        "list-of-a-tree-class",
    ],
)
def test_calls_on_a_field_that_is_no_class_of_the_tree_are_its_own_work(
    tmp_path: Path, source: str
) -> None:
    assert symbols(scan(tmp_path, source), "middle-man") == set()


@pytest.mark.parametrize(
    "field",
    [
        "    _worker: Worker\n",
        "    _worker: 'Worker'\n",
        "    _worker: Worker | None\n",
        "    _worker: Optional[Worker]\n",
        "    _worker: type[Worker]\n",
        "    _worker: 'Type[Worker] | None'\n",
        "    def __init__(self, worker: Worker):\n        self._worker = worker\n",
        "    def __init__(self, worker):\n        self._worker = worker\n",
        "",
    ],
    ids=[
        "class-annotation",
        "quoted",
        "union-with-none",
        "optional",
        "the-class-itself",
        "the-class-itself-quoted",
        "constructor-parameter",
        "parameter-without-a-type",
        "no-declaration",
    ],
)
def test_forwarding_to_a_tree_class_or_an_untyped_field_is_a_middle_man(
    tmp_path: Path, field: str
) -> None:
    source = WORKER + "class Facade:\n" + field + FORWARDS
    assert symbols(scan(tmp_path, source), "middle-man") == {"Facade"}


@pytest.mark.parametrize(
    "body,expected",
    [
        (
            (
                "def first(self,x): self._worker.first(x)\n"
                " def second(self,x): self._worker.second(x)"
            ),
            {"Facade"},
        ),
        (
            (
                "async def first(self,x): return await self._worker.first(x)\n"
                " async def second(self,x): await self._worker.second(x)"
            ),
            {"Facade"},
        ),
        ("def first(self,x): return self._worker.first(x)", set()),
        (
            (
                "def first(self,x): return self._a.first(x)\n"
                " def second(self,x): return self._b.second(x)"
            ),
            set(),
        ),
        (
            (
                "def first(self,x): return self._worker.first(tweak(x))\n"
                " def second(self,x): return self._worker.second(x)"
            ),
            set(),
        ),
        (
            (
                "def first(self,x):\n  x += 1\n  return self._worker.first(x)\n"
                " def second(self,x): return self._worker.second(x)"
            ),
            set(),
        ),
    ],
)
def test_middle_man_requires_two_single_calls_to_same_field(
    tmp_path: Path, body: str, expected: set[str]
) -> None:
    assert symbols(scan(tmp_path, "class Facade:\n " + body), "middle-man") == expected


@pytest.mark.parametrize(
    "body,expected",
    [
        (
            (
                "def a(self): return self.x\n def b(self): return self.y\n"
                " def c(self): return self.z"
            ),
            {"C"},
        ),
        (
            (
                "def a(self): return self.x\n def b(self): return self.x+self.y\n"
                " def c(self): return self.y"
            ),
            set(),
        ),
        (
            (
                "def a(self): return self.helper()\n"
                " def b(self): return self.helper()\n"
                " def helper(self): return 1"
            ),
            set(),
        ),
        ("def a(self): return self.x\n def b(self): return self.y", set()),
        (
            (
                "def a(self): return self.x\n @staticmethod\n def b(): return 1\n"
                " @classmethod\n def c(cls): return 2"
            ),
            set(),
        ),
    ],
)
def test_lcom4_shared_fields_calls_and_minimum_methods(
    tmp_path: Path, body: str, expected: set[str]
) -> None:
    assert symbols(scan(tmp_path, "class C:\n " + body), "split-cohesion") == expected


@pytest.mark.parametrize("initializer", ["__init__", "__new__", "__post_init__"])
def test_lcom4_initializers_do_not_connect_or_count(
    tmp_path: Path, initializer: str
) -> None:
    body = (
        f"class C:\n def {initializer}(self): self.x=self.y=self.z=0\n"
        " def a(self): return self.x\n def b(self): return self.y\n"
        " def c(self): return self.z"
    )
    rows = scan(tmp_path, body)
    assert symbols(rows, "split-cohesion") == {"C"}
    assert next(r["detail"] for r in rows if r["rule"] == "split-cohesion") == "LCOM4=3"


@pytest.mark.parametrize("count,expected", [(400, set()), (401, {"<module>"})])
def test_module_size_cap(tmp_path: Path, count: int, expected: set[str]) -> None:
    assert symbols(scan(tmp_path, "value = 0\n" * count), "size-cap") == expected


@pytest.mark.parametrize("count,expected", [(25, set()), (26, {"C"})])
def test_method_count_cap(tmp_path: Path, count: int, expected: set[str]) -> None:
    source = "class C:\n" + "\n".join(
        f" def m{i}(self): return self.value" for i in range(count)
    )
    assert symbols(scan(tmp_path, source), "size-cap") == expected


@pytest.mark.parametrize("count,expected", [(5, set()), (6, {"f"})])
def test_parameter_cap(tmp_path: Path, count: int, expected: set[str]) -> None:
    args = ",".join(f"p{i}:Value" for i in range(count))
    assert symbols(scan(tmp_path, f"def f({args}): pass"), "size-cap") == expected


@pytest.mark.parametrize("count,expected", [(10, set()), (11, {"f"})])
def test_complexity_cap(tmp_path: Path, count: int, expected: set[str]) -> None:
    source = "def f(x):\n" + "\n".join(f" if x == {i}: pass" for i in range(count - 1))
    assert symbols(scan(tmp_path, source), "size-cap") == expected


@pytest.mark.parametrize("source", ["", "def broken("])
def test_empty_or_invalid_source_is_safe(tmp_path: Path, source: str) -> None:
    assert scan(tmp_path, source) == []


@pytest.mark.parametrize("terminal", ["return 1", "raise ValueError()"])
def test_contiguous_terminal_if_arms(tmp_path: Path, terminal: str) -> None:
    body = "\n".join(f" if kind == {i}: {terminal}" for i in range(3))
    assert symbols(scan(tmp_path, "def fee(kind):\n" + body), "tag-switch") == {"fee"}


@pytest.mark.parametrize(
    "middle", [" pass\n", " if other: return 1\n", " for x in xs:\n  pass\n"]
)
def test_early_return_arms_cannot_cross_other_statements(
    tmp_path: Path, middle: str
) -> None:
    body = (
        " if kind == 1: return 1\n"
        + middle
        + " if kind == 2: return 2\n if kind == 3: return 3"
    )
    assert not symbols(scan(tmp_path, "def fee(kind):\n" + body), "tag-switch")


def test_early_return_arms_do_not_cross_nested_function_bodies(tmp_path: Path) -> None:
    source = (
        "def fee(kind):\n if kind == 1: return 1\n"
        " def nested():\n  if kind == 2: return 2\n  if kind == 3: return 3"
    )
    assert not symbols(scan(tmp_path, source), "tag-switch")


def test_early_return_chain_inside_nested_block(tmp_path: Path) -> None:
    source = (
        "def fee(kind):\n try:\n"
        + "\n".join(f"  if kind == {i}: return {i}" for i in range(3))
        + "\n except ValueError:\n  return 0"
    )
    assert symbols(scan(tmp_path, source), "tag-switch") == {"fee"}


@pytest.mark.parametrize(
    "decorator",
    [
        "property",
        "cached_property",
        "functools.cached_property",
        "value.setter",
        "value.deleter",
    ],
)
def test_lcom4_accessors_do_not_count_as_methods(
    tmp_path: Path, decorator: str
) -> None:
    source = "class C:\n" + "\n".join(
        f" @{decorator}\n def {name}(self): return self._{name}"
        for name in ("a", "b", "c")
    )
    assert not symbols(scan(tmp_path, source), "split-cohesion")


def test_lcom4_accessor_body_cannot_connect_business_methods(tmp_path: Path) -> None:
    source = (
        "class C:\n @property\n def data(self): return self.x+self.y+self.z\n"
        " def a(self): return self.x\n def b(self): return self.y\n"
        " def c(self): return self.z"
    )
    rows = scan(tmp_path, source)
    assert next(r["detail"] for r in rows if r["rule"] == "split-cohesion") == "LCOM4=3"


@pytest.mark.parametrize("initializer", ["__init__", "__new__", "__post_init__"])
def test_lcom4_initializers_cannot_reach_three_method_threshold(
    tmp_path: Path, initializer: str
) -> None:
    source = (
        f"class C:\n def {initializer}(self): pass\n"
        " def a(self): return self.x\n def b(self): return self.y"
    )
    assert not symbols(scan(tmp_path, source), "split-cohesion")


def test_lcom4_nested_body_does_not_add_edges(tmp_path: Path) -> None:
    source = (
        "class C:\n def a(self):\n  def inner(): return self.y\n  return self.x\n"
        " def b(self): return self.y\n def c(self): return self.x"
    )
    rows = scan(tmp_path, source)
    assert next(r["detail"] for r in rows if r["rule"] == "split-cohesion") == "LCOM4=2"


def test_size_cap_combines_function_measures(tmp_path: Path) -> None:
    source = "def f(a:Value,b:Value,c:Value,d:Value,e:Value,f:Value):\n" + "\n".join(
        f" if a == {i}: pass" for i in range(10)
    )
    rows = [r for r in scan(tmp_path, source) if r["rule"] == "size-cap"]
    assert len(rows) == 1
    assert rows[0]["detail"] == "params=6 > 5; complexity=11 > 10"


def test_size_cap_excludes_posonly_receiver_and_variadics(tmp_path: Path) -> None:
    source = (
        "class C:\n"
        " def f(self,a:Value,b:Value,c:Value,d:Value,e:Value,/,*args,**kwargs): pass"
    )
    assert not symbols(scan(tmp_path, source), "size-cap")


def test_size_cap_uses_code_lines_not_docstrings_or_comments(tmp_path: Path) -> None:
    source = '"""\n' + "doc\n" * 401 + '"""\n' + "# comment\n" * 500 + "value=0\n" * 400
    assert not symbols(scan(tmp_path, source), "size-cap")


def test_declared_layers_leave_shape_rules_as_with_no_config(tmp_path: Path) -> None:
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text("def f(a:int,b:str,c:str): pass")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.oo-ratchet.layers.application]\nprefixes = ["model"]\nimports = []\n'
    )
    doc = json.loads(design_json(root))
    rows = [row for row in doc["findings"] if row["rule"] in RULES]
    assert symbols(rows, "primitive-params") == {"f"}


STORED_CALL = (
    "class Check:\n"
    " def __init__(self, gauge, target):\n"
    "  self._gauge = gauge\n  self._target = target\n"
)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (" def standing(self): return self._gauge.measure(self._target)", {"Check"}),
        (" def standing(self, at): return self._gauge.measure(at)", set()),
        (" def standing(self): return self._gauge.measure(self._target) + 1", set()),
        (" def standing(self): return measure(self._gauge)", set()),
        (
            (
                " def standing(self): return self._gauge.measure(self._target)\n"
                " def _help(self): return 1"
            ),
            set(),
        ),
        (
            " @property\n def standing(self): return self._gauge.measure(self._target)",
            set(),
        ),
    ],
)
def test_hollow_class_is_a_stored_call(
    tmp_path: Path, body: str, expected: set[str]
) -> None:
    rows = scan(tmp_path, STORED_CALL + body)
    assert symbols(rows, "hollow-class") == expected


def test_hollow_class_names_the_field_it_forwards_to(tmp_path: Path) -> None:
    body = " def standing(self): return self._gauge.measure(self._target)"
    rows = scan(tmp_path, STORED_CALL + body)
    assert [r["detail"] for r in rows if r["rule"] == "hollow-class"] == [
        "standing only forwards one call to self._gauge"
    ]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (" def run(self): return _a(self._x) + _b(self._x)", {"Work"}),
        (" def run(self): return _a(self._x) + _a(self._x)", set()),
        (" def run(self): return _a(self._x) + len(self._x)", set()),
        (
            (
                " def run(self): return _a(self._x) + self._more()\n"
                " def _more(self): return _b(self._x)"
            ),
            set(),
        ),
        (" @staticmethod\n def run(x): return _a(x) + _b(x)", set()),
    ],
)
def test_hollow_class_beside_the_functions_that_do_its_work(
    tmp_path: Path, body: str, expected: set[str]
) -> None:
    source = (
        "def _a(x): return x\n\ndef _b(x): return x\n\n"
        "class Work:\n def __init__(self, x):\n  self._x = x\n" + body
    )
    rows = scan(tmp_path, source)
    assert symbols(rows, "hollow-class") == expected
    if expected:
        assert [r["detail"] for r in rows if r["rule"] == "hollow-class"] == [
            "run hands its work to module functions: _a, _b"
        ]


@pytest.mark.parametrize(
    "head",
    [
        "from typing import Protocol\nclass Port(Protocol):\n def run(self): ...\n",
        (
            "from abc import ABC, abstractmethod\n"
            "class Port(ABC):\n @abstractmethod\n def run(self): ...\n"
        ),
    ],
)
def test_hollow_class_skips_a_method_an_interface_declares(
    tmp_path: Path, head: str
) -> None:
    source = (
        head + "def _a(x): return x\n\ndef _b(x): return x\n\n"
        "class Work:\n def __init__(self, x):\n  self._x = x\n"
        " def run(self): return _a(self._x) + _b(self._x)\n"
    )
    assert not symbols(scan(tmp_path, source), "hollow-class")


def test_hollow_class_skips_a_subclass(tmp_path: Path) -> None:
    source = (
        "class Base:\n def other(self): return 1\n def more(self): return 2\n"
        + STORED_CALL.replace("class Check:", "class Check(Base):")
        + " def standing(self): return self._gauge.measure(self._target)"
    )
    assert not symbols(scan(tmp_path, source), "hollow-class")


BUNDLE = (
    "from dataclasses import dataclass\n\n"
    "@dataclass(frozen=True)\nclass {name}:\n config: int\n path: str\n{extra}\n"
)
HOLDER = (
    "class Scan:\n _settings: {name}\n"
    " def __init__(self):\n  self._settings = {name}(1, 'a')\n"
    " def config(self): return self._settings.config\n"
    " def path(self): return self._settings.path\n"
    " def both(self): return (self._settings.config, self._settings.path)\n"
)


@pytest.mark.parametrize(
    ("name", "extra", "tail", "expected"),
    [
        ("_Settings", "", "", {"_Settings"}),
        ("Settings", "", "", set()),
        ("_Settings", " other: int\n more: int\n", "", set()),
        ("_Settings", " def total(self): return self.config\n", "", set()),
        ("_Settings", " A: ClassVar[int] = 1\n B: Final = 2\n", "", {"_Settings"}),
        ("_Settings", "", "_Settings.config = 1\n", set()),
        ("_Settings", "", "def make(): return _Settings(1, 'a')\n", set()),
        ("_Settings", "", "class Other:\n _kept: _Settings\n", set()),
    ],
)
def test_private_bundle_held_by_one_class(
    tmp_path: Path, name: str, extra: str, tail: str, expected: set[str]
) -> None:
    source = BUNDLE.format(name=name, extra=extra) + HOLDER.format(name=name) + tail
    rows = scan(tmp_path, source)
    assert symbols(rows, "private-bundle") == expected
    if expected:
        assert [r["detail"] for r in rows if r["rule"] == "private-bundle"] == [
            "2 fields held only by Scan"
        ]


def test_private_bundle_kept_in_a_container_is_a_record(tmp_path: Path) -> None:
    source = BUNDLE.format(name="_Row", extra="") + (
        "class Table:\n _rows: list[_Row]\n"
        " def __init__(self):\n  self._rows = [_Row(1, 'a')]\n"
        " def size(self): return len(self._rows)\n"
        " def first(self): return self._rows[0]\n"
        " def last(self): return self._rows[-1]\n"
    )
    assert not symbols(scan(tmp_path, source), "private-bundle")


ONE_CALL = (
    "class Price:\n def __init__(self, items):\n  self._items = items\n"
    " def total(self, tax): return sum(self._items) + tax\n"
)


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ("def bill(items): return Price(items).total(2)\n", {"Price"}),
        ("def bill(items):\n p = Price(items)\n return p.total(2)\n", {"Price"}),
        (
            "def bill(items):\n p = Price(items)\n return p.total(2) + p.total(3)\n",
            set(),
        ),
        ("def bill(items):\n p = Price(items)\n p.total(2)\n return p\n", set()),
        ("def bill(items):\n p = q = Price(items)\n return p.total(2)\n", set()),
        (
            (
                "def bill(items):\n p = Price(items)\n"
                " for tax in (1, 2):\n  p.total(tax)\n"
            ),
            set(),
        ),
        (
            "def bill(items):\n p = Price(items)\n return lambda: p.total(2)\n",
            set(),
        ),
        ("def bill(items): return Price(items).__str__()\n", set()),
        (
            (
                "def bill(items): return Price(items).total(2)\n\n"
                "def text(items): return Price(items).__str__()\n"
            ),
            set(),
        ),
        (
            "def bill(rows): return [Price(items).total(2) for items in rows]\n",
            {"Price"},
        ),
        ("def bill(items): return Price(items)\n", set()),
        (
            (
                "def bill(items): return Price(items).total(2)\n\n"
                "def keep(price: Price): return price\n"
            ),
            set(),
        ),
        ("", set()),
    ],
)
def test_hollow_class_is_only_built_and_called_on_the_spot(
    tmp_path: Path, tail: str, expected: set[str]
) -> None:
    rows = scan(tmp_path, ONE_CALL + tail)
    assert symbols(rows, "hollow-class") == expected
    if expected:
        assert [r["detail"] for r in rows if r["rule"] == "hollow-class"] == [
            "every use is Price(...).total(...): a function"
        ]


def test_hollow_class_with_a_second_method_is_not_one_function(tmp_path: Path) -> None:
    source = ONE_CALL + (
        " def count(self): return len(self._items)\n"
        "def bill(items): return Price(items).total(2)\n"
    )
    assert not symbols(scan(tmp_path, source), "hollow-class")


HELPED = (
    "class Price:\n def __init__(self, items):\n  self._items = items\n"
    " def total(self, tax): return self._net() + self._tax(tax)\n"
    " def _net(self): return sum(self._items)\n"
    " @staticmethod\n def _tax(tax): return tax\n"
)
SPOT = "def bill(items): return Price(items).total(2)\n"


def test_hollow_class_is_a_function_and_its_helpers(tmp_path: Path) -> None:
    rows = scan(tmp_path, HELPED + SPOT)
    use = "every use is Price(...).total(...) and no method changes a field"
    assert [r["detail"] for r in rows if r["rule"] == "hollow-class"] == [
        f"{use}: a function and its helpers"
    ]


@pytest.mark.parametrize(
    "helper",
    [
        " def _seen(self, item): self._count = item\n",
        " def _seen(self, item): self._count += item\n",
        " def _seen(self, item): self._items[0] = item\n",
        " def _seen(self, item): del self._items[0]\n",
        " def _seen(self, item): self._items.append(item)\n",
        " def _next(self): return self._items.pop()\n",
        " def _seen(self, item): setattr(self, '_items', item)\n",
        " def _seen(self, item): self.__setattr__('_items', item)\n",
        " def _seen(self, item):\n  rows = self._items\n  rows.insert(0, item)\n",
        " def _seen(self, item):\n  rows = self._items\n  rows[0] = item\n",
        " def _seen(self, item): self._items[0][1] = item\n",
        " def _seen(self, item): self._items[0].append(item)\n",
        " def _seen(self, item): self._items.rates = item\n",
        " async def _seen(self, item): await self._items.put(item)\n",
        " def _seen(self, item): heapq.heappush(self._items, item)\n",
    ],
)
def test_hollow_class_keeps_working_state(tmp_path: Path, helper: str) -> None:
    assert not symbols(scan(tmp_path, HELPED + helper + SPOT), "hollow-class")


@pytest.mark.parametrize(
    "tail",
    [
        "def price(items): return Price(items)\n",
        "def bill(items):\n p = Price(items)\n return p.total(1) + p.total(2)\n",
        "",
    ],
)
def test_hollow_class_with_helpers_that_is_kept(tmp_path: Path, tail: str) -> None:
    assert not symbols(scan(tmp_path, HELPED + tail), "hollow-class")


@pytest.mark.parametrize(
    "extra",
    [
        " def count(self): return len(self._items)\n",
        " def __len__(self): return len(self._items)\n",
    ],
)
def test_hollow_class_with_helpers_and_more_to_say(tmp_path: Path, extra: str) -> None:
    assert not symbols(scan(tmp_path, HELPED + extra + SPOT), "hollow-class")


WIDE = (
    "class Price:\n"
    " def __new__(cls, items, rate, fee, cap):\n  self = super().__new__(cls)\n"
    "  self._items = items\n  self._rate = rate\n"
    "  self._fee = fee\n  self._cap = cap\n  return self\n"
)
WIDE_SPOT = "def bill(items): return Price(items, 2, 3, 4).total(2)\n"
TWO = (
    "class Price:\n _items: list[int]\n _rate: int\n"
    " def __new__(cls, items, rate):\n  self = super().__new__(cls)\n"
    "  self._items = items\n  self._rate = rate\n  return self\n"
)
TWO_SPOT = "def bill(items): return Price(items, 3).total(2)\n"


@pytest.mark.parametrize(
    "body",
    [
        " def total(self, tax): return sum(self._items) * self._rate + tax\n",
        (
            " def total(self, tax): return self._net() * self._rate + tax\n"
            " def _net(self): return sum(self._items)\n"
        ),
        (
            " def total(self, tax): return self._net() + tax\n"
            " def _net(self): return sum(self._items) * self._rate\n"
        ),
    ],
    ids=["one method", "a helper reads one field", "a helper reads both fields"],
)
def test_hollow_class_is_the_same_with_a_helper_pulled_out(
    tmp_path: Path, body: str
) -> None:
    """Rewritten as functions, none takes over 4 parameters: each is reported."""
    assert symbols(scan(tmp_path, TWO + body + TWO_SPOT), "hollow-class") == {"Price"}


@pytest.mark.parametrize(
    "body",
    [
        " def total(self, tax): return sum(self._items) + tax\n",
        (
            " def total(self, tax): return self._net(tax, 1)\n"
            " def _net(self, tax, more): return sum(self._items) + tax + more\n"
        ),
    ],
    ids=["one method", "with a helper"],
)
def test_hollow_class_is_kept_when_its_function_would_take_five_parameters(
    tmp_path: Path, body: str
) -> None:
    """``total`` as a function takes its own parameter and the constructor's four."""
    assert not symbols(scan(tmp_path, WIDE + body + WIDE_SPOT), "hollow-class")


@pytest.mark.parametrize(
    ("helper", "expected"),
    [
        (
            " def _net(self, tax, more): return self._items[0] + self._rate + tax\n",
            {"Price"},
        ),
        (
            (
                " def _net(self, tax, more): return self._sum() + self._fee + tax\n"
                " def _sum(self): return self._items[0] + self._rate\n"
            ),
            set(),
        ),
        (" def _net(self, tax, more): return use(self) + tax\n", set()),
    ],
    ids=["two fields and two of its own", "three fields through a call", "all of self"],
)
def test_hollow_class_counts_the_fields_a_helper_would_take(
    tmp_path: Path, helper: str, expected: set[str]
) -> None:
    """A helper as a function takes its own parameters and each field it reads."""
    head = (
        "class Price:\n def __new__(cls, items):\n  self = super().__new__(cls)\n"
        "  self._items = items\n  self._rate = 1\n  self._fee = 2\n  return self\n"
        " def total(self, tax): return self._net(tax, 1)\n"
    )
    assert symbols(scan(tmp_path, head + helper + SPOT), "hollow-class") == expected


FIVE = ["a", "b", "c", "d", "e"]
READS_FIVE = " def _sum(self): return " + " + ".join(f"self._{n}" for n in FIVE) + "\n"


@pytest.mark.parametrize(
    "head",
    [
        "@record\nclass Price:\n" + "".join(f" _{n}: int\n" for n in FIVE),
        (
            "class Price:\n def __init__(self, rows):\n"
            "  for name, value in rows: object.__setattr__(self, name, value)\n"
        ),
    ],
    ids=["a generated constructor", "fields the constructor sets by name"],
)
def test_hollow_class_counts_fields_it_cannot_see_assigned(
    tmp_path: Path, head: str
) -> None:
    """``_sum`` as a function takes the five fields it reads, however they are set."""
    body = " def total(self, tax): return self._sum() + tax\n" + READS_FIVE
    assert not symbols(scan(tmp_path, head + body + SPOT), "hollow-class")


def test_hollow_class_does_not_count_a_class_constant_as_a_field(
    tmp_path: Path,
) -> None:
    source = (
        "class Price:\n RATE = 2\n LIMIT: ClassVar[int] = 9\n"
        " def __init__(self, items):\n  self._items = items\n"
        "  self._a = 1\n  self._b = 2\n"
        " def total(self, tax): return self._net(tax, 1)\n"
        " def _net(self, tax, more):\n"
        "  return self._items[0] + self._a + self.RATE + self.LIMIT + tax\n"
    )
    assert symbols(scan(tmp_path, source + SPOT), "hollow-class") == {"Price"}


def test_hollow_class_beside_its_functions_is_kept_when_too_wide(
    tmp_path: Path,
) -> None:
    """``total`` as a function would take the constructor's five and its own."""
    source = (
        "def net(x): return x\n\ndef tax(x): return x\n\n"
        "class Price:\n def __init__(self, a, b, c, d, e):\n"
        "  self._a = a\n  self._b = b\n  self._c = c\n  self._d = d\n  self._e = e\n"
        " def total(self, t):\n"
        "  return net(self._a) + tax(self._b) + self._c + self._d + self._e + t\n"
        "def keep(): return Price(1, 2, 3, 4, 5)\n"
    )
    assert not symbols(scan(tmp_path, source), "hollow-class")


@pytest.mark.parametrize(
    "head",
    [
        "class Price:\n def __init__(self, rows): self.fill(rows)\n",
        (
            "class Price:\n a = b = c = d = e = 0\n"
            " def __init__(self, a, b):\n"
            "  self.a = a\n  self.b = b\n  self.c = 1\n  self.d = 2\n  self.e = 3\n"
        ),
    ],
    ids=["a local of the same name", "a field over a class constant"],
)
def test_hollow_class_counts_a_field_that_shares_a_name(
    tmp_path: Path, head: str
) -> None:
    """``_sum`` reads five fields whatever else in the class has their names."""
    body = (
        " def total(self, tax):\n  a = b = c = d = e = tax\n"
        "  return self._sum() + a + b + c + d + e\n"
        " def _sum(self): return self.a + self.b + self.c + self.d + self.e\n"
    )
    assert not symbols(scan(tmp_path, head + body + SPOT), "hollow-class")


def test_hollow_class_takes_the_constructor_callers_use(tmp_path: Path) -> None:
    """``__post_init__`` is called by the constructor, not by the class's users."""
    source = (
        "class Price:\n def __init__(self, items): self.__post_init__(items, 1, 2, 3)\n"
        " def __post_init__(self, items, a, b, c): self._items = items\n"
        " def total(self, tax): return sum(self._items) + tax\n"
    )
    assert symbols(scan(tmp_path, source + SPOT), "hollow-class") == {"Price"}


def test_hollow_class_reads_a_field_through_a_local(tmp_path: Path) -> None:
    helper = " def _first(self):\n  rows = self._items\n  return rows[0]\n"
    rows = scan(tmp_path, HELPED + helper + SPOT)
    assert symbols(rows, "hollow-class") == {"Price"}


def test_hollow_class_with_helpers_needs_no_constructor(tmp_path: Path) -> None:
    source = (
        "class Price:\n def total(self, tax): return self._tax(tax)\n"
        " def _tax(self, tax): return tax\n"
        "def bill(): return Price().total(2)\n"
    )
    assert symbols(scan(tmp_path, source), "hollow-class") == {"Price"}


def test_hollow_class_used_on_the_spot_is_no_interface(tmp_path: Path) -> None:
    head = (
        "from typing import Protocol\n"
        "class Sum(Protocol):\n def total(self, tax): ...\n"
    )
    source = head + ONE_CALL + "def bill(items): return Price(items).total(2)\n"
    assert symbols(scan(tmp_path, source), "hollow-class") == {"Price"}


@pytest.mark.parametrize(
    ("other", "expected"),
    [
        ("from pkg.model import Price\nCOST = Price([1]).total(2)\n", {"Price"}),
        ("from pkg.model import Price\nKEPT = Price([1])\n", set()),
    ],
)
def test_hollow_class_reads_its_uses_across_modules(
    tmp_path: Path, other: str, expected: set[str]
) -> None:
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(ONE_CALL)
    (root / "bill.py").write_text(other)
    rows = json.loads(design_json(root))["findings"]
    assert symbols(rows, "hollow-class") == expected


def test_sub_scale_rules_fail_the_design_check() -> None:
    assert {Rules.HOLLOW_CLASS, Rules.PRIVATE_BUNDLE} <= Rules.GATE_CAPABLE


@pytest.mark.parametrize(
    "head",
    [
        (
            "class Price:\n def __new__(cls, items) -> Price:\n"
            "  self = super().__new__(cls)\n  self._items = items\n  return self\n"
        ),
        (
            "class Price:\n LIMIT = 3\n"
            " def __init__(self, items): self._items = items[: Price.LIMIT]\n"
        ),
    ],
    ids=["an annotation", "a class constant"],
)
def test_hollow_class_names_itself_in_its_own_body(tmp_path: Path, head: str) -> None:
    """A class's own name inside its body is not a use that keeps an instance."""
    source = head + " def total(self, tax): return sum(self._items) + tax\n"
    assert symbols(scan(tmp_path, source + SPOT), "hollow-class") == {"Price"}


KEEPS = {
    "an alias that builds": "  cls = Price\n  KEPT.append(cls(tax))\n  return tax\n",
    "the class as an argument": "  KEPT.extend(map(Price, [1, 2]))\n  return tax\n",
    "object.__new__": "  KEPT.append(object.__new__(Price))\n  return tax\n",
    "a class method that builds": "  KEPT.append(Price._of(1))\n  return tax\n",
    "a subclass": "  class Sub(Price): pass\n  KEPT.append(Sub(1))\n  return tax\n",
    "the class stored": "  KEPT.append(Price)\n  return tax\n",
    "the class returned": "  return Price\n",
    "the class in a lambda": "  KEPT.append(lambda: Price)\n  return tax\n",
    "a parameter of its own type": "  return tax\n def _join(self, o: Price): pass\n",
}


@pytest.mark.parametrize("body", KEEPS.values(), ids=KEEPS.keys())
def test_hollow_class_is_kept_when_its_own_body_lets_it_escape(
    tmp_path: Path, body: str
) -> None:
    """A mention in the body that can keep an instance or the class is a use."""
    source = (
        "KEPT = []\nclass Price:\n def __init__(self, items): self._items = items\n"
        " @classmethod\n def _of(cls, items): return cls(items)\n"
        " def total(self, tax):\n" + body
    )
    assert not symbols(scan(tmp_path, source + SPOT), "hollow-class")


def test_hollow_class_is_kept_when_its_method_returns_its_own_type(
    tmp_path: Path,
) -> None:
    """``-> Price`` on a method says an instance comes back to the caller."""
    source = (
        "class Price:\n def __init__(self, items): self._items = items\n"
        " def total(self, tax) -> Price: return self\n"
    )
    assert not symbols(scan(tmp_path, source + SPOT), "hollow-class")


def test_hollow_class_is_kept_when_a_nested_class_shares_its_name(
    tmp_path: Path,
) -> None:
    """Two classes of one name: neither body's mentions are known to be its own."""
    source = (
        "class Price:\n LIMIT = 3\n def __init__(self, items): self._items = items\n"
        " def total(self, tax): return sum(self._items)\n"
        "class Shop:\n class Price:\n  def keep(self, held): self.held = Price.LIMIT\n"
    )
    assert not symbols(scan(tmp_path, source + SPOT), "hollow-class")


def test_hollow_class_is_kept_when_a_decorated_method_is_called_by_name(
    tmp_path: Path,
) -> None:
    """Only ``@staticmethod`` is known to build nothing; an alias may be a builder."""
    source = (
        "from builtins import classmethod as cm\nKEPT = []\n"
        "class Price:\n def __init__(self, items): self._items = items\n"
        " @cm\n def _of(cls, items): return cls(items)\n"
        " def total(self, tax):\n  KEPT.append(Price._of(1))\n  return tax\n"
    )
    assert not symbols(scan(tmp_path, source + SPOT), "hollow-class")


def test_hollow_class_reads_a_type_check_as_no_use(tmp_path: Path) -> None:
    """``isinstance(x, Price)`` in the body keeps no instance."""
    source = (
        "class Price:\n def __init__(self, items): self._items = items\n"
        " def total(self, tax): return isinstance(tax, Price) + sum(self._items)\n"
    )
    assert symbols(scan(tmp_path, source + SPOT), "hollow-class") == {"Price"}


def test_hollow_class_that_builds_itself_is_kept(tmp_path: Path) -> None:
    """A class that makes another of itself has an instance outlive the call."""
    source = (
        "class Price:\n def __init__(self, items): self._items = items\n"
        " def total(self, tax): return Price(self._items[1:])\n"
    )
    assert not symbols(scan(tmp_path, source + SPOT), "hollow-class")


KEPT = "class Bill:\n _price: Price\n def __init__(self, items):\n"
BUILT = "  self._price = Price(items)\n"
DUE = " def due(self, tax): return self._price.total(tax)\n"
PAY = "def pay(items): return Bill(items).due(2)\n"


@pytest.mark.parametrize(
    ("holder", "tail", "expected"),
    [
        (KEPT + BUILT + DUE, PAY, {"Price", "Bill"}),
        (KEPT + BUILT + DUE, PAY + SPOT, {"Price", "Bill"}),
        (KEPT + BUILT + DUE, "def pay(items): return Bill(items)\n", set()),
        (KEPT + BUILT + DUE, PAY + "def keep(p: Price): return p\n", {"Bill"}),
        (
            KEPT + BUILT + DUE,
            PAY + "def text(items): return Price(items).__str__()\n",
            {"Bill"},
        ),
        (
            KEPT + BUILT + " def due(self, tax):\n"
            "  return self._price.total(tax) + self._price.total(0)\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + " def due(self, taxes):\n"
            "  return [self._price.total(t) for t in taxes]\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + " def due(self, tax): return str(self._price)\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + " def due(self, tax): return self._net(tax)\n"
            " def _net(self, tax): return self._price.total(tax)\n",
            PAY,
            {"Price", "Bill"},
        ),
        (
            KEPT + BUILT + " def due(self, taxes):\n"
            "  return [self._net(t) for t in taxes]\n"
            " def _net(self, tax): return self._price.total(tax)\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + " def due(self, tax):\n"
            "  return self._net(tax) + self._net(0)\n"
            " def _net(self, tax): return self._price.total(tax)\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + "  self._items = items\n"
            " def due(self, tax):\n  self._price = Price(self._items)\n"
            "  return self._price.total(tax)\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + DUE + "class Desk:\n def __init__(self, items):\n"
            "  self._bill = Bill(items)\n"
            " def pay(self, tax): return self._bill.due(tax)\n",
            "def pay(items): return Desk(items).pay(2)\n",
            {"Price", "Bill", "Desk"},
        ),
        (
            KEPT + BUILT + "  self._peer = items\n"
            " def due(self, tax): return self._peer._price.total(tax)\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + " def due(self, peer): return peer._price.total(1)\n",
            PAY,
            {"Bill"},
        ),
        (
            KEPT + "  for item in items:\n   self._price = Price(item)\n" + DUE,
            PAY,
            {"Bill"},
        ),
        (
            KEPT + "  self._price = self._spare = Price(items)\n" + DUE,
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + "  self._hook = print\n"
            " def due(self, tax):\n  self._hook(tax)\n  self.__init__(tax)\n"
            "  return self._price.total(tax)\n",
            PAY,
            {"Price", "Bill"},
        ),
        (
            KEPT + "  items._price = Price(items)\n" + DUE,
            PAY,
            {"Bill"},
        ),
        (
            KEPT + BUILT + " @staticmethod\n"
            " def due(peer): return peer._price.total(1)\n",
            PAY,
            set(),
        ),
        (
            KEPT + BUILT + " def due(self, peer): return peer._net(1)\n"
            " def _net(self, tax): return self._price.total(tax)\n",
            PAY,
            {"Bill"},
        ),
    ],
)
def test_hollow_class_kept_in_a_field_of_a_hollow_class(
    tmp_path: Path, holder: str, tail: str, expected: set[str]
) -> None:
    """A class a hollow class keeps to call once is used on the spot too (PL-2484)."""
    rows = scan(tmp_path, ONE_CALL + holder + tail)
    assert symbols(rows, "hollow-class") == expected


def test_hollow_class_is_sheltered_by_a_keeper_name_two_classes_share(
    tmp_path: Path,
) -> None:
    """One hollow Bill does not make a class kept by another Bill hollow (PL-2484)."""
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "other.py").write_text(
        "class Bill:\n def __init__(self, items):\n  self._price = Price(items)\n"
        " def due(self, tax): return self._price.total(tax)\n"
        " def owed(self): return 0\n"
        "def pay2(items): return Bill(items).due(2)\n"
    )
    plain = "class Bill:\n def __init__(self, items): self._items = items\n"
    rows = scan_at(root, ONE_CALL + plain + " def due(self, tax): return tax\n" + PAY)
    assert "Price" not in symbols(rows, "hollow-class")


def test_hollow_class_names_the_class_that_keeps_it(tmp_path: Path) -> None:
    rows = scan(tmp_path, ONE_CALL + KEPT + BUILT + DUE + PAY)
    details = {r["symbol"]: r["detail"] for r in rows if r["rule"] == "hollow-class"}
    assert details == {
        "Bill": "every use is Bill(...).due(...): a function",
        "Price": "every use is Price(...).total(...), counting the one kept in a"
        " field of hollow Bill: a function",
    }


def test_hollow_class_kept_by_a_stored_call_is_not_on_the_spot(tmp_path: Path) -> None:
    source = (
        "class Price:\n def __init__(self, items):\n  self._items = items\n"
        " def total(self): return sum(self._items)\n"
        "class Bill:\n def __init__(self, items):\n  self._price = Price(items)\n"
        " def due(self): return self._price.total()\n"
        "def pay(items): return Bill(items)\n"
    )
    assert symbols(scan(tmp_path, source), "hollow-class") == {"Bill"}


HOLLOW_SCORER = (
    "class Scorer:\n"
    " def {ctor}(self, path: str, source: str, tag: str):\n"
    "  self._path = path\n  self._source = source\n  self._tag = tag\n"
    " def score(self): return len(self._path + self._source + self._tag)\n"
)
SCORED_ON_THE_SPOT = "def run(a): return Scorer('p', a.text, 't').score()\n"
SCORER_KEPT = "def run(a):\n s = Scorer('p', a.text, 't')\n return s, s.score()\n"


@pytest.mark.parametrize("ctor", ["__init__", "__new__"])
@pytest.mark.parametrize(
    ("use", "expected"),
    [(SCORED_ON_THE_SPOT, {"Scorer.{ctor}"}), (SCORER_KEPT, set[str]())],
)
def test_primitive_params_counts_the_constructor_of_a_hollow_class(
    tmp_path: Path, ctor: str, use: str, expected: set[str]
) -> None:
    """A hollow class is a function: its constructor's parameters are the function's.

    A class that is kept as an object is not hollow: its constructor may take
    primitives, as the small type that holds them must.
    """
    rows = scan(tmp_path, HOLLOW_SCORER.format(ctor=ctor) + use)
    assert bool(symbols(rows, "hollow-class")) is bool(expected)
    assert symbols(rows, "primitive-params") == {s.format(ctor=ctor) for s in expected}


def test_primitive_params_skips_the_constructor_of_a_private_hollow_class(
    tmp_path: Path,
) -> None:
    """A private hollow class is a private function, which the check does not read."""
    source = (HOLLOW_SCORER.format(ctor="__init__") + SCORED_ON_THE_SPOT).replace(
        "Scorer", "_Scorer"
    )
    rows = scan(tmp_path, source)
    assert symbols(rows, "hollow-class") == {"_Scorer"}
    assert symbols(rows, "primitive-params") == set()


NEW_PRICE = (
    "class Price:\n _items: list\n def __new__(cls, items):\n"
    "  self = super().__new__(cls)\n  self._items = items\n  return self\n"
    " def total(self, tax): return sum(self._items) + tax\n"
)
STORED = "  self._items = items\n"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (ONE_CALL.replace(STORED, STORED + "  LOG.append(self)\n"), set()),
        (ONE_CALL.replace(STORED, STORED + "  LOG['last'] = self\n"), set()),
        (ONE_CALL.replace(STORED, STORED + "  register(self)\n"), set()),
        (ONE_CALL + " def _me(self): return self\n", set()),
        (ONE_CALL + " def _again(self): return [self]\n", set()),
        (ONE_CALL + " def _net(self): return use(self)\n", set()),
        (NEW_PRICE.replace(STORED, STORED + "  LOG.append(self)\n"), set()),
        (ONE_CALL + " def _kind(self): return type(self).__name__\n", {"Price"}),
        (ONE_CALL + " def _is(self): return isinstance(self, Price)\n", {"Price"}),
        (ONE_CALL + " def _n(self): return len(self._items)\n", {"Price"}),
        (NEW_PRICE, {"Price"}),
    ],
)
def test_hollow_class_that_hands_its_instance_out_is_not_short_lived(
    tmp_path: Path, source: str, expected: set[str]
) -> None:
    """A class whose method stores, passes or returns its instance is kept (PL-2487)."""
    rows = scan(tmp_path, source + SPOT)
    assert not symbols(rows, "parse-error")
    assert ast.parse(source)
    assert symbols(rows, "hollow-class") == expected


NEW_HEAD = "class Price:\n _items: list\n def __new__(cls, items):\n"
NEW_TAIL = " def total(self, tax): return sum(self._items) + tax\n"
MADE = "  self = super().__new__(cls)\n  self._items = items\n"
ANNOTATED = "  me: object = super().__new__(cls)\n  me._items = items\n"
CAST_MADE = "  self = cast('Self', super().__new__(cls))\n  self._items = items\n"
FACTORY_MADE = "  self = make(cls)\n  self._items = items\n"
OTHER_MADE = "  other = Reg.__new__(Reg)\n"
PASSED_BACK = "  if isinstance(items, list): return items\n"
SINGLETON = (
    "  cls._one = super().__new__(cls)\n  cls._one._items = items\n  return cls._one\n"
)
TWO_MADE = (
    "  if items:\n   a = super().__new__(cls)\n   a._items = items\n"
    "   LOG.append(a)\n   return a\n"
    "  b = super().__new__(cls)\n  b._items = []\n  return b\n"
)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (MADE + "  cls._last = self\n  return cls._last\n", set()),
        (MADE + "  CACHE[1] = self\n  return CACHE[1]\n", set()),
        (MADE + "  LOG.append(self)\n  return self if items else self\n", set()),
        (MADE + "  LOG.append(self)\n  return cast('Price', self)\n", set()),
        (MADE + "  LOG.append(self)\n  out = self\n  return out\n", set()),
        (TWO_MADE, set()),
        (ANNOTATED + "  LOG.append(me)\n  return me\n", set()),
        (CAST_MADE + "  LOG.append(self)\n  return self\n", set()),
        (FACTORY_MADE + "  LOG.append(self)\n  return self\n", set()),
        (MADE + "  return CACHE.setdefault(1, self)\n", set()),
        (MADE + "  def cb(): return [self]\n  LOG.append(cb)\n  return self\n", set()),
        (MADE + OTHER_MADE + "  LOG.append(other)\n  return self\n", {"Price"}),
        (PASSED_BACK + MADE + "  return self\n", {"Price"}),
        (
            MADE + "  row = []\n  def cb(): return row\n"
            "  LOG.append(row)\n  return self\n",
            {"Price"},
        ),
        (SINGLETON, set()),
        (ANNOTATED + "  return me\n", {"Price"}),
        (MADE + "  return cast('Price', self)\n", {"Price"}),
        (MADE + "  return self if items else self\n", {"Price"}),
    ],
)
def test_hollow_class_reads_what_new_does_with_the_instance(
    tmp_path: Path, body: str, expected: set[str]
) -> None:
    """``__new__`` hands the instance out however it names or returns it (PL-2487)."""
    source = NEW_HEAD + body + NEW_TAIL
    assert ast.parse(source)
    assert symbols(scan(tmp_path, source + SPOT), "hollow-class") == expected


@pytest.mark.parametrize(
    "returned",
    ["return cast('Bill', self)", "return self if items else self"],
)
def test_hollow_class_kept_by_a_keeper_whose_new_returns_an_expression(
    tmp_path: Path, returned: str
) -> None:
    """The keeper's field is its own whatever ``__new__`` returns (PL-2487)."""
    source = (
        "class Price:\n def __init__(self, items):\n  self._items = items\n"
        " def total(self): return sum(self._items)\n"
        "class Bill:\n _price: object\n def __new__(cls, items):\n"
        "  self = super().__new__(cls)\n  self._price = Price(items)\n"
        f"  {returned}\n"
        " def due(self, tax): return self._price.total() + tax\n"
        "def pay(items): return Bill(items).due(1)\n"
    )
    assert symbols(scan(tmp_path, source), "hollow-class") == {"Bill", "Price"}


PLAIN = (
    "class Price:\n def __init__(self, items):\n{init}"
    " def total(self, tax):\n{total}"
    "def pay(items): return Price(items).total(1)\n"
)
SET = "  self._items = items\n"
SUM = "  return sum(self._items) + tax\n"


@pytest.mark.parametrize(
    ("init", "total", "expected"),
    [
        ("  object.__setattr__(self, '_items', items)\n", SUM, {"Price"}),
        ("  setattr(self, '_items', items)\n", SUM, {"Price"}),
        (SET, "  return sum(getattr(self, '_items')) + tax\n", {"Price"}),
        (SET + "  object.__init__(self)\n", SUM, {"Price"}),
        (SET, "  return sum(self._items) + self[0] + tax\n", {"Price"}),
        (SET, "  def f(self): return [self]\n" + SUM, {"Price"}),
        (
            SET,
            "  return sum(map(lambda self: abs(self), self._items)) + tax\n",
            {"Price"},
        ),
        (SET + "  setattr(items, 'owner', self)\n", SUM, set()),
        (SET + "  LOG.append(lambda self=self: self)\n", SUM, set()),
        (SET, "  def f(): return [self]\n" + SUM, set()),
    ],
)
def test_hollow_class_reading_its_own_instance_hands_nothing_out(
    tmp_path: Path, init: str, total: str, expected: set[str]
) -> None:
    """Setting a field by name, indexing, or another scope's ``self`` is no value."""
    source = PLAIN.format(init=init, total=total)
    assert ast.parse(source)
    assert symbols(scan(tmp_path, source), "hollow-class") == expected


def test_hollow_class_stored_on_another_object_in_new_is_not_kept(
    tmp_path: Path,
) -> None:
    """A field of an object another class's ``__new__`` built is not the keeper's."""
    source = (
        "class Price:\n def __init__(self, items):\n  self._items = items\n"
        " def total(self): return sum(self._items)\n"
        "class Bill:\n _price: object\n def __new__(cls, items):\n"
        "  self = super().__new__(cls)\n  other = Reg.__new__(Reg)\n"
        "  other._price = Price(items)\n  return self\n"
        " def due(self, tax): return self._price.total() + tax\n"
        "def pay(items): return Bill(items).due(1)\n"
    )
    assert symbols(scan(tmp_path, source), "hollow-class") == {"Bill"}


@pytest.mark.parametrize(
    ("built", "expected"),
    [("Price(items)", {"Bill", "Price"}), ("make_service(items)", {"Bill"})],
)
def test_hollow_class_named_only_in_a_field_annotation_is_not_kept(
    tmp_path: Path, built: str, expected: set[str]
) -> None:
    """A field's annotation is a kept use only of the class the field is built from."""
    source = (
        "class Price:\n def __init__(self, items=()):\n  self._items = items\n"
        " def quote(self): return sum(self._items)\n"
        "class Bill:\n price: Price\n def __init__(self, items):\n"
        f"  self.price = {built}\n"
        " def due(self, tax): return self.price.quote() + tax\n"
        "def pay(items): return Bill(items).due(1)\n"
    )
    assert symbols(scan(tmp_path, source), "hollow-class") == expected


@pytest.mark.parametrize(
    ("nested", "expected"),
    [
        ("def f(self): self.x = 1", {"Job"}),
        ("class Row:\n   self.x = 1", set[str]()),
        ("def f(self=self): self.x = 1", set[str]()),
    ],
)
def test_single_method_finding_follows_whose_state_a_nested_scope_writes(
    tmp_path: Path, nested: str, expected: set[str]
) -> None:
    body = textwrap.indent(nested, "  ")
    (tmp_path / "model.py").write_text(f"class Job:\n def run(self):\n{body}\n")
    rows = json.loads(design_json(tmp_path))["findings"]
    assert symbols(rows, "stateless-single-method") == expected
