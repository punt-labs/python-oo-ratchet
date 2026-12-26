"""Which class a value or an annotation of one module says an object is."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Self

from oo_ratchet.core.domain.astnames import Method

from .statements import sole_definitions


class ValueClasses:
    """Tell, from syntax alone, which of the module's ``classes`` a value is of.

    What cannot be told with certainty is of none of them.
    """

    _classes: frozenset[str]
    _factories: dict[str, str]

    def __new__(cls, tree: ast.Module, classes: frozenset[str]) -> Self:
        """Read the factories of ``tree`` that return one of ``classes``."""
        self = super().__new__(cls)
        self._classes = classes
        self._factories = self._returning(tree)
        return self

    def parameters(self, method: Method, bound: Counter[str]) -> dict[str, str]:
        """Return the class of each parameter annotated with one, never rebound."""
        args = method.args
        every = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        found = {a.arg: self._annotated(a.annotation) for a in every}
        return {n: c for n, c in found.items() if c and bound[n] == 1}

    def of(
        self, value: ast.expr | None, local: dict[str, str], bound: Counter[str]
    ) -> list[str]:
        """Return the names of the classes ``value`` is an instance of.

        ``local`` gives the class of a local name; a name in ``bound`` hides the
        module's factory of that name. A call of any other name gives that
        name, so a call of a class gives the class.
        """
        match value:
            case ast.Call(func=ast.Name(id=name)):
                made = self._factories.get(name, name)
                return [name if bound[name] else made]
            case ast.Name(id=name) if name in local:
                return [local[name]]
            case ast.IfExp():
                return self._both(value, local, bound)
            case _:
                pass
        return []

    def _both(
        self, value: ast.IfExp, local: dict[str, str], bound: Counter[str]
    ) -> list[str]:
        """Return the classes of both branches, or none when one is of no class."""
        either = [
            self.of(branch, local, bound) for branch in (value.body, value.orelse)
        ]
        made = [name for names in either for name in names]
        return made if all(either) and self._classes.issuperset(made) else []

    def _returning(self, tree: ast.Module) -> dict[str, str]:
        """Return the class each factory of ``tree`` is annotated to return.

        A factory is a plain ``def``: a decorator may change what it returns,
        and an ``async def`` returns a coroutine. A name bound more than once
        is no factory.
        """
        found = {
            node.name: self._annotated(node.returns)
            for node in sole_definitions(tree)
            if isinstance(node, ast.FunctionDef) and not node.decorator_list
        }
        return {name: made for name, made in found.items() if made}

    def _annotated(self, annotation: ast.expr | None) -> str:
        """Return the class ``annotation`` says a value is, else "".

        That is ``B``, ``"B"``, ``B | None`` or ``Optional[B]``.
        """
        match _unquoted(annotation):
            case (
                ast.Name(id=name)
                | ast.BinOp(
                    left=ast.Name(id=name),
                    op=ast.BitOr(),
                    right=ast.Constant(value=None),
                )
                | ast.Subscript(value=ast.Name(id="Optional"), slice=ast.Name(id=name))
            ) if name in self._classes:
                return name
            case _:
                pass
        return ""


def _unquoted(annotation: ast.expr | None) -> ast.expr | None:
    """Return the expression a quoted annotation spells; else ``annotation``."""
    match annotation:
        case ast.Constant(value=str(text)):
            try:
                return ast.parse(text, mode="eval").body
            except (SyntaxError, ValueError):
                return None
        case _:
            pass
    return annotation
