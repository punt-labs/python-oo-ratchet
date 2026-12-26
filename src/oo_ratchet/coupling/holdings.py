"""Which classes each field of a class is declared or built to hold."""

from __future__ import annotations

import ast
from collections import Counter
from typing import Self

from oo_ratchet.core.domain.astnames import Method, is_static_or_class

from .class_body import bare_names
from .local_names import bindings
from .receivers import own_nodes, self_field

_NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


class FieldHoldings:
    """Read, from the syntax of one module, what the fields of its classes hold.

    ``classes`` names the classes the caller asks about. A value whose class
    cannot be told from the syntax with certainty holds none of them.
    """

    _classes: frozenset[str]
    _factories: dict[str, str]

    def __new__(cls, tree: ast.Module, classes: frozenset[str]) -> Self:
        """Look for ``classes`` in the fields of the classes of ``tree``."""
        self = super().__new__(cls)
        self._classes = classes
        self._factories = self._returning(tree)
        return self

    def of(self, holder: ast.ClassDef, methods: list[Method]) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``holder``.

        A field holds a class when the class body annotates it with the name,
        alone or inside a type such as ``_B | None``, or binds it to a value of
        that class without an annotation, or an instance method
        among ``methods`` assigns a value of that class to it on its own
        ``self``.
        """
        instance = (method for method in methods if not is_static_or_class(method))
        stored = [pair for method in instance for pair in self._stored(method)]
        return [*_annotated(holder), *self._class_values(holder), *stored]

    def _class_values(self, holder: ast.ClassDef) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs of ``F = value`` in the class body."""
        assigned = (item for item in holder.body if isinstance(item, ast.Assign))
        pairs = (p for i in assigned for t in i.targets for p in _paired(t, i.value))
        return [
            (field, name)
            for target, value in pairs
            for field in bare_names([target])
            for name in self._built(value, {}, self._factories)
        ]

    def _stored(self, method: Method) -> list[tuple[str, str]]:
        """Return the (field, class name) pairs ``method`` stores on ``self``.

        An annotated store ``self.F: B = value`` holds ``B`` whatever the value.
        """
        bound = bindings(method)
        known = self._parameters(method, bound)
        # A local of the same name hides the module's function.
        made = {n: c for n, c in self._factories.items() if not bound[n]}
        pairs: list[tuple[str, str]] = []
        for node in own_nodes(method):
            named = annotation_names(node)
            value = getattr(node, "value", None)
            for target, part in (p for t in targets(node) for p in _paired(t, value)):
                field = self_field(target)
                built = self._built(part, known, made)
                pairs.extend((field, name) for name in [*built, *named] if field)
        return pairs

    def _built(
        self, value: ast.expr | None, known: dict[str, str], made: dict[str, str]
    ) -> list[str]:
        """Return the names of the classes ``value`` is an instance of, if known.

        ``known`` gives the class of a local name, ``made`` of a factory's result.
        A conditional holds both classes when both its branches are of one.
        """
        if isinstance(value, ast.IfExp):
            branches = (value.body, value.orelse)
            either = [self._built(branch, known, made) for branch in branches]
            sure = all(names and set(names) <= self._classes for names in either)
            return [name for names in either for name in names] if sure else []
        if isinstance(value, ast.Call):
            return [made.get(name, name) for name in bare_names([value.func])]
        if isinstance(value, ast.Name) and value.id in known:
            return [known[value.id]]
        return []

    def _returning(self, tree: ast.Module) -> dict[str, str]:
        """Return the class each factory of ``tree`` is annotated to return.

        A factory is a plain ``def``: a decorator may change what it returns,
        and an ``async def`` returns a coroutine.
        """
        found = {
            node.name: self._sole_class(node.returns)
            for node in bound_once(tree)
            if isinstance(node, ast.FunctionDef) and not node.decorator_list
        }
        return {name: made for name, made in found.items() if made}

    def _parameters(self, method: Method, bound: Counter[str]) -> dict[str, str]:
        """Return the class of each parameter annotated with one and never rebound."""
        args = method.args
        every = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        found = {a.arg: self._sole_class(a.annotation) for a in every}
        return {n: c for n, c in found.items() if c and bound[n] == 1}

    def _sole_class(self, annotation: ast.expr | None) -> str:
        """Return the class ``annotation`` says a value is, or ``None`` besides.

        That is ``B``, ``"B"``, ``B | None`` or ``Optional[B]``; else "".
        """
        if isinstance(annotation, ast.Constant):
            annotation = _parsed(annotation.value)
        if isinstance(annotation, ast.BinOp) and _is_none(annotation.right):
            return self._sole_class(annotation.left)
        if isinstance(annotation, ast.Subscript):
            optional = bare_names([annotation.value]) == ["Optional"]
            return self._sole_class(annotation.slice) if optional else ""
        if isinstance(annotation, ast.Name) and annotation.id in self._classes:
            return annotation.id
        return ""


