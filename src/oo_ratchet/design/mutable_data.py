"""A value a function changes for its caller: Mutable Data."""

from __future__ import annotations

import ast
from itertools import chain
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.receiver_bindings import receiver_binding_counts
from oo_ratchet.core.domain.type_reference import type_name

from .field_types import direct_types
from .syntax_nodes import of_kind

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["mutable_data_findings"]

_SAYS = frozenset(
    [
        "accumulate",
        "add",
        "append",
        "apply",
        "attach",
        "clear",
        "collect",
        "configure",
        "consume",
        "discard",
        "drain",
        "drop",
        "evict",
        "extend",
        "fill",
        "fix",
        "forget",
        "inject",
        "insert",
        "into",
        "load",
        "mark",
        "merge",
        "mutate",
        "overlay",
        "pop",
        "populate",
        "prune",
        "push",
        "put",
        "record",
        "register",
        "remove",
        "reset",
        "set",
        "sort",
        "strip",
        "update",
        "write",
    ]
)
"""The words in a function's name that say it changes what it is given."""

_COLLECTIONS = frozenset(
    [
        "Counter",
        "Dict",
        "List",
        "MutableMapping",
        "MutableSequence",
        "MutableSet",
        "OrderedDict",
        "Set",
        "defaultdict",
        "deque",
        "dict",
        "list",
        "set",
    ]
)
"""The annotations of a collection that can be changed."""

_REMOVES = frozenset({"clear", "discard", "pop", "popitem", "popleft", "remove"})
_GROWS = frozenset(
    {"add", "append", "appendleft", "extend", "insert", "setdefault", "update"}
)
_REMOVED = "removes an entry of"
_OVERWRITTEN = "overwrites an entry of"

type _Change = tuple[int, str]
"""The line of a change and what the finding says."""


def mutable_data_findings(
    declarations: list[Declaration], types: ProjectTypes
) -> list[Finding]:
    """Return a finding for each parameter a function changes for its caller.

    A field assigned on a parameter that is a class of ``types``, outside that
    class, or an entry removed from or overwritten in a parameter that is a
    collection. A function whose name says it changes its argument
    (``_SAYS``), a dunder and a method of a builder are left alone. There is
    one finding per function and parameter, at the first change; the symbol
    is ``function.parameter``.
    """
    functions = (d for d in declarations if d.kind != "class")
    return list(chain.from_iterable(_in_function(d, types) for d in functions))


def _in_function(owner: Declaration, types: ProjectTypes) -> list[Finding]:
    """Return the findings on the parameters of the function ``owner``."""
    if _says_so(owner):
        return []
    nodes = FunctionShape(owner).nodes()
    found: list[Finding] = []
    for name, annotation in _parameters(owner):
        change = _change(owner, types, (name, annotation), nodes)
        if change is not None:
            site = Finding.Site(change[0], f"{owner.symbol}.{name}")
            found.append(owner.module.finding(Rules.MUTABLE_DATA, site, change[1]))
    return found


def _says_so(owner: Declaration) -> bool:
    """Return whether the name of ``owner`` or of its class says it changes."""
    name = owner.node.name
    dunder = name.startswith("__") and name.endswith("__")
    builder = owner.symbol.rpartition(".")[0].endswith("Builder")
    return dunder or builder or bool(set(name.split("_")) & _SAYS)


def _parameters(owner: Declaration) -> list[tuple[str, ast.expr]]:
    """Return each parameter of ``owner`` that says one type, with that type.

    The receiver, ``*args``, ``**kwargs`` and a parameter the function binds
    again do not hold a value of the caller's.
    """
    args = getattr(owner.node, "args", None)
    others = [getattr(args, "vararg", None), getattr(args, "kwarg", None)]
    skipped = {a.arg for a in [*others, owner.receiver] if a} | {"self", "cls"}
    bound = receiver_binding_counts(owner)
    return [
        (a.arg, found[0])
        for a in FunctionShape(owner).parameters()
        if a.arg not in skipped and bound[a.arg] == 1 and a.annotation is not None
        if len(found := direct_types(a.annotation)) == 1
    ]


def _change(
    owner: Declaration,
    types: ProjectTypes,
    parameter: tuple[str, ast.expr],
    nodes: list[ast.AST],
) -> _Change | None:
    """Return the first change the function makes to ``parameter``, or None."""
    name, annotation = parameter
    target = types.resolve(owner.module, annotation)
    if target is None:
        collection = type_name(annotation).rpartition(".")[2] in _COLLECTIONS
        return _entry_change(name, nodes) if collection else None
    own = target.key == (owner.module.key, owner.symbol.rpartition(".")[0])
    if own or target.symbol.endswith("Builder"):
        return None
    return _field_change(name, target.symbol, nodes)


def _field_change(name: str, typed: str, nodes: list[ast.AST]) -> _Change | None:
    """Return the first field of ``name``, a ``typed``, the function assigns.

    None when the function keeps a value once (it tests a field it then
    assigns) or puts one back (it assigns a field in a ``finally``).
    """
    stores = [n for n in _fields(name, nodes) if not isinstance(n.ctx, ast.Load)]
    if not stores or _is_kept(name, stores, nodes) or _is_put_back(stores, nodes):
        return None
    first = min(stores, key=lambda n: n.lineno)
    return first.lineno, f"assigns {name}.{first.attr}, a field of {typed}"


