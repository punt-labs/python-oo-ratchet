"""A value a function changes for its caller: Mutable Data."""

from __future__ import annotations

import ast
import re
from itertools import chain, product
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.receiver_bindings import receiver_binding_counts
from oo_ratchet.core.domain.scopes import module_nodes
from oo_ratchet.core.domain.type_reference import type_name

from .field_types import direct_types
from .syntax_nodes import of_kind

if TYPE_CHECKING:
    from collections.abc import Sequence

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
        "delete",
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

_SOURCES = frozenset({"collections", "collections.abc", "typing"})
"""The modules a collection's name may be imported from."""

_WRAPPERS = frozenset({"Optional", "Union"})
"""What a parameter's annotation is read through; ``type[X]`` is not ``X``."""

_WORD_BOUNDARY = re.compile(r"_|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

_REMOVES = frozenset({"clear", "discard", "pop", "popitem", "popleft", "remove"})
_GROWS = frozenset(
    [
        "add",
        "append",
        "appendleft",
        "extend",
        "extendleft",
        "insert",
        "setdefault",
        "update",
    ]
)
_POPS = frozenset({"pop"})
_REMOVED = "removes an entry of"
_OVERWRITTEN = "overwrites an entry of"

_HANDS_BACK = (ast.Return, ast.Yield, ast.YieldFrom)
_BINDS = (ast.Assign, ast.AnnAssign, ast.NamedExpr)

type _Change = tuple[int, int, str]
"""The line and column of a change and what the finding says."""


def mutable_data_findings(
    declarations: list[Declaration], types: ProjectTypes
) -> list[Finding]:
    """Return a finding for each collection a function changes for its caller.

    An entry removed from or overwritten in a parameter that is a collection,
    not a class of ``types``. A function whose name says it changes its
    argument (``_SAYS``), a dunder and a method of a builder are left alone.
    There is one finding per function and parameter, at the first change; the
    symbol is ``function.parameter``.
    """
    functions = (d for d in declarations if d.kind != "class")
    return list(chain.from_iterable(_in_function(d, types) for d in functions))


def _in_function(owner: Declaration, types: ProjectTypes) -> list[Finding]:
    """Return the findings on the parameters of the function ``owner``."""
    if _says_so(owner):
        return []
    nodes = _without_bare_annotations(FunctionShape(owner).nodes())
    found: list[Finding] = []
    for name, annotation in _parameters(owner):
        if not _is_collection(owner, types, annotation):
            continue
        change = _entry_change(name, nodes)
        if change is not None:
            line, _, detail = change
            site = Finding.Site(line, f"{owner.symbol}.{name}")
            found.append(owner.module.finding(Rules.MUTABLE_DATA, site, detail))
    return found


def _without_bare_annotations(nodes: list[ast.AST]) -> list[ast.AST]:
    """Return ``nodes`` without each ``x[key]: int``, which stores nothing."""
    annotated = of_kind(nodes, ast.AnnAssign)
    bare = {id(a.target) for a in annotated if a.value is None}
    return [n for n in nodes if id(n) not in bare]


def _says_so(owner: Declaration) -> bool:
    """Return whether the name of ``owner`` or of its class says it changes."""
    name = owner.node.name
    dunder = name.startswith("__") and name.endswith("__")
    builder = owner.symbol.rpartition(".")[0].endswith("Builder")
    words = {word.lower() for word in _WORD_BOUNDARY.split(name)}
    return dunder or builder or bool(words & _SAYS)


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
        if len(found := direct_types(a.annotation, _WRAPPERS)) == 1
    ]


def _is_collection(
    owner: Declaration, types: ProjectTypes, annotation: ast.expr
) -> bool:
    """Return whether ``annotation`` names a collection that can be changed.

    A class of the scanned source that shares a collection's name is not one,
    nor is a name the module imports from outside ``_SOURCES``.
    """
    spelled = type_name(annotation)
    if spelled.rpartition(".")[2] not in _COLLECTIONS:
        return False
    if types.resolve(owner.module, annotation) is not None:
        return False
    return all(s in _SOURCES for s in _imported_from(owner, types, spelled))


def _imported_from(owner: Declaration, types: ProjectTypes, spelled: str) -> list[str]:
    """Return each module the imports of ``owner``'s module take ``spelled`` from.

    Empty when no import binds it, as for a builtin.
    """
    root, dot, rest = spelled.partition(".")
    return [
        f"{target}{dot}{rest}".rpartition(".")[0]
        for node in module_nodes(owner.module.tree)
        for bound, target in types.import_targets(owner.module, node)
        if bound == root
    ]