def bound_once(tree: ast.Module) -> list[ast.stmt]:
    """Return the top-level definitions whose name the module binds only once."""
    bound = Counter(name for item in tree.body for name in _binds(item))
    nested = (node for node in tree.body if isinstance(node, _NESTED))
    return [node for node in nested if bound[node.name] == 1]


def annotation_names(item: ast.AST) -> set[str]:
    """Return the names the annotation of ``item`` mentions, quoted ones too."""
    annotation = getattr(item, "annotation", None)
    nodes = ast.walk(annotation) if annotation is not None else ()
    return {_name_of(node) for node in nodes} - {""}


def targets(node: ast.AST) -> list[ast.expr]:
    """Return what an assignment, plain or annotated, stores to; else nothing."""
    if isinstance(node, ast.Assign):
        return node.targets
    return [node.target] if isinstance(node, ast.AnnAssign) else []


def declared(node: ast.ClassDef) -> dict[str, set[str]]:
    """Return the names the class body binds: ``x: T`` or ``x = v``.

    Each comes with the names its annotation mentions. A ``ClassVar`` or a
    constant counts: on the class that holds the bundle, ``self.x`` is a use of
    ``x`` whatever binds it.
    """
    bound = ((item, name) for item in node.body for name in bare_names(targets(item)))
    return {
        name: annotation_names(item)
        for item, name in bound
        if not name.startswith("__")
    }


def _paired(
    target: ast.expr, value: ast.expr | None
) -> list[tuple[ast.expr, ast.expr | None]]:
    """Return each target with the value it gets, sequences paired element by element.

    A star, or a value that is no sequence of the same length, pairs nothing:
    the sequence target stays whole.
    """
    if (
        isinstance(target, (ast.Tuple, ast.List))
        and isinstance(value, (ast.Tuple, ast.List))
        and len(target.elts) == len(value.elts)
        and not any(isinstance(e, ast.Starred) for e in [*target.elts, *value.elts])
    ):
        pairs = zip(target.elts, value.elts, strict=True)
        return [found for t, v in pairs for found in _paired(t, v)]
    return [(target, value)]


def _annotated(holder: ast.ClassDef) -> list[tuple[str, str]]:
    """Return a (field, name) pair for each name a field's annotation mentions."""
    found = declared(holder).items()
    return [(field, name) for field, names in found for name in sorted(names)]


def _binds(item: ast.stmt) -> list[str]:
    """Return the names a top-level statement of a module binds."""
    if isinstance(item, _NESTED):
        return [item.name]
    if isinstance(item, (ast.Import, ast.ImportFrom)):
        return [(alias.asname or alias.name).partition(".")[0] for alias in item.names]
    return bare_names(targets(item))


def _name_of(node: ast.AST) -> str:
    """Return the name ``node`` spells, bare or quoted, else ""."""
    if isinstance(node, ast.Name):
        return node.id
    text = getattr(node, "value", "")
    return text if isinstance(node, ast.Constant) and isinstance(text, str) else ""


def _parsed(text: object) -> ast.expr | None:
    """Return the expression a quoted annotation spells, if it is one."""
    if not isinstance(text, str):
        return None
    try:
        return ast.parse(text, mode="eval").body
    except SyntaxError:
        return None


def _is_none(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and node.value is None
