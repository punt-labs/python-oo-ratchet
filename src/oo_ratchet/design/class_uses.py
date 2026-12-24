"""How a tree uses each class name: built and called on the spot, or otherwise."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from oo_ratchet.core.domain.modules import Module

__all__ = ["ClassUses"]


_CONSTRUCTORS = ("__new__", "__init__")
_TYPE_CHECKS = ("isinstance", "issubclass")
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _keeps_nothing(node: ast.ClassDef) -> set[int]:
    """Return the mentions of the name of ``node`` in its body that keep nothing.

    The return annotation of a constructor; the name as the owner of an
    attribute that is not a method decorated with anything but
    ``@staticmethod`` (``Name.LIMIT``, ``Name._static(...)``); and the name
    as an argument of ``isinstance`` or ``issubclass``. Any other mention can
    hand an instance or the class on.
    """
    inside = list(ast.walk(node))
    safe = [*_built_type(node), *_owners(node, inside), *_type_checked(inside)]
    return {id(n) for n in safe if isinstance(n, ast.Name) and n.id == node.name}


def _built_type(node: ast.ClassDef) -> list[ast.expr | None]:
    """Return the return annotations of the constructors of ``node``."""
    defs = [n for n in node.body if isinstance(n, _FUNCTIONS)]
    return [n.returns for n in defs if n.name in _CONSTRUCTORS]


def _owners(node: ast.ClassDef, inside: list[ast.AST]) -> list[ast.expr]:
    """Return the owner of each attribute that is not a builder of ``node``."""
    builders = _builders(node)
    reads = [n for n in inside if isinstance(n, ast.Attribute)]
    return [n.value for n in reads if n.attr not in builders]


def _builders(node: ast.ClassDef) -> set[str]:
    """Return the methods of ``node`` decorated with anything but ``@staticmethod``."""
    defs = [n for n in node.body if isinstance(n, _FUNCTIONS)]
    return {n.name for n in defs if _decorators(n) - {"staticmethod"}}


def _decorators(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return the decorators of ``node`` as written."""
    return set(map(ast.unparse, node.decorator_list))


def _type_checked(inside: list[ast.AST]) -> list[ast.expr]:
    """Return the arguments of each ``isinstance`` and ``issubclass`` call."""
    calls = [n for n in inside if isinstance(n, ast.Call)]
    checks = [n for n in calls if ast.unparse(n.func) in _TYPE_CHECKS]
    return [a for n in checks for a in n.args]


class ClassUses:
    """Record the uses of every name in a tree, by kind.

    A use is on the spot when the name is called and a method of the result is
    called once and nothing else is done with it: ``Name(...).method(...)``, or
    ``x = Name(...)`` where the one later mention of ``x`` in that function is
    ``x.method(...)``, outside any loop, comprehension or nested function. The
    object does not outlive the call. Every other mention of the name (a kept
    instance, an annotation, an argument, a base class) is another use, except
    three mentions of a class's own name inside its own body, which keep no
    instance (``_keeps_nothing``). Names are
    bare, so two classes of one name share their uses: a mention of either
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

    def sole_method(self, name: str) -> str:
        """Return the one method every use of ``name`` builds it to call once.

        Empty when ``name`` has another use, or its uses call different methods.
        """
        methods = self._spot.get(name, set())
        return min(methods) if len(methods) == 1 and not self._other[name] else ""

    def _read(self, tree: ast.Module) -> None:
        nodes = list(ast.walk(tree))
        built = dict(filter(None, map(self._built, nodes)))
        for scope in nodes:
            if isinstance(scope, self._SCOPES):
                built.update(self._bound_once(scope))
        own = self._own(nodes)
        for node in nodes:
            name = self._name(node)
            if id(node) in built:
                self._spot.setdefault(name, set()).add(built[id(node)])
            elif name and id(node) not in own:
                self._other[name] += 1

    @staticmethod
    def _own(nodes: list[ast.AST]) -> set[int]:
        """Return the mentions that keep nothing, for each class of a unique name."""
        classes = [n for n in nodes if isinstance(n, ast.ClassDef)]
        names = Counter(n.name for n in classes)
        own: set[int] = set()
        return own.union(*(_keeps_nothing(c) for c in classes if names[c.name] == 1))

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
        straight = list(cls._straight(scope))
        once = cls._called_once(scope, straight)
        bound = map(cls._binding, straight)
        return {id(callee): once[x] for x, callee in bound if x in once}

    @classmethod
    def _called_once(cls, scope: ast.AST, straight: list[ast.AST]) -> dict[str, str]:
        """Return each name ``scope`` mentions twice and calls once, with the method."""
        names = [n.id for n in ast.walk(scope) if isinstance(n, ast.Name)]
        calls = list(filter(all, map(cls._receiver, straight)))
        called = Counter(x for x, _ in calls)
        mentions = Counter(names)
        return {x: m for x, m in calls if (called[x], mentions[x]) == (1, 2)}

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
