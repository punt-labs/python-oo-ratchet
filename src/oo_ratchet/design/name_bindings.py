"""Which names a module or a function binds, and which it reads from its module."""

from __future__ import annotations

import ast
import symtable
from collections.abc import Iterator

from oo_ratchet.core.domain.parsing import depth_as_syntax_error

from .syntax_nodes import of_kind, reach

__all__ = ["NAMESPACES", "chains", "definitions", "has_symbols", "top_names"]

NAMESPACES: tuple[type[ast.AST], ...] = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.Lambda,
    ast.ClassDef,
)
"""The nodes whose inside binds no name of the module."""

_BINDS: dict[type[ast.AST], str] = {
    ast.arg: "arg",
    ast.FunctionDef: "name",
    ast.AsyncFunctionDef: "name",
    ast.ClassDef: "name",
    ast.MatchAs: "name",
    ast.MatchStar: "name",
    ast.MatchMapping: "rest",
}
"""The field of a node that holds the name it binds, by the kind of node."""

type _Symbol = tuple[str, bool]


def chains(function: ast.AST, names: list[ast.expr]) -> set[str]:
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


def has_symbols(function: ast.AST) -> bool:
    """Return whether Python can build the symbol table ``chains`` reads.

    The table is built from the function written out again, with parentheses
    the source did not need: text too deeply nested for the parser.
    """
    try:
        _table(function)
    except SyntaxError:
        return False
    return True


def definitions(tree: ast.Module) -> set[str]:
    """Return the names ``tree`` defines: what it binds other than by an import.

    A comprehension's variable is its own, while a ``:=`` inside one binds in
    the module. A name any function or class declares ``global`` is the
    module's too.
    """
    every = list(ast.walk(tree))
    skipped = _loop_variables(every)
    imports = (ast.Import, ast.ImportFrom)
    nodes = (
        n
        for n in reach(tree, NAMESPACES)
        if not (isinstance(n, imports) or id(n) in skipped)
    )
    declared = {name for n in of_kind(every, ast.Global) for name in n.names}
    return declared.union(*(_bound(node) for node in nodes))


def top_names(tree: ast.Module) -> set[str]:
    """Return the names ``tree`` binds outside its functions and classes.

    These are what a star import of the module can give; ``__all__`` is not
    read, so a name it leaves out still counts.
    """
    return {name for node in reach(tree, NAMESPACES) for name in _bound(node)}


def _loop_variables(nodes: list[ast.AST]) -> set[int]:
    """Return the ids of the targets of each comprehension among ``nodes``."""
    loops = of_kind(nodes, ast.comprehension)
    return {id(n) for loop in loops for n in ast.walk(loop.target)}


def _bound(node: ast.AST) -> set[str]:
    """Return the names ``node`` itself binds as a def, an import or a target."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {(a.asname or a.name).split(".")[0] for a in node.names}
    name = _local(node)
    return {name} if name else set()


def _local(node: ast.AST) -> str:
    """Return the name ``node`` binds as a parameter, a target or a def, else ``""``.

    A ``match`` capture is such a target.
    """
    if isinstance(node, ast.Name):
        return "" if isinstance(node.ctx, ast.Load) else node.id
    field = _BINDS.get(type(node))
    return (getattr(node, field) or "") if field else ""


def _dotted(node: ast.expr) -> str:
    """Return ``a.b.c`` for a name or an attribute chain on a name, else ``""``."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(parts)]) if isinstance(node, ast.Name) else ""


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
    symbols = list(_symbols(_table(function)))
    return {name for name, _ in symbols} - {name for name, read in symbols if read}


def _table(function: ast.AST) -> symtable.SymbolTable:
    """Return the symbol table of ``function``; too deep is a ``SyntaxError``."""
    with depth_as_syntax_error("<function>"):
        return symtable.symtable(ast.unparse(function), "<function>", "exec")
