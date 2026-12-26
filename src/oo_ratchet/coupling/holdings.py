"""Which classes each field of a class is declared or built to hold."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_static_or_class

from .class_body import bare_names
from .local_names import bindings
from .receivers import own_nodes, self_field
from .statements import (
    annotation_names,
    assignments,
    bound_once,
    class_assignments,
    declared,
)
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
            n.name: n for n in bound_once(tree) if isinstance(n, ast.ClassDef)
        }
        return self

    def of(self, holder: ast.ClassDef, methods: list[Method]) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``holder``.

        A field holds a class when the class body annotates it with the name,
        alone or inside a type such as ``_B | None``, or binds it to a value of
        that class without an annotation, or an instance method among
        ``methods`` assigns a value of that class to it on its own ``self``. A
        field the class body does not name is declared by a base class of the
        module, if one names it.
        """
        found = self._declared(holder, frozenset()).items()
        declared_pairs = [(field, name) for field, names in found for name in names]
        instance = (method for method in methods if not is_static_or_class(method))
        stored = [pair for method in instance for pair in self._stored(method)]
        return [*declared_pairs, *stored]

    def _declared(
        self, node: ast.ClassDef, below: frozenset[str]
    ) -> dict[str, list[str]]:
        """Return the names held by each field ``node`` or a base of it declares.

        The nearest class that names a field decides it, bases left to right.
        """
        own = {field: sorted(names) for field, names in declared(node).items()}
        for field, name in self._class_values(node):
            own.setdefault(field, []).append(name)
        seen = below | {node.name}
        inherited: dict[str, list[str]] = {}
        for base in self._bases(node, seen):
            inherited |= self._declared(base, seen)
        return inherited | own

    def _bases(self, node: ast.ClassDef, seen: frozenset[str]) -> list[ast.ClassDef]:
        """Return the module's own bases of ``node`` not ``seen``, last first."""
        plain = (b.value if isinstance(b, ast.Subscript) else b for b in node.bases)
        names = [name for name in bare_names(list(plain)) if name not in seen]
        return [self._local[n] for n in reversed(names) if n in self._local]

    def _class_values(self, holder: ast.ClassDef) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``F = value`` in the class body."""
        return [
            (field, name)
            for target, value in class_assignments(holder)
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
