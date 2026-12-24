"""How a tree uses each class name: built and called on the spot, or otherwise."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from oo_ratchet.core.domain.modules import Module

__all__ = ["ClassUses"]


class ClassUses:
    """Record the uses of every name in a tree, by kind.

    A use is on the spot when the name is called and a method of the result is
    called once and nothing else is done with it: ``Name(...).method(...)``, or
    ``x = Name(...)`` where the one later mention of ``x`` in that function is
    ``x.method(...)``, outside any loop, comprehension or nested function. The
    object does not outlive the call. Every other mention of the name (a kept
    instance, an annotation, an argument, a base class) is another use. Names
    are bare, so two classes of one name share their uses: a mention of either
    keeps both from reading as used only on the spot.
    """

    _SCOPES = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)
    _REPEATS = (
        ast.For,
        ast.AsyncFor,
        ast.While,
        ast.Lambda,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
        ast.ListComp,
        ast.SetComp,
        ast.DictComp,
        ast.GeneratorExp,
    )

    _spot: dict[str, set[str]]
    _other: Counter[str]

    def __new__(cls, modules: Iterable[Module]) -> Self:
        """Record the uses in ``modules``, the modules of one scan."""
        self = super().__new__(cls)
        self._spot = {}
        self._other = Counter()
        for module in modules:
            self._read(module.tree)
        return self

    def only_on_the_spot(self, name: str, method: str) -> bool:
        """Return whether every use of ``name`` builds it and calls ``method`` once."""
        return self._spot.get(name) == {method} and not self._other[name]

    def _read(self, tree: ast.Module) -> None:
        nodes = list(ast.walk(tree))
        built = dict(filter(None, map(self._built, nodes)))
        for scope in nodes:
            if isinstance(scope, self._SCOPES):
                built.update(self._bound_once(scope))
        for node in nodes:
            name = self._name(node)
            if id(node) in built:
                self._spot.setdefault(name, set()).add(built[id(node)])
            elif name:
                self._other[name] += 1

    @staticmethod
    def _built(node: ast.AST) -> tuple[int, str] | None:
        """Return the callee and method of ``callee(...).method(...)``."""
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            return None
        inner = node.func.value
        return (id(inner.func), node.func.attr) if isinstance(inner, ast.Call) else None

    @classmethod
    def _bound_once(cls, scope: ast.AST) -> dict[int, str]:
        """Return the callees of ``x = callee(...)`` whose ``x`` is called once.

        ``x`` qualifies when ``scope`` mentions it once more, as the receiver
        of a method call that runs once per run of ``scope``. Each callee maps
        to that method's name.
        """
        mentions = Counter(n.id for n in ast.walk(scope) if isinstance(n, ast.Name))
        straight = list(cls._straight(scope))
        calls = [call for call in map(cls._receiver, straight) if call[0]]
        called = Counter(x for x, _ in calls)
        once = {x: m for x, m in calls if called[x] == 1 and mentions[x] == 2}
        bound = map(cls._binding, straight)
        return {id(callee): once[x] for x, callee in bound if x in once}

    @classmethod
    def _straight(cls, scope: ast.AST) -> Iterator[ast.AST]:
        """Yield the nodes of ``scope`` that run once per run of it.

        Nothing inside a loop, a comprehension or a nested function is yielded.
        """
        stack = list(ast.iter_child_nodes(scope))
        while stack:
            node = stack.pop()
            yield node
            if not isinstance(node, cls._REPEATS):
                stack.extend(ast.iter_child_nodes(node))

    @staticmethod
    def _receiver(node: ast.AST) -> tuple[str, str]:
        """Return ``(x, method)`` when ``node`` is the call ``x.method(...)``."""
        func = node.func if isinstance(node, ast.Call) else None
        if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
            return "", ""
        return func.value.id, func.attr

    @staticmethod
    def _binding(node: ast.AST) -> tuple[str, ast.expr | None]:
        """Return ``(x, callee)`` when ``node`` is ``x = callee(...)``."""
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            return "", None
        target = node.targets[0]
        if len(node.targets) != 1 or not isinstance(target, ast.Name):
            return "", None
        return target.id, node.value.func

    @staticmethod
    def _name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        return node.attr if isinstance(node, ast.Attribute) else ""
