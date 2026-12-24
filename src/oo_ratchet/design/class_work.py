"""What a class does besides being built: its methods, fields and state."""

from __future__ import annotations

import ast
from typing import ClassVar, Self

from oo_ratchet.core.domain.astnames import (
    Method,
    is_classvar,
    is_property,
    is_static_or_class,
)
from oo_ratchet.oo.thresholds import OO_METRICS

from .field_changes import changes_a_field

__all__ = ["ClassWork"]


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _assigned(builder: Method) -> set[str]:
    """Return the attributes ``builder`` assigns on ``self`` or the new object.

    An attribute set on another parameter of ``builder`` is not one.
    """
    given = {a.arg for a in ast.walk(builder.args) if isinstance(a, ast.arg)}
    stored = [n for n in ast.walk(builder) if isinstance(n, ast.Attribute)]
    named = [n for n in stored if _on_own_object(n.value, given - {"self"})]
    return {n.attr for n in named if isinstance(n.ctx, ast.Store)}


def _on_own_object(owner: ast.expr, given: set[str]) -> bool:
    """Return whether ``owner`` is a name that is not one of the ``given``."""
    return isinstance(owner, ast.Name) and owner.id not in given


def _slots(node: ast.ClassDef) -> set[str]:
    """Return the names a literal ``__slots__`` of ``node`` lists."""
    assigns = [n for n in node.body if isinstance(n, ast.Assign)]
    slots = [n.value for n in assigns if "__slots__" in ast.unparse(n.targets[0])]
    names: set[str] = set()
    return names.union(*map(_strings, slots))


def _strings(value: ast.expr) -> set[str]:
    """Return the string constants in ``value``."""
    constants = [c for c in ast.walk(value) if isinstance(c, ast.Constant)]
    return {c.value for c in constants if isinstance(c.value, str)}


def _declared(node: ast.ClassDef) -> set[str]:
    """Return the fields the body of ``node`` annotates, class variables aside."""
    annotated = [n for n in node.body if isinstance(n, ast.AnnAssign)]
    fields = [n for n in annotated if not is_classvar(n.annotation)]
    names = {n.target.id for n in fields if isinstance(n.target, ast.Name)}
    return {n for n in names if not n.startswith("__")}


def _constants(node: ast.ClassDef) -> set[str]:
    """Return the names the body of ``node`` binds that are not fields.

    Class constants, class variables, nested classes and special names such as
    ``__slots__``. A name bound inside a method is a local of that method, not
    one of these.
    """
    outside = [s for s in node.body if not isinstance(s, _FUNCTIONS)]
    nodes = [n for stmt in outside for n in ast.walk(stmt)]
    return set(map(_bound, nodes)) - _declared(node) - {""}


