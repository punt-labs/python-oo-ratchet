"""The package modules a function's move would make another module import."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.thresholds import CouplingTargets

if TYPE_CHECKING:
    from pathlib import PurePath

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex

_COUNT = "efferent_coupling"

type _Import = ast.Import | ast.ImportFrom
type _Use = tuple[_Import, ast.alias, Module | None]


def typing_only(node: ast.AST) -> bool:
    """Return whether ``node`` is an ``if TYPE_CHECKING:`` block."""
    test = node.test if isinstance(node, ast.If) else None
    name = test.attr if isinstance(test, ast.Attribute) else getattr(test, "id", "")
    return name == "TYPE_CHECKING"


def _alone(node: _Import, alias: ast.alias) -> ast.Module:
    """Return a module holding the import ``node`` with ``alias`` as its only name."""
    if isinstance(node, ast.Import):
        return ast.Module([ast.Import([alias])], [])
    return ast.Module([ast.ImportFrom(node.module, [alias], node.level)], [])


def _statements(tree: ast.Module, *, typing: bool) -> list[_Import]:
    """Return the imports of ``tree`` outside every function.

    With ``typing`` false the body of an ``if TYPE_CHECKING:`` block is left
    out too: what remains runs when the module is imported.
    """
    found: list[_Import] = []
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.append(node)
        elif isinstance(node, ast.If) and typing_only(node) and not typing:
            stack.extend(node.orelse)
        elif not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))
    return found


def _dotted(node: ast.expr) -> str:
    """Return ``a.b.c`` for a name or an attribute chain on a name, else ``""``."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(parts)]) if isinstance(node, ast.Name) else ""


def _own(function: ast.AST) -> set[str]:
    """Return the names ``function`` binds itself: parameters, targets, inner defs."""
    nodes = [node for node in ast.walk(function) if node is not function]
    named = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    stored = (n for n in nodes if isinstance(n, ast.Name))
    return (
        {node.arg for node in nodes if isinstance(node, ast.arg)}
        | {node.id for node in stored if not isinstance(node.ctx, ast.Load)}
        | {node.name for node in nodes if isinstance(node, named)}
    )


def _chains(function: ast.AST, names: list[ast.expr]) -> set[str]:
    """Return the dotted names among ``names`` that ``function`` does not bind."""
    own = _own(function)
    dotted = {_dotted(name) for name in names} - {""}
    return {chain for chain in dotted if chain.split(".")[0] not in own}


def _top_names(tree: ast.Module) -> set[str]:
    """Return the names the top level of ``tree`` binds: what a star import gives."""
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
        else:
            stored = (n for n in ast.walk(node) if isinstance(n, ast.Name))
            names.update(n.id for n in stored if isinstance(n.ctx, ast.Store))
    return names


def _uses(use: _Use, chains: set[str]) -> bool:
    """Return whether one of ``chains`` goes through the name the import binds.

    ``import a.b`` without ``as`` is used by ``a.b`` and what follows it,
    not by another ``a.c``. A star import of a scanned module is used by a
    name that module binds at its top level.
    """
    node, alias, module = use
    if alias.name == "*":
        return module is not None and bool(_top_names(module.tree) & chains)
    plain = isinstance(node, ast.Import) and alias.asname is None
    bound = alias.name if plain else alias.asname or alias.name
    return any(c == bound or c.startswith(f"{bound}.") for c in chains)


class MoveImports:
    """Find the imports a function needs and what they cost the module it moves to."""

    _index: ModuleIndex
    _keys: frozenset[str]
    _caps: dict[str, float]
    _resolved: LayerImports
    _named: dict[str, Module]

    def __new__(cls, index: ModuleIndex, caps: dict[str, float]) -> Self:
        """Resolve imports against the modules of ``index``.

        ``caps`` holds, by file as the coupling settings name it, the import
        cap each is granted.
        """
        self = super().__new__(cls)
        self._index = index
        self._caps = caps
        self._keys = frozenset(module.key for module in index.modules())
        self._resolved = LayerImports(index)
        self._named = {
            self._resolved.canonical_name(module): module for module in index.modules()
        }
        return self

    @property
    def index(self) -> ModuleIndex:
        """Return the modules imports are resolved against."""
        return self._index

    def needed(
        self, owner: Declaration, names: list[ast.expr], *, typing: bool
    ) -> dict[str, Module]:
        """Return, by key, the scanned modules ``names`` reach through imports.

        These are the modules named by each import of the module of
        ``owner``, outside every function, that binds one of ``names``: the
        function needs the same import wherever it moves. Each import names
        one module, as the layers gate reads it: ``from a import b`` names
        ``a.b`` when that is a module, else ``a``. With ``typing`` false the
        imports under ``if TYPE_CHECKING:`` are left out.
        """
        nodes = _statements(owner.module.tree, typing=typing)
        found = (module for _, _, module in self._used(owner, names, nodes))
        return {module.key: module for module in found if module is not None}

    def counted(self, owner: Declaration, names: list[ast.expr]) -> set[str]:
        """Return the keys the coupling gate counts for the imports ``names`` need.

        The coupling gate counts the imports written directly in a module's
        body, by its own reading of each.
        """
        body = (ast.Import, ast.ImportFrom)
        nodes = [node for node in owner.module.tree.body if isinstance(node, body)]
        resolver = self._resolver(owner.module)
        found: set[str] = set()
        for node, alias, _ in self._used(owner, names, nodes):
            found.update(resolver.internal_imports(_alone(node, alias)))
        return found

    def exceeds(self, target: Module, added: set[str]) -> bool:
        """Return whether importing ``added`` takes ``target`` over its import limit.

        The limit is the file's cap, or without one the coupling gate's
        default: 10 for every module but ``__main__.py``. A module already
        over it is taken further over by any module it does not import yet.
        """
        held = self._resolver(target).internal_imports(target.tree)
        after = held | (added - {target.key})
        return len(after) > max(self._limit(target.path), len(held))

    def _used(
        self, owner: Declaration, names: list[ast.expr], nodes: list[_Import]
    ) -> Iterator[_Use]:
        """Yield each import among ``nodes``, one name at a time, that ``names`` use."""
        chains = _chains(owner.node, names)
        for node in nodes:
            for alias in node.names:
                use = (node, alias, self._module(owner.module, node, alias))
                if _uses(use, chains):
                    yield use

    def _module(self, module: Module, node: _Import, alias: ast.alias) -> Module | None:
        """Return the scanned module the import of ``alias`` in ``module`` names."""
        if isinstance(node, ast.Import):
            return self._named.get(alias.name)
        base = self._resolved.base(module, node)
        return self._named.get(f"{base}.{alias.name}") or self._named.get(base)

    def _limit(self, path: PurePath) -> float:
        """Return the most package modules the file ``path`` may import."""
        default = CouplingTargets().for_path(path.name).metric(_COUNT).target
        file = f"/{path.as_posix()}"
        caps = (cap for name, cap in self._caps.items() if file.endswith(f"/{name}"))
        return next(caps, default)

    def _resolver(self, module: Module) -> ImportResolver:
        return ImportResolver(
            module.key,
            self._keys,
            self._index.package_name,
            is_package=module.is_package,
        )
