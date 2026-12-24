"""Judge where code is and who can see it by who uses it."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.shape import ClassShape

from .class_users import ClassUsers
from .class_weight import ClassWeight
from .misplaced_rule import misplaced_findings
from .public_types import exposed

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

    from .placement import Placement

__all__ = ["place_findings"]

_DEFINITIONS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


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
        self._exposed = exposed(index, types)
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
        if user is None or self._is_one_of_several(shape):
            return ""
        movable = _is_alone(owner) and _is_plain_module(user)
        return user.key if movable and self._places.takes_in(owner.module, user) else ""

    def _is_too_visible(self, owner: Declaration, shape: ClassShape) -> bool:
        """Return whether ``owner`` is public and only its own module needs it.

        A class a package offers, one a public name shows, a class that stands
        for or behind an interface and an exception can have users the scan
        cannot see.
        """
        if owner.symbol.startswith("_") or owner.key in self._exposed:
            return False
        if shape.is_error or self._is_one_of_several(shape):
            return False
        return self._users.of(owner).are_within

    def _is_one_of_several(self, shape: ClassShape) -> bool:
        """Return whether ``shape`` is an interface or can stand in for one."""
        inherits = shape.is_subclass and not shape.is_plain_value
        methods = set(shape.method_names())
        implements = any(names <= methods for names in self._interfaces)
        return shape.is_abstract or inherits or implements


def _is_alone(owner: Declaration) -> bool:
    """Return whether ``owner`` is the one public definition of its module."""
    body = owner.module.tree.body
    names = {n.name for n in body if isinstance(n, _DEFINITIONS)}
    public = {name for name in names if not name.startswith("_")}
    return _is_plain_module(owner.module) and public <= {owner.symbol}


def _is_plain_module(module: Module) -> bool:
    """Return whether ``module`` is neither an ``__init__`` nor a ``__main__``."""
    return not (module.is_package or module.path.name == "__main__.py")