def _entry_change(name: str, nodes: list[ast.AST]) -> _Change | None:
    """Return the first entry of the collection ``name`` the function changes.

    None when the collection is there to be changed: the function hands it or
    what it takes out of it back, empties it in a ``while`` loop, or adds to
    it too and so is building it.
    """
    if _is_passed_for_it(name, nodes):
        return None
    restored = _restored(name, nodes)
    kept = [n for n in nodes if id(n) not in restored]
    removed = _calls(name, kept, _REMOVES)
    changes = [
        *((n.lineno, n.col_offset, _REMOVED) for n in removed),
        *_written(name, kept),
    ]
    if not changes:
        return None
    line, column, done = min(changes)
    return line, column, f"{done} {name}"


def _restored(name: str, nodes: list[ast.AST]) -> set[int]:
    """Return the ids of each removal a store undoes, and of that store."""
    items = _items(name, nodes)
    stored = [s for s in items if isinstance(s.ctx, ast.Store)]
    pairs = product(_taken(name, nodes), stored)
    undone = [(out, back) for (out, key), back in pairs if _is_restore(out, key, back)]
    return {id(node) for pair in undone for node in pair}


def _taken(name: str, nodes: list[ast.AST]) -> list[tuple[ast.expr, ast.expr]]:
    """Return each removal of one entry of ``name``, with the key it names."""
    popped = [(c, c.args[0]) for c in _calls(name, nodes, _POPS) if c.args]
    items = _items(name, nodes)
    deleted = [(s, s.slice) for s in items if isinstance(s.ctx, ast.Del)]
    return [*popped, *deleted]


def _is_restore(out: ast.expr, key: ast.expr, back: ast.Subscript) -> bool:
    """Return whether ``back`` stores under ``key``, on the line of ``out`` or later."""
    same = _is_fixed(key) and ast.dump(key) == ast.dump(back.slice)
    return same and back.lineno >= out.lineno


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
    """Return what ``nodes`` return or yield, and what they assigned to it."""
    values = [n.value for n in nodes if isinstance(n, _HANDS_BACK)]
    parts = _all_parts(values)
    return parts + _all_parts(_assigned(nodes, _names(parts)))


def _assigned(nodes: list[ast.AST], names: set[str]) -> list[ast.expr | None]:
    """Return each value that ``nodes`` assign to one of ``names``."""
    bindings = [n for n in nodes if isinstance(n, _BINDS)]
    return [b.value for b in bindings if names & _names(_all_parts(_targets(b)))]


def _targets(binding: ast.Assign | ast.AnnAssign | ast.NamedExpr) -> list[ast.expr]:
    """Return what ``binding`` assigns to."""
    return binding.targets if isinstance(binding, ast.Assign) else [binding.target]


def _names(parts: list[ast.expr]) -> set[str]:
    """Return the names among ``parts``."""
    return {p.id for p in parts if isinstance(p, ast.Name)}


def _all_parts(values: Sequence[ast.expr | None]) -> list[ast.expr]:
    """Return what each of ``values`` may itself be."""
    return list(chain.from_iterable(map(_parts, filter(None, values))))


def _parts(value: ast.expr) -> list[ast.expr]:
    """Return what ``value`` may itself be; what a call wraps is not it."""
    inner = _inside(value)
    return list(chain.from_iterable(map(_parts, inner))) if inner else [value]


def _inside(value: ast.expr) -> list[ast.expr]:
    """Return the expressions ``value`` holds or chooses between, as they are."""
    match value:
        case ast.Tuple(elts=items) | ast.List(elts=items):
            return items
        case ast.IfExp(body=body, orelse=orelse):
            return [body, orelse]
        case ast.BoolOp(values=choices):
            return choices
        case ast.NamedExpr(value=named):
            return [named]
        case _:
            return []


def _is_grown(name: str, nodes: list[ast.AST]) -> bool:
    """Return whether ``nodes`` add to the collection ``name``."""
    keys = [s for s in _items(name, nodes) if not isinstance(s.ctx, ast.Del)]
    added = any(not isinstance(s.slice, ast.Constant) for s in keys)
    return added or bool(_calls(name, nodes, _GROWS))


def _written(name: str, nodes: list[ast.AST]) -> list[_Change]:
    """Return each entry of ``name`` that ``nodes`` delete or overwrite."""
    items = _items(name, nodes)
    return [(s.lineno, s.col_offset, done) for s in items if (done := _done(s))]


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
