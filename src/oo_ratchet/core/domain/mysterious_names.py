"""Shortlist the names a reader may not understand (Mysterious Name)."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import IntEnum
from itertools import islice

from .astnames import Method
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

    def inner(self, node: Method | ast.ClassDef) -> _Scope:
        """Return the scope of a definition nested in this one."""
        dotted = f"{self.dotted}.{node.name}" if self.dotted else node.name
        span = Span(node.lineno, node.end_lineno or node.lineno)
        return _Scope(self.module, self.lines, dotted, span)

    def judge(self, node: ast.AST, *, looped: bool) -> _Found | None:
        """Return the entry for the name ``node`` gives, if it is one to judge.

        ``self`` is the scope ``node`` binds in.
        """
        name = _bound_name(node)
        if name is None or not isinstance(node, (ast.expr, ast.arg, ast.excepthandler)):
            return None
        if name in _VAGUE:
            return self._entry(_Kind.VAGUE, name, node.lineno)
        short = not looped and 0 < len(name.lstrip("_")) <= _SHORT
        return self._entry(_Kind.SHORT, name, node.lineno) if short else None

    def _entry(self, kind: _Kind, name: str, line: int) -> _Found:
        symbol = f"{self.dotted}.{name}" if self.dotted else name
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
    for module in modules:
        lines = tuple(module.text.splitlines())
        top = _Scope(module, lines, "", Span(1, len(lines)))
        for scope, node, looped in _walk(module.tree, top, looped=False):
            found = scope.judge(node, looped=looped)
            if found:
                key = (module.key, found.candidate.symbol)
                picked[found.kind].setdefault(key, found)
    ranked = (
        [f.candidate for f in sorted(group.values(), key=lambda f: -f.size)]
        for group in picked.values()
    )
    wanted = (c for c in interleaved(*ranked) if not skip(c))
    return tuple(islice(wanted, MOST_NAMES))


def _bound_name(node: ast.AST) -> str | None:
    """Return the variable, parameter or caught name ``node`` binds."""
    if isinstance(node, ast.Name):
        return node.id if isinstance(node.ctx, ast.Store) else None
    if isinstance(node, ast.arg):
        return node.arg
    return node.name if isinstance(node, ast.ExceptHandler) else None


def _walk(
    node: ast.AST, scope: _Scope, *, looped: bool
) -> Iterator[tuple[_Scope, ast.AST, bool]]:
    """Yield each node under ``node``: its scope and whether a loop holds it.

    A definition comes with the scope it opens, which starts outside any loop.
    """
    for child in ast.iter_child_nodes(node):
        inner, inside = scope, looped or isinstance(child, _LOOPS)
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            inner, inside = scope.inner(child), False
        yield inner, child, inside
        yield from _walk(child, inner, looped=inside)