def _fields(name: str, nodes: list[ast.AST]) -> list[ast.Attribute]:
    """Return each ``name.<field>`` among ``nodes``."""
    return [n for n in of_kind(nodes, ast.Attribute) if _is_name(n.value, name)]


def _is_kept(name: str, stores: list[ast.Attribute], nodes: list[ast.AST]) -> bool:
    """Return whether ``nodes`` test a field of ``name`` above where it is stored."""
    tests = [n.test for n in nodes if isinstance(n, (ast.If, ast.While, ast.IfExp))]
    tests += of_kind(nodes, ast.Compare)
    read = _fields(name, list(chain.from_iterable(map(ast.walk, tests))))
    return any(t.attr == s.attr and t.lineno < s.lineno for t in read for s in stores)


def _is_put_back(stores: list[ast.Attribute], nodes: list[ast.AST]) -> bool:
    """Return whether one of ``stores`` is in the ``finally`` of a ``try``."""
    tries = of_kind(nodes, ast.Try)
    final = chain.from_iterable(t.finalbody for t in tries)
    inside = set(map(id, chain.from_iterable(map(ast.walk, final))))
    return any(id(store) in inside for store in stores)


def _entry_change(name: str, nodes: list[ast.AST]) -> _Change | None:
    """Return the first entry of the collection ``name`` the function changes.

    None when the collection is there to be changed: the function hands it or
    what it takes out of it back, empties it in a ``while`` loop, or adds to
    it too and so is building it.
    """
    if _is_passed_for_it(name, nodes):
        return None
    changes = [
        *((n.lineno, _REMOVED) for n in _calls(name, nodes, _REMOVES)),
        *_written(name, nodes),
    ]
    if not changes:
        return None
    line, done = min(changes)
    return line, f"{done} {name}"


def _is_passed_for_it(name: str, nodes: list[ast.AST]) -> bool:
    """Return whether the collection ``name`` is passed in to be changed."""
    handed = _is_handed_back(name, nodes)
    return handed or _is_drained(name, nodes) or _is_grown(name, nodes)


def _is_drained(name: str, nodes: list[ast.AST]) -> bool:
    """Return whether a ``while`` loop of ``nodes`` tests ``name``: a worklist."""
    tests = [loop.test for loop in of_kind(nodes, ast.While)]
    inside = chain.from_iterable(map(ast.walk, tests))
    return any(_is_name(n, name) for n in of_kind(inside, ast.Name))


def _is_handed_back(name: str, nodes: list[ast.AST]) -> bool:
    """Return whether ``nodes`` hand back ``name`` or what is taken out of it."""
    taken = set(map(id, _calls(name, nodes, _REMOVES)))
    return any(_is_name(v, name) or id(v) in taken for v in _handed(nodes))


def _handed(nodes: list[ast.AST]) -> list[ast.expr]:
    """Return what ``nodes`` return or yield, each item of a tuple by itself."""
    values = [r.value for r in of_kind(nodes, ast.Return)]
    values += [y.value for y in of_kind(nodes, ast.Yield)]
    parts = [v.elts if isinstance(v, ast.Tuple) else [v] for v in values if v]
    return list(chain.from_iterable(parts))


def _is_grown(name: str, nodes: list[ast.AST]) -> bool:
    """Return whether ``nodes`` add to the collection ``name``."""
    keys = [s for s in _items(name, nodes) if not isinstance(s.ctx, ast.Del)]
    added = any(not isinstance(s.slice, (ast.Constant, ast.Slice)) for s in keys)
    return added or bool(_calls(name, nodes, _GROWS))


def _written(name: str, nodes: list[ast.AST]) -> list[_Change]:
    """Return each entry of ``name`` that ``nodes`` delete or overwrite."""
    items = _items(name, nodes)
    return [(s.lineno, done) for s in items if (done := _done(s))]


def _done(item: ast.Subscript) -> str:
    """Return what storing or deleting ``item`` does to an entry, else "".

    An entry is overwritten when it is stored under a fixed key, as in
    ``config["x"] = value``; a key held in a variable collects entries.
    """
    if isinstance(item.ctx, ast.Del):
        return _REMOVED
    return _OVERWRITTEN if _is_fixed(item.slice) else ""


def _items(name: str, nodes: list[ast.AST]) -> list[ast.Subscript]:
    """Return each item of ``name`` that ``nodes`` store or delete."""
    found = of_kind(nodes, ast.Subscript)
    changed = [s for s in found if not isinstance(s.ctx, ast.Load)]
    return [s for s in changed if _is_name(s.value, name)]


def _calls(name: str, nodes: list[ast.AST], methods: frozenset[str]) -> list[ast.Call]:
    """Return each call among ``nodes`` of one of ``methods`` on ``name``."""
    pairs = [(c, c.func) for c in of_kind(nodes, ast.Call)]
    return [
        call
        for call, func in pairs
        if isinstance(func, ast.Attribute) and func.attr in methods
        if _is_name(func.value, name)
    ]


def _is_fixed(key: ast.expr) -> bool:
    """Return whether ``key`` is a string written in the code."""
    return isinstance(key, ast.Constant) and isinstance(key.value, str)


def _is_name(node: ast.expr, name: str) -> bool:
    """Return whether ``node`` is the name ``name``."""
    return isinstance(node, ast.Name) and node.id == name
