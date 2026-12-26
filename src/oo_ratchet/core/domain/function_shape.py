"""Function signatures and direct attribute loads, without flow inference."""

from __future__ import annotations

import ast
from typing import Self, cast

from .astnames import name_of
from .declaration import Declaration
from .parsed import is_list


class FunctionShape:
    """Read only a function's body, not the bodies of nested declarations."""

    _node: ast.FunctionDef | ast.AsyncFunctionDef

    def __new__(cls, owner: Declaration) -> Self:
        """Wrap the function or async function that ``owner`` declares."""
        self = super().__new__(cls)
        self._node = cast("ast.FunctionDef | ast.AsyncFunctionDef", owner.node)
        return self

    def parameters(self) -> list[ast.arg]:
        """Return every explicit parameter in signature order."""
        args = self._node.args
        return (
            args.posonlyargs
            + args.args
            + args.kwonlyargs
            + [a for a in (args.vararg, args.kwarg) if a]
        )

    def required(self) -> list[ast.arg]:
        """Return the parameters that have no default, in signature order."""
        args = self._node.args
        positional = args.posonlyargs + args.args
        named = zip(args.kwonlyargs, args.kw_defaults, strict=True)
        return positional[: len(positional) - len(args.defaults)] + [
            parameter for parameter, default in named if default is None
        ]

    def flags(self) -> list[ast.arg]:
        """Return the keyword-only parameters annotated ``bool``."""
        named = self._node.args.kwonlyargs
        typed = [(a, a.annotation) for a in named if a.annotation is not None]
        return [a for a, annotation in typed if name_of(annotation) == "bool"]

    def nodes(self) -> list[ast.AST]:
        """Return structural body nodes, excluding nested defs and lambdas."""
        pending: list[ast.AST] = list(reversed(self._node.body))
        out: list[ast.AST] = []
        while pending:
            node = pending.pop()
            if isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
            ):
                continue
            out.append(node)
            pending.extend(reversed(list(ast.iter_child_nodes(node))))
        return out

    def blocks(self) -> list[list[ast.stmt]]:
        """Return statement blocks without entering nested declaration bodies."""
        blocks = [self._node.body]
        for node in self.nodes():
            found = (self._statements(value) for _, value in ast.iter_fields(node))
            blocks.extend(block for block in found if block)
        return blocks

    @staticmethod
    def _statements(value: object) -> list[ast.stmt]:
        """Return ``value`` when it is a non-empty list of only statements."""
        if not is_list(value):
            return []
        stmts = [item for item in value if isinstance(item, ast.stmt)]
        return stmts if len(stmts) == len(value) else []

    def reads(self) -> dict[str, set[str]]:
        """Group direct attribute reads, including augmented assignment targets."""
        reads: dict[str, set[str]] = {}
        for item in self.nodes():
            node = item.target if isinstance(item, ast.AugAssign) else item
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and (isinstance(node.ctx, ast.Load) or isinstance(item, ast.AugAssign))
            ):
                reads.setdefault(node.value.id, set()).add(node.attr)
        return reads

    def decoder(self) -> bool:
        """Return whether this is an explicitly exempt from_* classmethod."""
        return self._node.name.startswith("from_") and any(
            name_of(d) == "classmethod" for d in self._node.decorator_list
        )
