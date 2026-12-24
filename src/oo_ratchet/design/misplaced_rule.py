"""Public module functions whose explicit types place them on a project class."""

from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Self

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.modules import Module, ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes
from oo_ratchet.core.domain.shape import ClassShape

from .data_fields import DataFields
from .data_inventory import DataInventory
from .receiver_types import ReceiverTypes


def _uses(function: ast.AST, name: str) -> bool:
    """Return whether ``function`` reads or writes a member of the name ``name``.

    Nested functions and lambdas count: they use the same parameter.
    """
    members = (n.value for n in ast.walk(function) if isinstance(n, ast.Attribute))
    return any(isinstance(v, ast.Name) and v.id == name for v in members)


def _walk(
    roots: list[ast.AST], skipped: Callable[[ast.AST], list[ast.AST]]
) -> list[ast.AST]:
    """Return the nodes under ``roots``, leaving out what ``skipped`` names per node."""
    found: list[ast.AST] = []
    stack = list(roots)
    while stack:
        node = stack.pop()
        found.append(node)
        left_out = {id(child) for child in skipped(node)}
        stack.extend(c for c in ast.iter_child_nodes(node) if id(c) not in left_out)
    return found


def _annotations(node: ast.AST) -> list[ast.AST]:
    """Return the annotation expressions ``node`` holds directly."""
    held = (getattr(node, name, None) for name in ("annotation", "returns"))
    return [expr for expr in held if isinstance(expr, ast.AST)]


def _typing_only(node: ast.AST) -> bool:
    """Return whether ``node`` is an ``if TYPE_CHECKING:`` block."""
    test = node.test if isinstance(node, ast.If) else None
    name = test.attr if isinstance(test, ast.Attribute) else getattr(test, "id", "")
    return name == "TYPE_CHECKING"


def _not_at_import(node: ast.AST) -> list[ast.AST]:
    """Return the parts of ``node`` that do not run when its module is imported.

    These are the body of an ``if TYPE_CHECKING:`` block and everything
    inside a function or lambda.
    """
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        return list(ast.iter_child_nodes(node))
    return list(node.body) if isinstance(node, ast.If) and _typing_only(node) else []


def _run_time_names(function: ast.AST) -> list[ast.expr]:
    """Return the names ``function`` needs when it runs, annotations left out."""
    nodes = _walk([function], _annotations)
    return [n for n in nodes if isinstance(n, (ast.Name, ast.Attribute))]


def _loaded(imports: LayerImports, module: Module) -> set[str]:
    """Return the dotted names the imports of ``module`` load when it is imported.

    ``from a import b`` gives both ``a`` and ``a.b``: ``b`` may be a module.
    """
    names: set[str] = set()
    for node in _walk([module.tree], _not_at_import):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = imports.base(module, node)
            names.add(base)
            names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


class MisplacedRule:
    """Recognize class-centric signatures, excluding explicitly named factories.

    A first parameter places a function on its class only when the function
    uses a member of it and the class is not an interface.
    """

    _inventory: DataInventory
    _types: ProjectTypes
    _imports: LayerImports
    _named: dict[str, Module]

    def __new__(
        cls, inventory: DataInventory, types: ProjectTypes, index: ModuleIndex
    ) -> Self:
        """Bind the ``inventory`` whose functions ``findings`` checks.

        ``types`` resolves a function's annotations and receivers to classes;
        ``index`` holds the modules whose imports decide an import circle.
        """
        self = super().__new__(cls)
        self._inventory = inventory
        self._types = types
        self._imports = LayerImports(index)
        self._named = {
            self._imports.canonical_name(module): module for module in index.modules()
        }
        return self

    def findings(self) -> list[Finding]:
        """Return findings only for public, non-factory module functions."""
        return [
            owner.finding(
                Rules.MISPLACED_FUNCTION,
                "signature and field reads belong on a project class",
            )
            for owner in self._inventory.declarations()
            if owner.kind == "function"
            and owner.eligible
            and not owner.node.name.startswith(("_", "create_"))
            and self._placed(owner)
        ]

    def _placed(self, owner: Declaration) -> bool:
        if not isinstance(owner.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return False
        positional = owner.node.args.posonlyargs + owner.node.args.args
        if positional and self._owns(owner, positional[0]):
            return True
        result = self._types.resolve(owner.module, owner.node.returns)
        if result is None:
            return False
        reads = FunctionShape(owner).reads()
        placed = any(
            target == result and DataFields(result).names() & reads.get(name, set())
            for name, target in ReceiverTypes(owner, self._types).known().items()
        )
        return placed and not self._circular(owner, result)

    def _owns(self, owner: Declaration, first: ast.arg) -> bool:
        """Return whether the class of the parameter ``first`` could hold ``owner``.

        It could when it is a project class that is not an interface, the
        function uses a field or method of the parameter, and the move makes
        no import circle. A function that only passes the parameter on has
        nothing the class would own.
        """
        target = self._types.resolve(owner.module, first.annotation)
        if target is None or not isinstance(target.node, ast.ClassDef):
            return False
        if not _uses(owner.node, first.arg) or ClassShape(target.node).is_abstract:
            return False
        return not self._circular(owner, target)

    def _circular(self, owner: Declaration, target: Declaration) -> bool:
        """Return whether moving ``owner`` onto ``target`` makes an import circle.

        It does when the function uses, at run time, a project class of
        another module, and importing that module loads the module of
        ``target``, directly or through the modules it imports: the module
        of ``target`` would have to import a module
        that imports it. A name used only in an annotation, an import under
        ``if TYPE_CHECKING:`` and an import inside a function make no circle.
        A function already in the module of ``target`` adds no import.
        A class beside the function could move with it, so it makes no circle.
        """
        if owner.module.key == target.module.key:
            return False
        names = _run_time_names(owner.node)
        used = (self._types.resolve(owner.module, name) for name in names)
        modules = {d.module.key: d.module for d in used if d is not None}
        modules.pop(target.module.key, None)
        modules.pop(owner.module.key, None)
        home = self._imports.canonical_name(target.module)
        return self._reaches(list(modules.values()), home)

    def _reaches(self, pending: list[Module], home: str) -> bool:
        """Return whether importing any ``pending`` module loads the module ``home``.

        Imports are followed through the scanned modules they load.
        """
        seen: set[str] = set()
        while pending:
            module = pending.pop()
            if module.key in seen:
                continue
            seen.add(module.key)
            loaded = _loaded(self._imports, module)
            if any(name == home or name.startswith(f"{home}.") for name in loaded):
                return True
            pending.extend(self._named[name] for name in loaded & self._named.keys())
        return False
