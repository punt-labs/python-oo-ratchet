"""The package modules a function's move would make another module import."""

from __future__ import annotations

import ast
import symtable
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.packagemodules import PackageModules
from oo_ratchet.coupling.thresholds import CouplingTargets

from .syntax_nodes import of_kind, reach

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex

_COUNT = "efferent_coupling"

type _Import = ast.Import | ast.ImportFrom
type _Kinds = tuple[type[ast.AST], ...]

_SCOPES: _Kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_NAMESPACES: _Kinds = (*_SCOPES, ast.ClassDef)
type _Use = tuple[_Import, ast.alias, Module | None]
type _Symbol = tuple[str, bool]


def typing_only(node: ast.AST) -> bool:
    """Return whether ``node`` is an ``if TYPE_CHECKING:`` block."""
    test = node.test if isinstance(node, ast.If) else None
    name = test.attr if isinstance(test, ast.Attribute) else getattr(test, "id", "")
    return name == "TYPE_CHECKING"


def _default_limit(name: str) -> float:
    """Return the coupling gate's import limit for a file ``name`` without a cap."""
    return CouplingTargets().for_path(name).metric(_COUNT).target


def _alone(node: _Import, alias: ast.alias) -> ast.Module:
    """Return a module holding the import ``node`` with ``alias`` as its only name."""
    if isinstance(node, ast.Import):
        return ast.Module([ast.Import([alias])], [])
    return ast.Module([ast.ImportFrom(node.module, [alias], node.level)], [])


def _imports(nodes: Iterable[ast.AST]) -> list[_Import]:
    """Return those of ``nodes`` that are an import."""
    return [n for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom))]


def _statements(tree: ast.Module, closed: _Kinds, *, typing: bool) -> list[_Import]:
    """Return the imports of ``tree`` that are not inside a ``closed`` node.

    With ``typing`` false the body of an ``if TYPE_CHECKING:`` block is left
    out too.
    """
    found: list[_Import] = []
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.append(node)
        elif isinstance(node, ast.If) and typing_only(node) and not typing:
            stack.extend(node.orelse)
        elif not isinstance(node, closed):
            stack.extend(ast.iter_child_nodes(node))
    return found


def _dotted(node: ast.expr) -> str:
    """Return ``a.b.c`` for a name or an attribute chain on a name, else ``""``."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(parts)]) if isinstance(node, ast.Name) else ""


def _local(node: ast.AST) -> str:
    """Return the name ``node`` binds as a parameter, a target or a def, else ``""``."""
    if isinstance(node, ast.arg):
        return node.arg
    if isinstance(node, ast.Name):
        return "" if isinstance(node.ctx, ast.Load) else node.id
    named = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return node.name if isinstance(node, named) else ""


def _symbols(table: symtable.SymbolTable, *, top: bool = True) -> Iterator[_Symbol]:
    """Yield each symbol of ``table`` and of every scope inside it.

    The flag says whether the code reads the name from its module: at the
    top, a name a decorator, a default or an annotation reads; in the
    function and the scopes inside it, a name that scope resolves as global.
    """
    for symbol in table.get_symbols():
        read = symbol.is_referenced() if top else symbol.is_global()
        yield symbol.get_name(), read
    for child in table.get_children():
        yield from _symbols(child, top=False)


def _own_names(function: ast.AST) -> set[str]:
    """Return the names ``function`` binds itself and never reads from its module.

    Python's own symbol table decides: a parameter, a local, a comprehension
    target or a nested class's attribute.
    """
    table = symtable.symtable(ast.unparse(function), "<function>", "exec")
    symbols = list(_symbols(table))
    return {name for name, _ in symbols} - {name for name, read in symbols if read}


def _chains(function: ast.AST, names: list[ast.expr]) -> set[str]:
    """Return the dotted names among ``names`` that ``function`` reads from its module.

    A name the function binds itself (``_own_names``) is not such a read. A name
    the symbol table does not hold at all is one: Python 3.14 leaves out a
    name written only in a local's annotation, and the answer must not
    change with the Python that runs the scan. Each is the longest dotted
    name written: ``a.b.c`` is not also a use of ``a.b`` or of ``a``.
    """
    held = _own_names(function)
    inner = {id(name.value) for name in of_kind(names, ast.Attribute)}
    dotted = {_dotted(name) for name in names if id(name) not in inner} - {""}
    return {chain for chain in dotted if chain.split(".")[0] not in held}


def _bound(node: ast.AST) -> set[str]:
    """Return the names ``node`` itself binds as a def, an import or a target."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {(a.asname or a.name).split(".")[0] for a in node.names}
    name = _local(node)
    return {name} if name else set()


def _top_names(tree: ast.Module) -> set[str]:
    """Return the names ``tree`` binds outside its functions and classes.

    These are what a star import of the module can give; ``__all__`` is not
    read, so a name it leaves out still counts.
    """
    return {name for node in reach(tree, _NAMESPACES) for name in _bound(node)}


def _definitions(tree: ast.Module) -> set[str]:
    """Return the names ``tree`` defines: what it binds other than by an import."""
    imports = (ast.Import, ast.ImportFrom)
    nodes = (n for n in reach(tree, _NAMESPACES) if not isinstance(n, imports))
    return {name for node in nodes for name in _bound(node)}


