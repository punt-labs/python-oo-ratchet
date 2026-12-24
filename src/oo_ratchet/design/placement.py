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

from .move_imports import MoveImports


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


def _names(node: ast.AST) -> list[ast.expr]:
    """Return every name under ``node``, annotations included."""
    return [n for n in ast.walk(node) if isinstance(n, (ast.Name, ast.Attribute))]


def _loaded(imports: LayerImports, module: Module, root: ast.AST) -> set[str]:
    """Return the dotted names the imports under ``root``, a part of ``module``, load.

    With the module's tree as ``root``, these are the imports that run when
    the module is imported; with a function, the imports written inside it.
    ``from a import b`` gives both ``a`` and ``a.b``: ``b`` may be a module.
    """
    whole = root is module.tree
    nodes = _walk([root], _not_at_import) if whole else list(ast.walk(root))
    names: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = imports.base(module, node)
            names.add(base)
            names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


def _leaves(modules: dict[str, Module]) -> dict[str, Module]:
    """Return ``modules`` without a package one of the others sits in.

    ``from a import b`` loads the package ``a`` and the module ``a.b``; the
    layer table reads that import as one of ``a.b`` alone.
    """
    inner = {key for key in modules if any(k.startswith(f"{key}.") for k in modules)}
    return {key: module for key, module in modules.items() if key not in inner}


class Placement:
    """Decide a move by the imports it would add to the class's module."""

    _types: ProjectTypes
    _imports: LayerImports
    _named: dict[str, Module]
    _layers: LayerConfig | None
    _moves: MoveImports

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
        self._moves = MoveImports(index)
        return self

    def allows(self, owner: Declaration, target: Declaration) -> bool:
        """Return whether the function ``owner`` could move to the module of ``target``.

        The move adds, to the module of ``target``, an import of every
        project class of another module that the function names, and every
        import of the function's module that binds a name it uses. It is not
        allowed when the layer of ``target`` may not import one of those
        modules, or a module the function imports in its own body: the
        layer table counts annotations and imports inside functions. It is
        not allowed either when importing a module the function needs at
        run time loads the module of ``target``, directly or through the
        modules it imports, which makes an import circle, or takes the
        module of ``target`` over the coupling gate's limit on imports. A
        name used only in an annotation, an import under
        ``if TYPE_CHECKING:`` and an import inside a function make no circle
        and are not counted.
        A function already in the module of ``target`` adds no import.
        A class beside the function could move with it, so it is not counted.
        """
        if owner.module.key == target.module.key:
            return True
        home = self._imports.canonical_name(target.module)
        skipped = {owner.module.key, target.module.key}
        local = self._imported(owner)
        named = self._classes(owner, _names(owner.node))
        named.update({self._named[name].key: self._named[name] for name in local})
        named.update(_leaves(self._moves.needed(owner, _names(owner.node))))
        at_run_time = self._classes(owner, _run_time_names(owner.node))
        at_run_time.update(self._moves.needed(owner, _run_time_names(owner.node)))
        added = self._others(at_run_time, skipped)
        return not (
            self._forbidden(self._others(named, skipped), home)
            or self._moves.exceeds(target.module, added)
            or self._reaches(added, home)
        )

    def _imported(self, owner: Declaration) -> set[str]:
        """Return the scanned modules the imports inside the function ``owner`` name.

        ``from a import b`` names the module ``a.b`` when it is one, not also
        its package ``a``: the layer table reads that import the same way.
        """
        found = _loaded(self._imports, owner.module, owner.node) & self._named.keys()
        return {
            name
            for name in found
            if not any(other.startswith(f"{name}.") for other in found)
        }

    def _classes(self, owner: Declaration, names: list[ast.expr]) -> dict[str, Module]:
        """Return, by key, the modules of the project classes ``names`` resolve to."""
        used = (self._types.resolve(owner.module, name) for name in names)
        return {d.module.key: d.module for d in used if d is not None}

    @staticmethod
    def _others(modules: dict[str, Module], skipped: set[str]) -> list[Module]:
        """Return ``modules`` without those whose key is in ``skipped``."""
        return [module for key, module in modules.items() if key not in skipped]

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
            loaded = _loaded(self._imports, module, module.tree)
            if any(name == home or name.startswith(f"{home}.") for name in loaded):
                return True
            pending.extend(self._named[name] for name in loaded & self._named.keys())
        return False
