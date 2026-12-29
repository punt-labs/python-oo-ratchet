"""What the domain readers say about each spelling of slots, state, paths, imports."""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

from oo_ratchet.core.domain.astnames import slot_names
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.modules import Module, ModuleIndex
from oo_ratchet.core.domain.path_calls import path_calls
from oo_ratchet.core.domain.project_types import ProjectTypes
from oo_ratchet.core.domain.protocol_imports import ProtocolImports
from oo_ratchet.core.domain.shape import ClassShape
from oo_ratchet.core.domain.state import StateProbe
from oo_ratchet.source_set import SourceSelection


def _class(body: str) -> ast.ClassDef:
    node = ast.parse(f"class A:\n    {body}\n").body[0]
    assert isinstance(node, ast.ClassDef)
    return node


def _module(source: str) -> Module:
    return Module("m", Path("m.py"), ast.parse(source), {}, "m", source)


@pytest.mark.parametrize(
    ("body", "declares", "names"),
    [
        ("pass", False, None),
        ("__slots__ = ()", False, set[str]()),
        ("__slots__ = []", False, set[str]()),
        ("__slots__ = {}", False, set[str]()),
        ("__slots__ = ''", False, {""}),
        ("__slots__ = 'a'", True, {"a"}),
        ("__slots__ = ('a', 'b')", True, {"a", "b"}),
        ("__slots__ = {'a', 'b'}", True, {"a", "b"}),
        ("__slots__ = {'a': 'doc'}", True, {"a"}),
        ("__slots__ = ('a', 'a')", True, None),
        ("__slots__ = ('a', 1)", True, None),
        ("__slots__ = ('a', NAME)", True, None),
        ("__slots__ = names()", True, None),
        ("__slots__ = None", True, None),
        ("x = __slots__ = ('a',)", True, {"a"}),
        ("__slots__ = (); __slots__ = ('a',)", True, set[str]()),
        ("x = ('a',)", False, None),
    ],
)
def test_slots_spellings(body: str, names: set[str] | None, *, declares: bool) -> None:
    node = _class(body)
    assert StateProbe.declares_slots(node) is declares
    assert ClassShape(node).has_state is declares
    assert slot_names(node) == names


@pytest.mark.parametrize(
    ("body", "held"),
    [
        ("x: int", True),
        ("x: ClassVar[int] = 1", False),
        ("x: typing.Final = 1", False),
        ("x = 1", False),
        ("def f(self): self.x = 1", True),
        ("def f(me, /): me.x += 1", True),
        ("def f(self): self.x: int = 1", True),
        ("def f(self): a, (b, self.x) = v", True),
        ("def f(self): self.__dict__['x'] = 1", True),
        ("def f(self): other.x = 1", False),
        ("def f(self): self = 1", False),
        ("def f(self): self.x.y = 1", False),
        ("def f(self): setattr(self, 'x', 1)", True),
        ("def f(self): setattr(other, 'x', 1)", False),
        ("def f(self): setattr()", False),
        ("def f(self): getattr(self, 'x')", False),
        ("def f(self): object.__setattr__(self, 'x', 1)", True),
        ("def f(self): object.__setattr__(other, 'x', 1)", False),
        ("def f(self): self.__setattr__('x', 1)", True),
        ("def f(self): super().__setattr__('x', 1)", True),
        ("def f(self): make().__setattr__('x', 1)", False),
        ("def f(self): a.b.__setattr__('x', 1)", False),
        ("def f(self): (lambda: 0)()", False),
        ("def f(self):\n        if a:\n            def g(): self.x = 1", True),
        ("def f(): x.y = 1", False),
        ("@staticmethod\n    def f(a): a.x = 1", False),
        ("@classmethod\n    def f(cls): cls.x = 1", True),
        ("@classmethod\n    def f(cls): return cls.x", False),
        ("@builtins.staticmethod\n    def f(a): a.x = 1", True),
        ("def __new__(cls):\n        o = super().__new__(cls)\n        o.x = 1", True),
        ("def __new__(cls):\n        o = cls.make()\n        o.x = 1", False),
        ("def __new__(cls):\n        self.x = 1", True),
    ],
)
def test_state_spellings(body: str, *, held: bool) -> None:
    assert ClassShape(_class(body)).has_state is held


