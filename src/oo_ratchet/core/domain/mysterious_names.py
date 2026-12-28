"""Shortlist the names a reader may not understand (Mysterious Name)."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass

from .astnames import Method, is_property, is_setter, name_of
from .modules import Module, ModuleIndex
from .name_verbs import has_verb
from .smell_candidate import Candidate, Smell, excerpt_of, interleaved

MOST_NAMES = 15
"""The most names one request asks about: about 20 KB of excerpts at most."""
_VAGUE_WORDS = "data do_it info mgr obj stuff temp thing tmp"
_VAGUE = frozenset(_VAGUE_WORDS.split())
_SHORT = 2
_LOOPS = (
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)
# A base class or a typing overload dictates these names.
_DICTATED = frozenset({"overload", "override"})


@dataclass(frozen=True, slots=True)
class _Found:
    """A name in its scope: ``size`` is how many lines the scope spans."""

    candidate: Candidate
    size: int


@dataclass(frozen=True, slots=True)
class _Scope:
    """The function, class or module that binds a name."""

    module: Module
    lines: tuple[str, ...]
    dotted: str
    first: int
    last: int

    def inner(self, node: Method | ast.ClassDef) -> _Scope:
        """Return the scope of a definition nested in this one."""
        dotted = f"{self.dotted}.{node.name}" if self.dotted else node.name
        first, last = node.lineno, node.end_lineno or node.lineno
        return _Scope(self.module, self.lines, dotted, first, last)

    def found(self, name: str, line: int, hint: str) -> _Found:
        """Return the shortlist entry for ``name`` bound at ``line``."""
        symbol = f"{self.dotted}.{name}" if self.dotted else name
        return self.entry(symbol, line, hint)

    def entry(self, symbol: str, line: int, hint: str) -> _Found:
        """Return the shortlist entry for ``symbol`` at ``line``."""
        first = self.first if self.dotted else line
        last = self.last if self.dotted else line
        text = excerpt_of(self.lines, first, last, line)
        candidate = Candidate(
            Smell.MYSTERIOUS_NAME, self.module.path, line, symbol, hint, text
        )
        return _Found(candidate, self.last - self.first + 1)


def mysterious_names(index: ModuleIndex) -> tuple[Candidate, ...]:
    """Return at most ``MOST_NAMES`` names to judge, clearest first.

    Three kinds take turns: a vague name, a name of one or two letters bound
    outside a loop or comprehension, and a function whose name has no verb.
    Within a kind the name with the widest scope comes first.
    """
    vague: dict[tuple[str, str], _Found] = {}
    short: dict[tuple[str, str], _Found] = {}
    verbless: dict[tuple[str, str], _Found] = {}
    for module in index.modules():
        lines = tuple(module.text.splitlines())
        top = _Scope(module, lines, "", 1, len(lines))
        for scope, name, line, looped in _bindings(module.tree, top, looped=False):
            letters = len(name.lstrip("_"))
            if name in _VAGUE:
                found = scope.found(name, line, "a vague name")
                vague.setdefault((module.key, found.candidate.symbol), found)
            elif not looped and 0 < letters <= _SHORT:
                found = scope.found(name, line, "a name of one or two letters")
                short.setdefault((module.key, found.candidate.symbol), found)
        for scope, node in _functions(module.tree, top):
            if _says_nothing(node):
                found = scope.entry(scope.dotted, node.lineno, "no verb in the name")
                verbless.setdefault((module.key, scope.dotted), found)
    ranked = (_ranked(g) for g in (vague, short, verbless))
    return interleaved(*ranked)[:MOST_NAMES]


def _ranked(group: dict[tuple[str, str], _Found]) -> list[Candidate]:
    best = sorted(group.values(), key=lambda f: -f.size)
    return [f.candidate for f in best]


def _says_nothing(node: Method) -> bool:
    name = node.name
    if name.startswith("__") and name.endswith("__"):
        return False
    if is_property(node) or is_setter(node) or name in _VAGUE:
        return False
    if _DICTATED & {name_of(d) for d in node.decorator_list}:
        return False
    return not has_verb(name)


def _functions(node: ast.AST, scope: _Scope) -> Iterator[tuple[_Scope, Method]]:
    """Yield every function under ``node`` with the scope it opens."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inner = scope.inner(child)
            yield inner, child
            yield from _functions(child, inner)
        elif isinstance(child, ast.ClassDef):
            yield from _functions(child, scope.inner(child))
        else:
            yield from _functions(child, scope)


def _bindings(
    node: ast.AST, scope: _Scope, *, looped: bool
) -> Iterator[tuple[_Scope, str, int, bool]]:
    """Yield each bound name under ``node``: scope, name, line, in a loop or not."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield from _bindings(child, scope.inner(child), looped=False)
            continue
        inside = looped or isinstance(child, _LOOPS)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            yield scope, child.id, child.lineno, inside
        elif isinstance(child, ast.arg):
            yield scope, child.arg, child.lineno, inside
        elif isinstance(child, ast.ExceptHandler) and child.name:
            yield scope, child.name, child.lineno, inside
        yield from _bindings(child, scope, looped=inside)
