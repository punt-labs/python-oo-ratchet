"""Which modules and packages use each class of a tree."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.smallclasses import package_of

if TYPE_CHECKING:
    from collections.abc import Iterator

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["ClassUsers", "Users"]


@dataclass(frozen=True, slots=True)
class Users:
    """Who uses one class, besides the class itself."""

    modules: frozenset[str]
    """The keys of the other modules that name it."""
    within: bool
    """Whether its own module names it outside its body."""
    offered: bool
    """Whether the ``__init__`` of a package imports it, for others to use."""

    @property
    def packages(self) -> frozenset[str]:
        """Return the packages of the modules that use it."""
        return frozenset(map(package_of, self.modules))

    @property
    def are_within(self) -> bool:
        """Return whether its own module uses it, and nothing else does."""
        return self.within and not (self.modules or self.offered)

    def only(self) -> str:
        """Return the one other module that uses it, or "" when there is not one.

        A class a package offers can have users outside the tree.
        """
        return "" if self.offered or len(self.modules) != 1 else min(self.modules)


class ClassUsers:
    """Record, for every top-level class of a tree, who uses it.

    Another module uses a class when it imports it, under any name and in any
    scope, or when it writes the class's name as an attribute (``shapes.Port``)
    or as a string. The last two are matched by name alone, so a class can be
    given a user it does not have and never loses one. An import in a
    package's ``__init__`` offers the class instead: code outside the tree may
    use it from there.
    """

    _types: ProjectTypes
    _names: LayerImports
    _index: ModuleIndex
    _named: dict[str, list[Declaration]]
    _modules: dict[tuple[str, str], set[str]]
    _within: set[tuple[str, str]]
    _offered: set[tuple[str, str]]

    def __new__(
        cls, index: ModuleIndex, declarations: list[Declaration], types: ProjectTypes
    ) -> Self:
        """Read the uses of the classes among ``declarations`` in ``index``.

        ``types`` finds the class an import names, through re-exports.
        """
        self = super().__new__(cls)
        self._types = types
        self._names = LayerImports(index)
        self._index = index
        self._named = {}
        self._modules = {}
        self._within = set()
        self._offered = set()
        for owner in declarations:
            if owner.kind == "class" and "." not in owner.symbol:
                self._named.setdefault(owner.symbol, []).append(owner)
        for module in index.modules():
            self._read(module)
        return self

    def of(self, owner: Declaration) -> Users:
        """Return who uses the top-level class ``owner``."""
        return Users(
            frozenset(self._modules.get(owner.key, ())),
            owner.key in self._within,
            owner.key in self._offered,
        )

    def _read(self, module: Module) -> None:
        """Record every use the statements of ``module`` make."""
        for node in ast.walk(module.tree):
            if isinstance(node, ast.ImportFrom):
                for owner in self._imported(module, node):
                    self._import(module, owner)
            elif isinstance(node, (ast.Attribute, ast.Constant)):
                for owner in self._matching(node):
                    if owner.module.key != module.key:
                        self._modules.setdefault(owner.key, set()).add(module.key)
        self._within.update(self._inside(module))

    def _import(self, module: Module, owner: Declaration) -> None:
        """Record that ``module`` imports the class ``owner``."""
        if module.is_package:
            self._offered.add(owner.key)
        elif owner.module.key != module.key:
            self._modules.setdefault(owner.key, set()).add(module.key)

    def _imported(self, module: Module, node: ast.ImportFrom) -> Iterator[Declaration]:
        """Yield the classes the import ``node`` of ``module`` names.

        A star import names every class of the module it reads.
        """
        base = self._names.base(module, node)
        for alias in node.names:
            if alias.name == "*":
                yield from self._classes_of(base)
                continue
            owner = self._types.resolve(module, ast.Constant(f"{base}.{alias.name}"))
            if owner is not None:
                yield owner

    def _classes_of(self, name: str) -> list[Declaration]:
        """Return the top-level classes of the module imported as ``name``."""
        every = (owner for owners in self._named.values() for owner in owners)
        return [o for o in every if self._names.canonical_name(o.module) == name]

    def _matching(self, node: ast.Attribute | ast.Constant) -> list[Declaration]:
        """Return the classes named like the attribute or string ``node``."""
        name = node.attr if isinstance(node, ast.Attribute) else node.value
        return self._named.get(name, []) if isinstance(name, str) else []

    def _inside(self, module: Module) -> Iterator[tuple[str, str]]:
        """Yield the key of each class ``module`` holds and names outside its body."""
        for stmt in module.tree.body:
            own = stmt.name if isinstance(stmt, ast.ClassDef) else ""
            for node in ast.walk(stmt):
                name = node.id if isinstance(node, ast.Name) else ""
                if name != own and name in module.classes:
                    yield module.key, name