# A method body, and whether it writes the method's own instance.
_NESTED = [
    ("def m(self):\n def f(self): self.x = 1", False),
    ("def m(self):\n def f(): self.x = 1", True),
    ("def m(self):\n if a:\n  def f(): self.x = 1", True),
    ("def m(self):\n with a:\n  def f(): self.x = 1", True),
    ("def m(self):\n for i in a:\n  def f(): self.x = 1", True),
    ("def m(self):\n try:\n  pass\n finally:\n  def f(): self.x = 1", True),
    ("def m(self):\n def f():\n  def g(): self.x = 1", True),
    ("def m(self):\n async def f(): self.x = 1", True),
    ("def m(self):\n def f(self):\n  def g(): self.x = 1", False),
    ("def m(self):\n def f(self):\n  g = lambda: setattr(self, 'x', 1)", False),
    ("def m(self):\n if a:\n  def f(self): self.x = 1", False),
    ("def m(self):\n def f(self, /): self.x = 1", False),
    ("def m(self):\n def f(*, self): self.x = 1", False),
    ("def m(self):\n def f(*self): self.x = 1", False),
    ("def m(self):\n def f(**self): self.x = 1", False),
    ("def m(self):\n g = lambda: self.x", False),
    ("def m(self):\n g = lambda: setattr(self, 'x', 1)", True),
    ("def m(self):\n g = lambda self: setattr(self, 'x', 1)", False),
    ("def m(me):\n def f(): me.x = 1", True),
    ("def m(me):\n def f(me): me.x = 1", False),
    ("def m(me):\n def f(self): me.x = 1", True),
    # A class body, and the functions in it, close over the method's receiver.
    ("def m(self):\n class B:\n  self.x = 1", True),
    ("def m(self):\n class B:\n  def f(): self.x = 1", True),
    ("def m(self):\n class B:\n  def f(this): self.y = 2", True),
    ("def m(self):\n class B:\n  def f(self): self.x = 1", False),
    # Early binding: a parameter that defaults to the receiver is the instance.
    ("def m(self):\n def f(self=self): self.x = 1", True),
    ("def m(self):\n def f(self=self, /): self.x = 1", True),
    ("def m(self):\n def f(*, self=self): self.x = 1", True),
    ("def m(self):\n g = lambda self=self: setattr(self, 'x', 1)", True),
    ("def m(self):\n def f(self=other): self.x = 1", False),
    ("def m(self):\n def f(self=self):\n  self = O()\n  self.x = 1", False),
    # What a hidden function evaluates outside its body still runs in the method.
    ("def m(self):\n def f(self, y=setattr(self, 'x', 1)): pass", True),
    ("def m(self):\n def f(self, *, y=setattr(self, 'x', 1)): pass", True),
    ("def m(self):\n @setattr(self, 'x', 1)\n def f(self): pass", True),
    ("def m(self):\n def f(self, y: setattr(self, 'x', 1)): pass", True),
    ("def m(self):\n def f(self) -> setattr(self, 'x', 1): pass", True),
    ("def m(self):\n g = lambda self, y=setattr(self, 'x', 1): 0", True),
    # A function that assigns the name has its own local.
    ("def m(self):\n def f():\n  self = O()\n  self.x = 1", False),
    ("def m(self):\n if a:\n  def f():\n   self = O()\n   self.x = 1", False),
    ("def m(self):\n def f():\n  for self in a: self.x = 1", False),
    ("def m(self):\n def f():\n  with a as self: self.x = 1", False),
    ("def m(self):\n def f():\n  import os as self\n  self.x = 1", False),
    ("def m(self):\n def f():\n  from a import self\n  self.x = 1", False),
    (
        ("def m(self):\n def f():\n  try: pass\n  except E as self: self.x = 1"),
        False,
    ),
    ("def m(self):\n def f():\n  if (self := O()): self.x = 1", False),
    ("def m(self):\n def f():\n  [(self := i) for i in a]\n  self.x = 1", False),
    ("def m(self):\n def f():\n  self = O()\n  def g(): self.x = 1", False),
    ("def m(self):\n def f():\n  nonlocal self\n  self = O()\n  self.x = 1", True),
    ("def m(self):\n def f():\n  self.x = 1\n  def g(): self = O()", True),
    ("def m(self):\n def f():\n  self.x = 1\n  [self for self in a]", True),
    # The class parameter is scoped the same way; the class's own name is not.
    ("@classmethod\ndef m(cls):\n def f(cls): cls.x = 1", False),
    ("@classmethod\ndef m(cls):\n def f():\n  cls = O()\n  cls.x = 1", False),
    ("@classmethod\ndef m(cls):\n def f(): cls.x = 1", True),
    ("@classmethod\ndef m(cls):\n def f(cls): A.x = 1", True),
    # The local a ``__new__`` allocates, in the method or in a factory inside it.
    (
        (
            "def __new__(cls):\n def make():\n  obj = object.__new__(cls)\n"
            "  return obj\n obj = make()\n obj.name = 1\n return obj"
        ),
        True,
    ),
    (
        ("def __new__(cls):\n def f():\n  o = x.__new__(x)\n o = make()\n o.x = 1"),
        True,
    ),
    (
        (
            "def __new__(cls):\n def f():\n  p = x.__new__(x)\n"
            " if a:\n  o = super().__new__(cls)\n o.x = 1"
        ),
        True,
    ),
    # A factory's local the method never assigns names no instance of it.
    (
        (
            "def __new__(cls):\n def make():\n  obj = object.__new__(cls)\n"
            "  return obj\n self = make()\n self.x = 1\n return self"
        ),
        True,
    ),
    ("def __new__(cls):\n o = super().__new__(cls)\n def f(): o.x = 1", True),
    ("def __new__(cls):\n o = super().__new__(cls)\n def f(o): o.x = 1", False),
]