def _bound(node: ast.AST) -> str:
    """Return the name ``node`` binds, a stored name or a nested class, or ""."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return node.id
    return node.name if isinstance(node, ast.ClassDef) else ""


def _params(function: Method) -> int:
    """Return the parameters of ``function`` as ``avg_params`` counts them."""
    args = function.args
    leading = args.posonlyargs or args.args
    receiver = bool(leading) and leading[0].arg in ("self", "cls")
    return len(args.args) + len(args.posonlyargs) + len(args.kwonlyargs) - receiver


def _on_self(method: Method) -> tuple[set[str], bool]:
    """Return the ``self.<name>`` names in ``method``, and whether it hands on ``self``.

    ``self`` is handed on when it is named other than as ``self.<name>``.
    """
    nodes = list(ast.walk(method))
    named = [n for n in nodes if isinstance(n, ast.Name) and n.id == "self"]
    owned = [n for n in nodes if isinstance(n, ast.Attribute) and n.value in named]
    return {n.attr for n in owned}, len(named) > len(owned)


def _reached(
    needs: dict[str, set[str]], uses: dict[str, set[str]]
) -> dict[str, set[str]]:
    """Return ``needs`` with each method given the fields of the methods it uses.

    ``uses`` maps each method to the ``self.<name>`` names in it. The fields
    pass along every chain of calls.
    """
    for _ in needs:
        for method, names in uses.items():
            called = [needs[n] for n in names if n in needs]
            needs[method] = needs[method].union(*called)
    return needs


class ClassWork:
    """The methods of one class, split into its constructors and the rest."""

    BUILDERS: ClassVar[frozenset[str]] = frozenset(
        {"__init__", "__new__", "__post_init__"}
    )

    _builders: list[Method]
    _methods: list[Method]
    _declared: set[str]
    _constants: set[str]

    def __new__(cls, node: ast.ClassDef) -> Self:
        """Read the methods and declared fields of the class ``node``."""
        self = super().__new__(cls)
        defs = [n for n in node.body if isinstance(n, _FUNCTIONS)]
        self._builders = [n for n in defs if n.name in cls.BUILDERS]
        self._methods = [n for n in defs if n.name not in cls.BUILDERS]
        self._declared = _declared(node) | _slots(node)
        self._constants = _constants(node).difference(
            *map(_assigned, self._builders)
        )
        return self

    def entry(self) -> Method | None:
        """Return the one public instance method, when every other is private.

        None when the class has a special method, no public method or several,
        or when the public one is a property, a static or a class method.
        """
        public = [m for m in self._methods if not m.name.startswith("_")]
        if len(public) != 1 or self._has_special():
            return None
        only = public[0]
        return None if is_property(only) or is_static_or_class(only) else only

    def _has_special(self) -> bool:
        """Return whether a method besides the constructors is a special one."""
        return any(m.name.startswith("__") for m in self._methods)

    def is_one_method(self) -> bool:
        """Return whether the class has one method besides its constructors."""
        return len(self._methods) == 1

    def as_function(self) -> str:
        """Return what the class is when every use builds it for one call.

        The class is rewritten on paper as functions (``_rewritten``). ": a
        function" for a constructor and one method; for one public method with
        private helpers, a clause that says so, when no method changes a field.
        "" otherwise, and when a function of the rewrite would take more
        parameters than the ``avg_params`` target allows: the class saves its
        callers and helpers those arguments.
        """
        if not self.fits_functions():
            return ""
        if len(self._methods) == 1:
            return ": a function" if self._builders else ""
        if self._keeps_state():
            return ""
        return " and no method changes a field: a function and its helpers"

    def fits_functions(self) -> bool:
        """Return whether the class rewritten as functions meets ``avg_params``.

        False when a function of the rewrite (``_rewritten``) would take more
        parameters than the target allows.
        """
        return all(map(OO_METRICS.metric("avg_params").meets, self._rewritten()))

    def _rewritten(self) -> list[int]:
        """Return the parameter count of each function the class would become.

        The public method takes its own parameters and the constructor's: with
        no ``__init__`` or ``__new__`` in the class body, one for each declared
        field. ``__post_init__`` is called by the constructor, not by the
        class's users, so its parameters are not counted. Each private method
        takes its own and one for each field it needs.
        """
        called = [b for b in self._builders if b.name != "__post_init__"]
        built = max(map(_params, called), default=len(self._declared))
        needs = self._needs()
        return [
            _params(m) + (len(needs[m.name]) if m.name.startswith("_") else built)
            for m in self._methods
        ]

    def _needs(self) -> dict[str, set[str]]:
        """Return the fields each method reads, itself or through a method it calls.

        A method that hands ``self`` on needs every field.
        """
        named = {m.name: _on_self(m) for m in self._methods}
        read = {k: self._read(names - set(named)) for k, (names, _) in named.items()}
        every = self._fields().union(*read.values())
        needs = {k: every if whole else read[k] for k, (_, whole) in named.items()}
        return _reached(needs, {k: names for k, (names, _) in named.items()})

    def _read(self, names: set[str]) -> set[str]:
        """Return the fields among ``names``, the ``self.<name>`` a method uses.

        A field is any that is not a class constant or a special name, however
        it was set. A name a constructor assigns is a field even when the class
        body also binds it.
        """
        return {n for n in names - self._constants if not n.startswith("__")}

    def _fields(self) -> set[str]:
        """Return the fields the class declares or its constructors assign."""
        return self._declared.union(*map(_assigned, self._builders))

    def _keeps_state(self) -> bool:
        """Return whether a method other than a constructor changes a field."""
        return any(map(changes_a_field, self._methods))
