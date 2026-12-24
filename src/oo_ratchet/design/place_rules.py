"""Judge where code is and who can see it by who uses it."""

from __future__ import annotations

import ast
import warnings
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape

from .class_users import ClassUsers
from .class_weight import ClassWeight
from .misplaced_rule import misplaced_findings

if TYPE_CHECKING:
    from collections.abc import Iterator

    from oo_ratchet.core.domain.astnames import Method
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

    from .placement import Placement

__all__ = ["place_findings"]

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_BUILDERS = ("__new__", "__init__")
_BINDINGS = (ast.TypeAlias, ast.Assign, ast.AnnAssign, ast.AugAssign)
_LONGEST = 500
_DEFINITIONS = (ast.ClassDef, *_FUNCTIONS)


def place_findings(
    index: ModuleIndex,
    declarations: list[Declaration],
    types: ProjectTypes,
    places: Placement,
) -> list[Finding]:
    """Return the functions and classes of ``declarations`` that belong elsewhere.

    With them come the classes more public than their users need. ``places``
    says whether a module could take in another.
    """
    classes = _ClassPlaces(index, declarations, types, places)
    return misplaced_findings(declarations, types, places) + classes.findings()


class _ClassPlaces:
    """Find the classes that are far from their user or public without need."""

    _declarations: list[Declaration]
    _index: ModuleIndex
    _users: ClassUsers
    _places: Placement
    _exposed: frozenset[tuple[str, str]]
    _interfaces: tuple[frozenset[str], ...]

    def __new__(
        cls,
        index: ModuleIndex,
        declarations: list[Declaration],
        types: ProjectTypes,
        places: Placement,
    ) -> Self:
        """Read who uses the classes among ``declarations`` of ``index``."""
        self = super().__new__(cls)
        self._declarations = declarations
        self._index = index
        self._users = ClassUsers(index, declarations, types)
        self._places = places
        self._exposed = _exposed(index, types)
        self._interfaces = tuple(filter(None, index.interface_methods()))
        return self

    def findings(self) -> list[Finding]:
        """Return the misplaced and the too visible classes."""
        top = [o for o in self._declarations if "." not in o.symbol]
        judged = (
            self._judge(o, o.node) for o in top if isinstance(o.node, ast.ClassDef)
        )
        return list(filter(None, judged))

    def _judge(self, owner: Declaration, node: ast.ClassDef) -> Finding | None:
        """Return what is wrong with the place of the class ``owner``, if anything."""
        user = self._misplaced(owner, ClassShape(node))
        if user:
            why = f"alone in its module, and only {user} uses it"
            found = owner.finding(Rules.MISPLACED_CLASS, why)
        elif self._is_too_visible(owner, ClassShape(node)):
            found = owner.finding(Rules.TOO_VISIBLE, "only its own module uses it")
        else:
            return None
        return found.sized(ClassWeight.of(node).wrapper_share)

    def _misplaced(self, owner: Declaration, shape: ClassShape) -> str:
        """Return the module ``owner`` belongs in, or "" when it is in its place.

        The class is the only public definition of its module, and one other
        module, of the same layer, is all that uses the module. An interface,
        a class that implements one, an exception and a subclass stay: others
        can hold them by another type.
        """
        user = self._index.get(self._users.of(owner).only())
        if user is None or shape.is_one_of_several(self._interfaces):
            return ""
        movable = _is_alone(owner) and user.is_only_imported
        return user.key if movable and self._places.takes_in(owner.module, user) else ""

    def _is_too_visible(self, owner: Declaration, shape: ClassShape) -> bool:
        """Return whether ``owner`` is public and only its own module needs it.

        A class a package offers, one a public name shows, a class that stands
        for or behind an interface and an exception can have users the scan
        cannot see.
        """
        if owner.symbol.startswith("_") or owner.key in self._exposed:
            return False
        if shape.is_error or shape.is_one_of_several(self._interfaces):
            return False
        return self._users.of(owner).are_within


def _is_alone(owner: Declaration) -> bool:
    """Return whether ``owner`` is the one public definition of its module."""
    body = owner.module.tree.body
    names = {n.name for n in body if isinstance(n, _DEFINITIONS)}
    public = {name for name in names if not name.startswith("_")}
    return owner.module.is_only_imported and public <= {owner.symbol}


