"""Which classes each field of a class is declared or built to hold."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_static_or_class

from .class_body import bare_names
from .local_names import bindings
from .receivers import own_nodes, self_field
from .scopes import class_binds, sole_definitions
from .statements import annotation_names, assignments, class_assignments, declared
from .value_classes import ValueClasses


class FieldHoldings:
    """Read, from the syntax of one module, what the fields of its classes hold.

    ``classes`` names the classes the caller asks about. A value whose class
    cannot be told from the syntax with certainty holds none of them.
    """

    _values: ValueClasses
    _local: dict[str, ast.ClassDef]

    def __new__(cls, tree: ast.Module, classes: frozenset[str]) -> Self:
        """Look for ``classes`` in the fields of the classes of ``tree``."""
        self = super().__new__(cls)
        self._values = ValueClasses(tree, classes)
        self._local = {
            n.name: n for n in sole_definitions(tree) if isinstance(n, ast.ClassDef)
        }
        return self

    def of(self, holder: ast.ClassDef, methods: list[Method]) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``holder``.

        A field holds a class when the class body annotates it with the name,
        alone or inside a type such as ``_B | None``, or binds it to a value of
        that class without an annotation, or an instance method among
        ``methods`` assigns a value of that class to it on its own ``self``. A
        field may also be declared by a base class, see ``_declared``.
        """
        found = self._declared(holder).items()
        declared_pairs = [(field, name) for field, names in found for name in names]
        instance = (method for method in methods if not is_static_or_class(method))
        stored = [pair for method in instance for pair in self._stored(method)]
        return [*declared_pairs, *stored]

    def _declared(self, holder: ast.ClassDef) -> dict[str, list[str]]:
        """Return the names held by each field ``holder`` or a base declares.

        A base's declaration is used only along single inheritance in which
        every base is a class of this module: any class of the chain with two
        or more bases, or a base not defined here, takes nothing from any
        base. A name a lower class binds in any way hides the base's.
        """
        found = self._own(holder)
        hidden = class_binds(holder)
        for base in self._line(holder):
            inherited = self._own(base).items()
            found |= {field: names for field, names in inherited if field not in hidden}
            hidden |= class_binds(base)
        return found

    def _own(self, node: ast.ClassDef) -> dict[str, list[str]]:
        """Return the names held by each field the body of ``node`` declares."""
        own = {field: sorted(names) for field, names in declared(node).items()}
        for field, name in self._class_values(node):
            own.setdefault(field, []).append(name)
        return own

    def _line(self, node: ast.ClassDef) -> list[ast.ClassDef]:
        """Return the bases of ``node``, nearest first, of a single local chain."""
        line: list[ast.ClassDef] = []
        seen = {node.name}
        while node.bases:
            base = self._sole_base(node)
            if base is None or base.name in seen:
                return []
            line.append(base)
            seen.add(base.name)
            node = base
        return line

    def _sole_base(self, node: ast.ClassDef) -> ast.ClassDef | None:
        """Return the one base of ``node``, when it is a class of this module."""
        if len(node.bases) != 1:
            return None
        base = node.bases[0]
        plain = base.value if isinstance(base, ast.Subscript) else base
        return next((self._local.get(name) for name in bare_names([plain])), None)

    def _class_values(self, holder: ast.ClassDef) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``F = value`` in the class body.

        A value that calls a name the class body itself binds is not read.
        """
        hidden = class_binds(holder)
        return [
            (field, name)
            for target, value in class_assignments(holder)
            if value is not None and hidden.isdisjoint(_called(value))
            for field in bare_names([target])
            for name in self._values.of(value, {}, Counter())
        ]

    def _stored(self, method: Method) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs ``method`` stores on ``self``.

        An annotated store ``self.F: B = value`` holds ``B`` whatever the value.
        """
        bound = bindings(method)
        local = self._values.parameters(method, bound)
        pairs: list[tuple[str, str]] = []
        for node in own_nodes(method):
            named = annotation_names(node)
            for target, value in assignments(node):
                if field := self_field(target):
                    built = self._values.of(value, local, bound)
                    pairs.extend((field, name) for name in [*built, *named])
        return pairs


def _called(value: ast.expr) -> set[str]:
    """Return the names ``value`` calls, those of each branch of a conditional."""
    match value:
        case ast.Call(func=ast.Name(id=name)):
            return {name}
        case ast.IfExp(body=body, orelse=orelse):
            return _called(body) | _called(orelse)
        case _:
            pass
    return set()
