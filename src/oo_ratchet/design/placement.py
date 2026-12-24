"""Whether a module function could move to the module of a project class."""

from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Self

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.modules import Module, ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes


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


class Placement:
    """Decide a move by the imports it would add to the class's module."""

    _types: ProjectTypes
    _imports: LayerImports
    _named: dict[str, Module]
    _layers: LayerConfig | None

    def __new__(
        cls, types: ProjectTypes, index: ModuleIndex, layers: LayerConfig | None
    ) -> Self:
        """Bind the ``types`` that resolve a name to a project class.

        ``index`` holds the modules whose imports decide an import circle;
        ``layers`` is the layer table, None when the project declares none.
        """
        self = super().__new__(cls)
        self._types = types
        self._imports = LayerImports(index)
        self._named = {
            self._imports.canonical_name(module): module for module in index.modules()
        }
        self._layers = layers
        return self

    def allows(self, owner: Declaration, target: Declaration) -> bool:
        """Return whether the function ``owner`` could move to the module of ``target``.

        The move adds, to the module of ``target``, an import of every
        project class of another module that the function uses at run time.
        It is not allowed when the layer of ``target`` may not import one of
        those modules, or when importing one loads the module of ``target``,
        directly or through the modules it imports, which makes an import
        circle. A name used only in an annotation, an import under
        ``if TYPE_CHECKING:`` and an import inside a function make no circle.
        A function already in the module of ``target`` adds no import.
        A class beside the function could move with it, so it is not counted.
        """
        if owner.module.key == target.module.key:
            return True
        names = _run_time_names(owner.node)
        used = (self._types.resolve(owner.module, name) for name in names)
        modules = {d.module.key: d.module for d in used if d is not None}
        modules.pop(target.module.key, None)
        modules.pop(owner.module.key, None)
        needed = list(modules.values())
        home = self._imports.canonical_name(target.module)
        return not (self._forbidden(needed, home) or self._reaches(needed, home))

    def _forbidden(self, needed: list[Module], home: str) -> bool:
        """Return whether the layer of the module ``home`` may not import ``needed``.

        A module in no layer forbids nothing and is forbidden to no layer.
        """
        layer = self._layers.layer(home) if self._layers is not None else None
        if self._layers is None or layer is None:
            return False
        names = (self._imports.canonical_name(module) for module in needed)
        layers = {self._layers.layer(name) for name in names} - {None}
        return not layers <= self._layers.allowed(layer)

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