def _exposed(index: ModuleIndex, types: ProjectTypes) -> frozenset[tuple[str, str]]:
    """Return the key of each class a public name of the tree is written with.

    The public names are functions, methods, fields and constants. A class in
    the signature or the value of one, or a base of a public class, reaches a
    caller who never imports it, and ``__all__`` names what a module offers.
    ``types`` finds the class a name stands for.
    """
    found = (
        types.resolve(module, name)
        for module in index.modules()
        for stmt in module.tree.body
        for part in _public_parts(stmt)
        for name in _names(part)
    )
    return frozenset(owner.key for owner in found if owner is not None)


def _public_parts(stmt: ast.stmt) -> Iterator[ast.expr]:
    """Yield the expressions of ``stmt`` a caller of its module can see."""
    if isinstance(stmt, _FUNCTIONS):
        yield from _signature(stmt)
    elif isinstance(stmt, ast.ClassDef):
        if _is_public(stmt.name):
            yield from stmt.bases
            yield from _bounds(stmt.type_params)
            for member in stmt.body:
                yield from _member(member)
    else:
        yield from _value(stmt)


def _member(stmt: ast.stmt) -> Iterator[ast.expr]:
    """Yield what the member ``stmt`` of a public class shows."""
    if isinstance(stmt, _FUNCTIONS):
        yield from _signature(stmt)
    elif isinstance(stmt, ast.AnnAssign) and _is_public(ast.unparse(stmt.target)):
        yield stmt.annotation


def _signature(function: Method) -> Iterator[ast.expr]:
    """Yield the annotations of ``function`` when it is public or a constructor."""
    if not _is_public(function.name) and function.name not in _BUILDERS:
        return
    yield from _bounds(function.type_params)
    given = [a.annotation for a in ast.walk(function.args) if isinstance(a, ast.arg)]
    yield from filter(None, [*given, function.returns])


def _value(stmt: ast.stmt) -> Iterator[ast.expr]:
    """Yield what a public constant, type alias or ``__all__`` is written with."""
    if not isinstance(stmt, _BINDINGS):
        return
    if not any(_is_public(ast.unparse(t)) for t in _targets(stmt)):
        return
    if isinstance(stmt, ast.AnnAssign):
        yield stmt.annotation
    yield from _bounds(getattr(stmt, "type_params", []))
    if stmt.value is not None:
        yield from _written(stmt.value)


def _bounds(params: list[ast.type_param]) -> Iterator[ast.expr]:
    """Yield the bounds and defaults of the type parameters ``params``."""
    for param in params:
        shown = (getattr(param, name, None) for name in ("bound", "default_value"))
        yield from (expr for expr in shown if isinstance(expr, ast.expr))


def _targets(
    stmt: ast.TypeAlias | ast.Assign | ast.AnnAssign | ast.AugAssign,
) -> list[ast.expr]:
    """Return what ``stmt`` gives a value to."""
    if isinstance(stmt, ast.Assign):
        return stmt.targets
    return [stmt.name if isinstance(stmt, ast.TypeAlias) else stmt.target]


def _written(value: ast.expr) -> Iterator[ast.expr]:
    """Yield ``value``, or the arguments when it is a call.

    A caller of ``SHARED = Cache()`` needs the object and not the class's name.
    """
    if not isinstance(value, ast.Call):
        yield value
        return
    for given in [*value.args, *(k.value for k in value.keywords)]:
        yield from _written(given)


def _is_public(name: str) -> bool:
    return name == "__all__" or not name.startswith("_")


def _names(part: ast.expr) -> Iterator[ast.expr]:
    """Yield the names in ``part``, those in a quoted annotation included."""
    for node in ast.walk(part):
        if isinstance(node, (ast.Name, ast.Attribute)):
            yield node
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield from _quoted(node.value)


def _quoted(text: str) -> Iterator[ast.expr]:
    """Yield the names in ``text`` when it is an expression.

    Most strings are not. One that only looks like code can make the parser
    warn, and one over ``_LONGEST`` can be nested too deep to read.
    """
    if len(text) > _LONGEST:
        return
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            body = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError):
        return
    yield from (n for n in ast.walk(body) if isinstance(n, (ast.Name, ast.Attribute)))
