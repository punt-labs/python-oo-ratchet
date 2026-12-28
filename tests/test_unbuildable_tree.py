"""A module whose syntax tree Python cannot build, or only just can, at each gate.

How deep a tree Python builds differs between builds and with the stack size, so
every size here is measured on the running interpreter.
"""

from __future__ import annotations

import ast
import sys
import warnings
from collections.abc import Callable
from functools import cache

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.domain.parsing import parse_module
from tests.conftest import GitSandbox

FUTURE = "from __future__ import annotations\n"
LARGEST = 1_000_000
LAYERS = """[tool.oo-ratchet.layers]
entry = ["__main__"]
adapters = ["a"]
application = ["b"]
domain = ["m"]

[tool.oo-ratchet.goal.oo]
allow = 100
mode = "advise"
"""

type Shape = Callable[[int], str]


def _method(body: str) -> str:
    return f"{FUTURE}class C:\n    def f(self, a):\n        {body}\n"


SHAPES: dict[str, Shape] = {
    "sum": lambda n: f"{FUTURE}X = {'1+' * n}1\n",
    "dashes": lambda n: f"{FUTURE}X = {'-' * n}1\n",
    "unary": lambda n: _method(f"return {'-' * n}a"),
    "attribute": lambda n: _method(f"return self{'.a' * n}"),
    "condition": lambda n: _method(f"if {'a+' * n}a:\n            pass"),
    "addition": lambda n: _method(f"return {'self.a+' * n}1"),
    "annotation": lambda n: _method(f"x: {'a|' * n}a = a"),
    "ternary": lambda n: _method(f"return {'1 if a else ' * n}1"),
}


def _builds(source: str) -> bool:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            ast.parse(source)
        except (RecursionError, MemoryError, SyntaxError):
            return False
    return True


@cache
def _unbuildable(shape: str) -> str | None:
    """Return a module of ``shape`` this interpreter cannot build, if any."""
    size = 1_000
    while size <= LARGEST:
        source = SHAPES[shape](size)
        if not _builds(source):
            return source
        size *= 10
    largest = SHAPES[shape](LARGEST)
    return None if _builds(largest) else largest