@pytest.mark.parametrize(("method", "held"), _NESTED)
def test_nested_scope_writes(method: str, *, held: bool) -> None:
    body = method.replace("\n", "\n    ")
    assert ClassShape(_class(body)).has_state is held


@pytest.mark.parametrize(
    ("source", "kind", "receiver"),
    [
        ("def f(self): ...", "method", "self"),
        ("async def f(cls, /): ...", "method", "cls"),
        ("def f(self): ...", "function", None),
        ("def f(this): ...", "method", None),
        ("def f(): ...", "method", None),
        ("@staticmethod\ndef f(self): ...", "method", None),
        ("@builtins.staticmethod\ndef f(self): ...", "method", None),
        ("@classmethod\ndef f(cls): ...", "method", "cls"),
        ("class C: ...", "class", None),
        ("class C: ...", "method", None),
    ],
)
def test_receiver(source: str, kind: str, receiver: str | None) -> None:
    node = ast.parse(source).body[0]
    assert isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    found = Declaration(_module(source), node, "f", kind).receiver
    assert (found.arg if found else None) == receiver


@pytest.mark.parametrize(
    ("annotation", "is_path"),
    [
        ("Path", True),
        ("P", True),
        ("pathlib.Path", True),
        ("pl.Path", True),
        ("os.Path", False),
        ("pathlib.PurePath", False),
        ("Path | None", True),
        ("None | Path", True),
        ("int | str", False),
        ("Path & int", False),
        ("Optional[Path]", True),
        ("typing.Union[int, Path]", True),
        ("Union[int, str]", False),
        ("list[Path]", False),
        ("(int, Path)", True),
        ("'Path | None'", True),
        ("Optional['Path']", True),
        ("'not a type'", False),
        ("1", False),
        ("None", False),
    ],
)
def test_path_annotations(annotation: str, *, is_path: bool) -> None:
    source = (
        "import pathlib\nimport pathlib as pl\nfrom pathlib import Path\n"
        f"from pathlib import Path as P\ndef f(p: {annotation}, q):\n"
        "    q.exists()\n    p.exists()\n"
    )
    assert len(path_calls(ast.parse(source))) == int(is_path)


