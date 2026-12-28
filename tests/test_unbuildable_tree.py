"""A module whose syntax tree Python cannot build, or only just can, at each gate.

How deep a tree Python builds differs between builds and with the stack size, so
every size here is measured on the running interpreter.
"""

from __future__ import annotations

import ast
import warnings
from collections.abc import Callable
from functools import cache

import pytest

from oo_ratchet.__main__ import main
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


WALKED = [
    ("oo check pkg --base-ref HEAD", "oo_ratchet.oo.tree.module_metrics"),
    (
        "coupling check pkg --base-ref HEAD",
        "oo_ratchet.coupling.trees.module_coupling_metrics",
    ),
]


def _too_deep_to_walk(*_: object) -> None:
    raise RecursionError("maximum recursion depth exceeded")


@pytest.mark.parametrize(("command", "walker"), WALKED)
def test_a_module_too_deep_to_walk_is_one_that_could_not_be_parsed(
    box: GitSandbox,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    walker: str,
) -> None:
    _package(box, f"{FUTURE}X = 1\n")
    monkeypatch.setattr(walker, _too_deep_to_walk)
    code, out = _run(capsys, command)
    assert (code, "could not be parsed" in out) == (2, True), out


def test_a_call_chain_deeper_than_calls_nest_is_not_parsed_by_coupling(
    box: GitSandbox, capsys: pytest.CaptureFixture[str]
) -> None:
    # The class body walker nests one call for each call of the chain, and the
    # CLI allows 20,000. Only an interpreter that builds a deeper tree gets here.
    source = f"{FUTURE}class C:\n    x = f{'()' * 40_000}\n"
    if not _builds(source):
        pytest.skip("this interpreter builds no tree as deep as calls can nest")
    _package(box, source)
    code, out = _run(capsys, "coupling check pkg --base-ref HEAD")
    assert (code, INCOMPLETE in out) == (2, True), out