@cache
def _deep(shape: str) -> str:
    """Return a module of ``shape`` close under what this interpreter builds.

    Past 9,000 levels a scan is slow and tests nothing further.
    """
    low, high = 1, 10_000
    while high - low > 1:
        middle = (low + high) // 2
        fits = _builds(SHAPES[shape](middle))
        low, high = (middle, high) if fits else (low, middle)
    return SHAPES[shape](low * 9 // 10)


@pytest.fixture(autouse=True)
def _writes_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let ``update`` write its baseline when the suite runs in CI."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


def _package(box: GitSandbox, source: str) -> None:
    """Commit an empty package on main, then add ``pkg/m.py`` to the index."""
    box.write("pyproject.toml", LAYERS)
    box.write("pkg/__init__.py", FUTURE)
    box.commit("main")
    box.write("pkg/m.py", source)
    box.run_git("add", "-A")


def _run(capsys: pytest.CaptureFixture[str], command: str) -> tuple[int, str]:
    code = main(command.split())
    captured = capsys.readouterr()
    return code, captured.out + captured.err


@pytest.fixture
def box(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> GitSandbox:
    """Return the sandbox repository as the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox


INCOMPLETE = "incomplete scan: pkg/m.py could not be parsed"
VIEW = "ERROR: pkg/m.py could not be parsed: too deeply nested"
DESIGN = "unreadable or unparseable Python: pkg/m.py"

# Each row is what the command does with a module that has a syntax error.
AS_A_SYNTAX_ERROR = [
    ("design list pkg", 0, "skipped (unparseable): pkg/m.py"),
    ("design diff pkg --base-ref HEAD", 2, DESIGN),
    ("design check pkg --base-ref HEAD", 2, DESIGN),
    ("oo show pkg", 2, VIEW),
    ("oo update pkg", 2, INCOMPLETE),
    ("oo check pkg --base-ref HEAD", 2, INCOMPLETE),
    ("coupling show pkg", 2, VIEW),
    ("coupling update pkg", 2, INCOMPLETE),
    ("coupling check pkg --base-ref HEAD", 2, INCOMPLETE),
    ("layers show pkg", 2, INCOMPLETE),
    ("layers check pkg --base-ref HEAD", 2, INCOMPLETE),
    ("layers update pkg", 2, INCOMPLETE),
    ("layers suggest pkg", 1, "cannot parse: pkg/m.py"),
    ("goal show pkg", 2, "cannot parse pkg/m.py"),
    ("status pkg", 2, "cannot parse pkg/m.py"),
]


@pytest.mark.parametrize("shape", ["sum", "dashes"])
@pytest.mark.parametrize(("command", "expected", "message"), AS_A_SYNTAX_ERROR)
def test_an_unbuildable_module_is_treated_as_a_syntax_error(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    shape: str,
    command: str,
    expected: int,
    message: str,
) -> None:
    source = _unbuildable(shape)
    if source is None:
        pytest.skip(f"this interpreter builds {LARGEST} levels of {shape}")
    _package(box, source)
    code, out = _run(capsys, command)
    assert (code, message in out) == (expected, True), out


SCANNED = [
    (command, shape)
    for command in ("oo update pkg", "coupling update pkg")
    for shape in ("unary", "attribute", "condition", "addition", "annotation")
] + [
    # ``design`` and ``layers suggest`` walk these with a stack; ``ast.unparse``
    # of the other shapes still nests deeper than the CLI allows.
    ("design list pkg", "unary"),
    ("design list pkg", "ternary"),
    ("design check pkg --base-ref HEAD", "unary"),
    ("design check pkg --base-ref HEAD", "ternary"),
    ("layers suggest pkg", "annotation"),
]


@pytest.mark.parametrize(("command", "shape"), SCANNED)
def test_a_deep_module_that_parses_is_scanned(
    box: GitSandbox, capsys: pytest.CaptureFixture[str], shape: str, command: str
) -> None:
    _package(box, _deep(shape))
    code, out = _run(capsys, command)
    assert "failed unexpectedly" not in out
    assert "parsed" not in out
    assert code in {0, 1}, out


def _nested_fee(repeats: int) -> str:
    """Return a module whose function belongs on the class of another module.

    Its expression parses, and written out from the tree it gains a pair of
    parentheses for every repeat.
    """
    return (
        f"{FUTURE}from .model import Loan\n\n\n"
        "def fee(loan: Loan) -> int:\n"
        f"    return loan.days * loan.rate * ({'1**-' * repeats}1)\n"
    )


def _overflows_when_written_out() -> str | None:
    """Return a module that parses, though its tree written out does not."""
    for repeats in range(50, 3_000, 50):
        source = _nested_fee(repeats)
        if not _builds(source):
            return None
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(20_000)  # writing a tree out nests calls
        written = ast.unparse(ast.parse(source))
        sys.setrecursionlimit(limit)
        if not _builds(written):
            return source
    return None


def _loans(box: GitSandbox, fee: str) -> None:
    box.write("pkg/__init__.py", FUTURE)
    box.write(
        "pkg/model.py",
        f"{FUTURE}from dataclasses import dataclass\n\n\n"
        "@dataclass(frozen=True)\nclass Loan:\n    days: int\n    rate: int\n",
    )
    box.write("pkg/calc.py", fee)


def test_a_function_without_a_symbol_table_is_not_said_to_be_misplaced(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    _loans(box, _nested_fee(5))
    assert "misplaced-function (1)" in _run(capsys, "design list pkg")[1]
    source = _overflows_when_written_out()
    if source is None:
        pytest.skip("this interpreter reads back every tree it builds")
    _loans(box, source)
    code, out = _run(capsys, "design list pkg")
    assert (code, "failed unexpectedly" in out) == (0, False), out
    assert "misplaced-function (0)" in out
    warned = [line for line in out.splitlines() if "symbol table" in line]
    assert len(warned) == 1, out
    assert "fee" in warned[0] and "calc" in warned[0]


@pytest.mark.parametrize(
    ("raised", "propagated"),
    [
        (MemoryError(), MemoryError),
        (MemoryError("Parser stack overflowed"), SyntaxError),
        (RecursionError("maximum recursion depth exceeded"), SyntaxError),
    ],
    ids=["out-of-memory", "parser-stack", "recursion"],
)
def test_only_a_depth_error_of_the_parser_is_a_syntax_error(
    monkeypatch: pytest.MonkeyPatch,
    raised: BaseException,
    propagated: type[BaseException],
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise raised

    monkeypatch.setattr(ast, "parse", fail)
    with pytest.raises(propagated):
        parse_module("X = 1\n")