@pytest.mark.parametrize(
    ("source", "names"),
    [
        ("from typing import Protocol", {"Protocol"}),
        ("from typing import Protocol as P", {"P"}),
        ("import typing", {"typing.Protocol"}),
        ("import typing as t", {"t.Protocol"}),
        ("from .typing import Protocol", set[str]()),
        ("from asyncio import Protocol", set[str]()),
        ("from . import Protocol", set[str]()),
        ("from typing import Protocol\nProtocol = 1", set[str]()),
        (
            (
                "try:\n    from typing import Protocol\n"
                "except ImportError:\n    from typing_extensions import Protocol"
            ),
            {"Protocol"},
        ),
        ("from typing import Protocol\nfrom typing import Protocol", set[str]()),
        ("def f():\n    from typing import Protocol", set[str]()),
    ],
)
def test_protocol_imports(source: str, names: set[str]) -> None:
    assert ProtocolImports(_module(source)).names() == names


@pytest.mark.parametrize(
    ("source", "name", "resolves"),
    [
        ("from app.a import A", "A", True),
        ("from .a import A as B", "B", True),
        ("from .a import A as B", "'B'", True),
        ("import app.a", "app.a.A", True),
        ("import app.a as m", "m.A", True),
        ("import app.a as m", "app.a.A", True),
        ("from . import a", "a.A", True),
        ("from .again import A", "A", True),
        ("from .loop import A", "A", False),
        ("from .a import A\nA = 1", "A", False),
        ("from .a import Missing", "Missing", False),
        ("x = 1", "x", False),
    ],
)
def test_project_types(
    tmp_path: Path, source: str, name: str, *, resolves: bool
) -> None:
    root = tmp_path / "app"
    root.mkdir()
    files = {
        "__init__.py": "",
        "a.py": "class A: ...\n",
        "again.py": "from .a import A\n",
        "loop.py": "from .pool import A\n",
        "pool.py": "from .loop import A\n",
        "user.py": source,
    }
    for file, text in files.items():
        (root / file).write_text(text)
    index = ModuleIndex(SourceSelection(root))
    owner, user = index.get("a"), index.get("user")
    assert owner is not None
    assert user is not None
    node = owner.tree.body[0]
    assert isinstance(node, ast.ClassDef)
    declared = Declaration(owner, node, "A", "class")
    asked = ast.parse(name, mode="eval").body
    found = ProjectTypes(index, [declared]).resolve(user, asked)
    assert found == (declared if resolves else None)


@pytest.mark.parametrize(
    ("nested", "writes"),
    [
        ("def f(self): self.a = 1", False),
        ("def f():\n   self = O()\n   self.a = 1", False),
        ("def f(): self.a = 1", True),
        ("class B:\n   self.a = 1", True),
        ("def f(self=self): self.a = 1", True),
    ],
)
def test_nested_writes_and_value_wrappers(nested: str, *, writes: bool) -> None:
    node = _class(
        "__slots__ = ('a',)\n    a: int\n    def m(self):\n        if self.a:\n"
        + textwrap.indent(nested, " " * 12)
    )
    method = node.body[-1]
    assert isinstance(method, ast.FunctionDef)
    assert StateProbe.writes_any((method,), "A") is writes
    assert ClassShape(node).is_value_wrapper is not writes