def _uses(use: _Use, chains: set[str]) -> bool:
    """Return whether one of ``chains`` goes through the name the import binds.

    ``import a.b`` without ``as`` is used by ``a.b`` and what follows it,
    and by the bare ``a``, not by another ``a.c``. A star import of a
    scanned module is used by a name that module binds outside its
    functions and classes.
    """
    _, alias, module = use
    if alias.name == "*":
        return module is not None and bool(_top_names(module.tree) & chains)
    bound = f"{alias.asname or alias.name}."
    dotted = [f"{chain}." for chain in chains]
    return any(c.startswith(bound) or bound.startswith(c) for c in dotted)


def _code(owner: Declaration) -> ast.AST:
    """Return the code of ``owner``: a whole module stands in a class node.

    Python reads some statements in a module that it refuses in a class.
    """
    whole = owner.kind == "module"
    return ast.Module(owner.node.body, []) if whole else owner.node


class MoveImports:
    """Find the imports a function needs and what they cost the module it moves to."""

    _package: PackageModules
    _caps: dict[str, float]
    _resolved: LayerImports
    _named: dict[str, Module]

    def __new__(cls, index: ModuleIndex, caps: dict[str, float]) -> Self:
        """Resolve imports against the modules of ``index``.

        ``caps`` holds, by the absolute path of a file, the import cap the
        coupling settings grant it.
        """
        self = super().__new__(cls)
        self._caps = caps
        self._package = PackageModules.from_index(index)
        self._resolved = LayerImports(index)
        self._named = {
            self._resolved.canonical_name(module): module for module in index.modules()
        }
        return self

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
        nodes = _statements(owner.module.tree, _NAMESPACES, typing=typing)
        found = (module for _, _, module in self._used(owner, names, nodes))
        return {module.key: module for module in found if module is not None}

    def imports_back(
        self, owner: Declaration, names: list[ast.expr], home: str
    ) -> bool:
        """Return whether moving ``owner`` to the module ``home`` needs a circle.

        A function whose ``names`` read what its own module defines needs
        ``home`` to import that module. That is a circle when the module loads
        ``home``, directly or through the modules it imports. The function's
        own name is not counted: it moves with the function.
        """
        defined = _definitions(owner.module.tree) - {owner.node.name}
        read = {chain.split(".")[0] for chain in _chains(_code(owner), names)}
        return bool(defined & read) and self.reaches([owner.module], home)

    def reaches(self, pending: list[Module], home: str) -> bool:
        """Return whether importing any ``pending`` module loads the module ``home``.

        Imports are followed through the scanned modules they load.
        """
        seen: set[str] = set()
        while pending:
            module = pending.pop()
            if module.key in seen:
                continue
            seen.add(module.key)
            loaded = self.loaded(module)
            if any(name == home or name.startswith(f"{home}.") for name in loaded):
                return True
            pending.extend(self._named[name] for name in loaded & self._named.keys())
        return False

    def counted(self, owner: Declaration, names: list[ast.expr]) -> set[str]:
        """Return the keys the coupling gate counts for the imports ``names`` need.

        The coupling gate counts the imports written directly in a module's
        body, by its own reading of each.
        """
        nodes = _imports(owner.module.tree.body)
        resolver = self._resolver(owner.module)
        found: set[str] = set()
        for node, alias, _ in self._used(owner, names, nodes):
            found.update(resolver.internal_imports(_alone(node, alias)))
        return found

    def loaded(self, module: Module, root: ast.AST | None = None) -> set[str]:
        """Return the dotted names the imports of ``module`` load.

        Without ``root`` these are the imports that run when the module is
        imported; with a function as ``root``, the imports written inside it.
        ``from a import b`` gives both ``a`` and ``a.b``: ``b`` may be a module.
        """
        if root is None:
            nodes = _statements(module.tree, _SCOPES, typing=False)
        else:
            nodes = _imports(ast.walk(root))
        return set[str]().union(*(self._loads(module, node) for node in nodes))

    def exceeds(self, target: Module, added: set[str]) -> bool:
        """Return whether importing ``added`` takes ``target`` over its import limit.

        The limit is the file's cap, or without one the coupling gate's
        default: 10 for every module but ``__main__.py``. A module already
        over it is taken further over by any module it does not import yet.
        """
        held = self._held(target)
        after = held | (added - {target.key})
        return len(after) > max(self._limit(target), len(held))

    def _held(self, module: Module) -> set[str]:
        """Return the package modules ``module`` imports, as the coupling gate reads."""
        return self._resolver(module).internal_imports(module.tree)

    def _used(
        self, owner: Declaration, names: list[ast.expr], nodes: list[_Import]
    ) -> Iterator[_Use]:
        """Yield each import among ``nodes``, one name at a time, that ``names`` use."""
        chains = _chains(_code(owner), names)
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

    def _loads(self, module: Module, node: _Import) -> set[str]:
        """Return the dotted names the import ``node`` of ``module`` loads."""
        if isinstance(node, ast.Import):
            return {alias.name for alias in node.names}
        base = self._resolved.base(module, node)
        return {base, *(f"{base}.{alias.name}" for alias in node.names)}

    def _limit(self, module: Module) -> float:
        """Return the most package modules the file of ``module`` may import."""
        default = _default_limit(module.path.name)
        file = module.path.as_posix().removeprefix("./")
        named = (file, f"/{file}")
        caps = (cap for name, cap in self._caps.items() if name.endswith(named))
        return next(caps, default)

    def _resolver(self, module: Module) -> ImportResolver:
        return ImportResolver(module.key, self._package, is_package=module.is_package)
