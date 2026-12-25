"""A subclass that adds nothing to its base, and the ones that are left alone."""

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


def empty(rows: list[dict[str, object]]) -> dict[str, str]:
    """Return the detail of each empty-subclass finding, by symbol."""
    found = [row for row in rows if row["rule"] == "empty-subclass"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


READER = (
    "class Reader:\n"
    "    def __init__(self, text): self._text = text\n"
    "    def lines(self): return self._text.splitlines()\n"
    "    def words(self): return self._text.split()\n\n"
)
FAST = 'class FastReader(Reader):\n    """A reader meant to be faster one day."""\n\n'
READ = (
    "def read(text):\n"
    "    reader = FastReader(text)\n"
    "    return reader.lines() + reader.words()\n"
)
FOUND = {"FastReader": "adds nothing to Reader"}


def test_a_subclass_that_adds_nothing_is_reported(tmp_path: Path) -> None:
    assert empty(scan(tmp_path, READER + FAST + READ)) == FOUND


@pytest.mark.parametrize("body", ["pass", "...", '"""Doc."""\n    pass'])
def test_a_body_of_only_a_docstring_pass_or_ellipsis_is_empty(
    tmp_path: Path, body: str
) -> None:
    source = READER + f"class FastReader(Reader):\n    {body}\n\n" + READ
    assert empty(scan(tmp_path, source)) == FOUND


def test_an_empty_subclass_is_reported_by_no_other_rule(tmp_path: Path) -> None:
    rows = scan(tmp_path, READER + FAST + READ)
    rules = [row["rule"] for row in rows if row["symbol"] == "FastReader"]
    assert rules == ["empty-subclass"]


@pytest.mark.parametrize(
    "base",
    [
        "class Reader(Exception):\n    pass\n\n",
        "class Fault(ValueError):\n    pass\n\nclass Reader(Fault):\n    pass\n\n",
        "from enum import Enum\n\nclass Reader(Enum):\n    pass\n\n",
        (
            "from typing import Protocol\n\n"
            "class Reader(Protocol):\n    def lines(self): ...\n\n"
        ),
        "from typing import TypedDict\n\nclass Reader(TypedDict):\n    text: str\n\n",
        "from typing import NamedTuple\n\nclass Reader(NamedTuple):\n    text: str\n\n",
        (
            "from abc import ABC, abstractmethod\n\n"
            "class Reader(ABC):\n"
            "    @abstractmethod\n    def lines(self): ...\n\n"
        ),
        (
            "from abc import ABC, abstractmethod\n\n"
            "class Source(ABC):\n"
            "    @abstractmethod\n    def lines(self): ...\n\n"
            "class Reader(Source):\n    def words(self): return []\n\n"
        ),
    ],
    ids=[
        "exception",
        "exception-above",
        "enum",
        "protocol",
        "typed-dict",
        "named-tuple",
        "abstract",
        "abstract-above",
    ],
)
def test_a_subclass_of_a_type_declaration_is_left_alone(
    tmp_path: Path, base: str
) -> None:
    assert empty(scan(tmp_path, base + FAST)) == {}


@pytest.mark.parametrize(
    "source",
    [
        "from io import StringIO as Reader\n\n" + FAST + READ,
        READER + FAST + READ + "class Outer:\n    class Reader:\n        pass\n",
        READER + FAST + READ + "class Outer:\n    class FastReader:\n        pass\n",
    ],
    ids=["outside-the-tree", "two-bases-of-the-name", "two-subclasses-of-the-name"],
)
def test_a_base_that_is_not_one_class_of_the_tree_is_left_alone(
    tmp_path: Path, source: str
) -> None:
    assert empty(scan(tmp_path, source)) == {}


@pytest.mark.parametrize(
    "subclass",
    [
        "class Mixin:\n    pass\n\nclass FastReader(Reader, Mixin):\n    pass\n\n",
        "class FastReader(Reader, metaclass=type):\n    pass\n\n",
        "class FastReader(Reader, kind='fast'):\n    pass\n\n",
        "def mark(cls): return cls\n\n@mark\nclass FastReader(Reader):\n    pass\n\n",
        "class FastReader(Reader):\n    limit: int\n\n",
        "class FastReader(Reader):\n    LIMIT = 3\n\n",
        "class FastReader(Reader):\n    def chars(self): return list(self._text)\n\n",
    ],
    ids=[
        "two-bases",
        "metaclass",
        "keyword",
        "decorator",
        "annotation",
        "constant",
        "method",
    ],
)
def test_a_subclass_that_adds_something_is_left_alone(
    tmp_path: Path, subclass: str
) -> None:
    assert empty(scan(tmp_path, READER + subclass + READ)) == {}


@pytest.mark.parametrize(
    "use",
    [
        "def fast(r): return isinstance(r, FastReader)\n",
        "def fast(r): return isinstance(r, (int, FastReader))\n",
        "def fast(c): return issubclass(c, FastReader)\n",
        "def run(f):\n    try:\n        f()\n    except FastReader:\n        pass\n",
        (
            "def fast(r):\n"
            "    match r:\n"
            "        case FastReader():\n            return True\n"
            "    return False\n"
        ),
        "def fast(r): return type(r) is FastReader\n",
        "def fast(r): return type(r) == FastReader\n",
        "SPEEDS = {FastReader: 2}\n",
        "KINDS = {FastReader, Reader}\n",
        "KINDS = (FastReader, Reader)\n",
        "class FasterReader(FastReader):\n    def chars(self): return []\n",
    ],
    ids=[
        "isinstance",
        "isinstance-tuple",
        "issubclass",
        "except",
        "match",
        "is",
        "equals",
        "dict-key",
        "set",
        "tuple",
        "base",
    ],
)
def test_a_subclass_told_apart_at_run_time_is_left_alone(
    tmp_path: Path, use: str
) -> None:
    assert empty(scan(tmp_path, READER + FAST + READ + use)) == {}


def test_a_use_in_another_module_tells_it_apart(tmp_path: Path) -> None:
    check = "def fast(r): return isinstance(r, model.FastReader)\n"
    other = "from pkg import model\n\n" + check
    assert empty(scan(tmp_path, READER + FAST + READ, other=other)) == {}


@pytest.mark.parametrize(
    "others",
    [
        {"__init__": "from .model import FastReader\n"},
        {"__init__": "from .model import *\n"},
        {"other": '__all__ = ["FastReader"]\nfrom .model import FastReader\n'},
    ],
    ids=["init-imports", "init-star-imports", "all-lists"],
)
def test_a_subclass_the_package_offers_is_left_alone(
    tmp_path: Path, others: dict[str, str]
) -> None:
    assert empty(scan(tmp_path, READER + FAST + READ, **others)) == {}


def test_all_in_its_own_module_keeps_it(tmp_path: Path) -> None:
    source = '__all__ = ["FastReader", "read"]\n\n' + READER + FAST + READ
    assert empty(scan(tmp_path, source)) == {}


def test_a_package_that_offers_only_the_base_still_reports_it(tmp_path: Path) -> None:
    init = "from .model import Reader\n"
    assert empty(scan(tmp_path, READER + FAST + READ, __init__=init)) == FOUND


QUIT = "class Quit({base}):\n    pass\n\nclass HardQuit(Quit):\n    pass\n\n"
RAISED = "def stop():\n    raise HardQuit(2)\n"
BARE = "def stop():\n    raise HardQuit\n"
ABOVE = "def stop():\n    raise Quit(2)\n"
CAUGHT = "def stop(work):\n    try:\n        work()\n    except Quit:\n        pass\n"
TYPER = "import typer\n\n" + QUIT.format(base="typer.Exit")


@pytest.mark.parametrize(
    "base",
    [
        "SystemExit",
        "KeyboardInterrupt",
        "GeneratorExit",
        "StopIteration",
        "StopAsyncIteration",
        "BaseExceptionGroup",
        "ExceptionGroup",
    ],
)
def test_a_builtin_exception_without_the_suffix_is_an_exception(
    tmp_path: Path, base: str
) -> None:
    assert empty(scan(tmp_path, QUIT.format(base=base))) == {}


@pytest.mark.parametrize("use", [RAISED, BARE, ABOVE, CAUGHT])
def test_a_class_the_tree_raises_or_catches_is_an_exception(
    tmp_path: Path, use: str
) -> None:
    assert empty(scan(tmp_path, TYPER + use)) == {}


def test_a_raise_in_another_module_counts(tmp_path: Path) -> None:
    other = "from .model import Quit\n\n" + ABOVE
    assert empty(scan(tmp_path, TYPER, other=other)) == {}


def test_a_subclass_of_an_outside_class_nothing_raises_is_reported(
    tmp_path: Path,
) -> None:
    assert empty(scan(tmp_path, TYPER)) == {"HardQuit": "adds nothing to Quit"}


HOOK = (
    "class Plugin:\n"
    "    names = []\n\n"
    "    def __init_subclass__(cls):\n"
    "        Plugin.names.append(cls.__name__)\n\n"
)
META = (
    "class Meta(type):\n"
    "    pass\n\n"
    "class Plugin(metaclass=Meta):\n"
    "    def run(self): return 1\n\n"
)
MIDDLE = "class Step(Plugin):\n    def run(self): return 2\n\n"
ALPHA = 'class Alpha({base}):\n    """The first plugin."""\n'


@pytest.mark.parametrize(
    "source",
    [
        HOOK + ALPHA.format(base="Plugin"),
        META + ALPHA.format(base="Plugin"),
        HOOK + MIDDLE + ALPHA.format(base="Step"),
        META + MIDDLE + ALPHA.format(base="Step"),
    ],
)
def test_a_base_that_acts_on_subclassing_is_left_alone(
    tmp_path: Path, source: str
) -> None:
    assert empty(scan(tmp_path, source)) == {}


OUTSIDE = [
    "import thirdparty\n\n" + FAST.replace("(Reader)", "(thirdparty.Reader)"),
    "from thirdparty import Reader\n\n" + FAST,
]
INSIDE = [
    "from .model import Reader\n\n" + FAST,
    "from . import model\n\n" + FAST.replace("(Reader)", "(model.Reader)"),
]


@pytest.mark.parametrize("other", OUTSIDE)
def test_a_base_of_the_same_name_from_outside_the_tree_is_no_base(
    tmp_path: Path, other: str
) -> None:
    assert empty(scan(tmp_path, READER, other=other)) == {}


@pytest.mark.parametrize("other", INSIDE)
def test_a_base_imported_from_the_tree_is_still_the_base(
    tmp_path: Path, other: str
) -> None:
    assert empty(scan(tmp_path, READER, other=other)) == FOUND


@pytest.mark.parametrize("base", ["Reader[int]", "model.Reader[int]"])
def test_a_base_with_a_type_argument_adds_something(tmp_path: Path, base: str) -> None:
    other = "from . import model\nfrom .model import Reader\n\n"
    other += FAST.replace("(Reader)", f"({base})")
    assert empty(scan(tmp_path, READER, other=other)) == {}
