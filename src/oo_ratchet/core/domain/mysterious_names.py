"""Shortlist the names a reader may not understand (Mysterious Name)."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import IntEnum
from itertools import islice

from .astnames import Method
from .conventional_names import is_conventional, type_variables
from .modules import Module
from .smell_candidate import Candidate, Skip, Smell, Span, interleaved, skip_none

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


class _Kind(IntEnum):
    """The two reasons a name is picked, clearest first."""

    VAGUE = 0
    SHORT = 1


_HINTS = {
    _Kind.VAGUE: "a vague name",
    _Kind.SHORT: "a name of one or two letters",
}


@dataclass(frozen=True, slots=True)
class _Found:
    """A picked name: ``size`` is how many lines its scope spans."""

    kind: _Kind
    candidate: Candidate
    size: int


@dataclass(frozen=True, slots=True)
class _Scope:
    """The function, class or module that binds a name."""

    module: Module
    lines: tuple[str, ...]
    dotted: str
    span: Span
    local: bool = False
    """Whether a name bound here is a parameter or local of a function."""

    def inner(self, node: Method | ast.ClassDef) -> _Scope:
        """Return the scope of a definition nested in this one."""
        dotted = f"{self.dotted}.{node.name}" if self.dotted else node.name
        span = Span(node.lineno, node.end_lineno or node.lineno)
        function = not isinstance(node, ast.ClassDef)
        return _Scope(self.module, self.lines, dotted, span, function)

    def judge(
        self, node: ast.AST, known: frozenset[str], *, looped: bool
    ) -> _Found | None:
        """Return the entry for the name ``node`` gives, if it is one to judge.

        ``self`` is the scope ``node`` binds in, or the one it opens when it is
        a function or class. ``known`` are the module's type variables.
        """
        name = _bound_name(node)
        if not isinstance(node, (ast.expr, ast.arg, ast.excepthandler, ast.stmt)):
            return None
        defines = isinstance(node, ast.stmt)
        # A definition or a loop's own name is judged only for being vague.
        usual = is_conventional(name, known, local=self.local)
        kind = _kind(name, short_counts=not (defines or looped or usual))
        if kind is None:
            return None
        symbol = self.dotted if defines else f"{self.dotted}.{name}".lstrip(".")
        return self._entry(kind, symbol, node.lineno)

    def _entry(self, kind: _Kind, symbol: str, line: int) -> _Found:
        span = self.span if self.dotted else Span(line, line)
        candidate = Candidate(
            Smell.MYSTERIOUS_NAME,
            self.module.path,
            line,
            symbol,
            _HINTS[kind],
            span.excerpt(self.lines, line),
        )
        return _Found(kind, candidate, self.span.last - self.span.first + 1)


def mysterious_names(
    modules: Iterable[Module], skip: Skip = skip_none
) -> tuple[Candidate, ...]:
    """Return at most ``MOST_NAMES`` names to judge, clearest first.

    A vague name and a name of one or two letters bound outside a loop or
    comprehension take turns. Within a kind the name with the widest scope
    comes first. A name ``skip`` accepts is left out before the cap.
    """
    picked: dict[_Kind, dict[tuple[str, str], _Found]] = {k: {} for k in _Kind}
    for key, found in _every(modules):
        picked[found.kind].setdefault((key, found.candidate.symbol), found)
    ranked = (
        [f.candidate for f in sorted(group.values(), key=lambda f: -f.size)]
        for group in picked.values()
    )
    wanted = (c for c in interleaved(*ranked) if not skip(c))
    return tuple(islice(wanted, MOST_NAMES))


def _every(modules: Iterable[Module]) -> Iterator[tuple[str, _Found]]:
    """Yield each name to judge with the key of its module."""
    for module in modules:
        lines = tuple(module.text.split("\n"))
        top = _Scope(module, lines, "", Span(1, len(lines)))
        known = type_variables(module.tree)
        for scope, node, looped in _walk(module.tree, top, looped=False):
            if found := scope.judge(node, known, looped=looped):
                yield module.key, found


def _kind(name: str, *, short_counts: bool) -> _Kind | None:
    """Return why ``name`` is picked, or None when it is not."""
    if name in _VAGUE:
        return _Kind.VAGUE
    short = 0 < len(name.lstrip("_")) <= _SHORT
    return _Kind.SHORT if short and short_counts else None


def _bound_name(node: ast.AST) -> str:
    """Return the name of a variable, parameter, caught error or function."""
    match node:
        case ast.Name(id=name, ctx=ast.Store()) | ast.arg(arg=name):
            return name
        case ast.ExceptHandler(name=str(name)):
            return name
        case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name):
            return name
        case _:
            return ""


def _children(node: ast.AST) -> Iterable[ast.AST]:
    """Return what to walk under ``node``.

    A lambda gives its body only: its parameters are not judged.
    """
    return [node.body] if isinstance(node, ast.Lambda) else ast.iter_child_nodes(node)


def _walk(
    node: ast.AST, scope: _Scope, *, looped: bool
) -> Iterator[tuple[_Scope, ast.AST, bool]]:
    """Yield each node under ``node``: its scope and whether a loop holds it.

    A definition comes with the scope it opens, which starts outside any loop.
    """
    for child in _children(node):
        inner, inside = scope, looped or isinstance(child, _LOOPS)
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            inner, inside = scope.inner(child), False
        yield inner, child, inside
        yield from _walk(child, inner, looped=inside)
