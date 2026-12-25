"""Classes that wrap one value for one holder and add nothing: Inline Class."""

from __future__ import annotations

import ast
from collections import Counter
from itertools import chain
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.findings import Finding, Rules

from .class_users import ClassUsers
from .single_field import single_field
from .syntax_nodes import bare_name, functions_in, of_kind, quoted_names

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["thin_wrapper_findings"]

type _Mention = tuple[str, ast.ClassDef | None, bool]
"""A name, the class that has a field of it here, and whether the use is allowed."""
type _Site = tuple[str, ast.ClassDef | None, bool]
"""A mention of one name: its module in place of the name."""
type _Sites = Mapping[str, list[_Site]]


def thin_wrapper_findings(
    declarations: list[Declaration], index: ModuleIndex, types: ProjectTypes
) -> list[Finding]:
    """Return a finding for each top-level class that only wraps one value.

    The class has one field and no behaviour (``single_field``), and the tree
    names it only as the annotation of a field of one other class, its
    holder, and in calls that build it, all in the holder's module
    (``_holder``). A class whose name another signature, annotation or check
    uses is a type of its own and is left alone. So is one that a package
    offers: ``types`` finds the class an import of an ``__init__`` names.
    The holder's annotation must resolve to the class through the imports of
    its module (``_is_named_in``). A class or a holder whose name two classes
    of the tree share is left alone.
    """
    wrappers = _wrappers(declarations)
    sites = _sites(index.modules() if wrappers else [], wrappers)
    classes = of_kind((owner.node for owner in declarations), ast.ClassDef)
    named = Counter(node.name for node in classes)
    held = list(_held(declarations, wrappers, (sites, named)))
    if not held:
        return []
    users = ClassUsers(index, declarations, types)
    return [
        owner.finding(
            Rules.THIN_WRAPPER, f"one field and no behaviour, held only by {holder}"
        )
        for owner, holder, module in held
        if _only_used_in(users, owner, module)
        and _is_named_in(index.get(module), owner, types)
    ]


def _is_named_in(
    module: Module | None, owner: Declaration, types: ProjectTypes
) -> bool:
    """Return whether an annotation in ``module`` resolves to the class ``owner``.

    ``types`` resolves a name through the imports of ``module``. When none
    does, the holder there holds a class from outside the tree that has the
    same name.
    """
    nodes = ast.walk(module.tree) if module else ()
    fields = of_kind(nodes, ast.AnnAssign)
    return any(types.resolve(module, f.annotation) is owner for f in fields if module)


def _only_used_in(users: ClassUsers, owner: Declaration, module: str) -> bool:
    """Return whether no package offers ``owner`` and only ``module`` imports it."""
    found = users.of(owner)
    return not found.offered and found.modules <= {module}


def _wrappers(declarations: list[Declaration]) -> dict[str, ast.ClassDef]:
    """Return the top-level classes of one field and no behaviour, by name."""
    top = [owner.node for owner in declarations if "." not in owner.symbol]
    return {n.name: n for n in of_kind(top, ast.ClassDef) if single_field(n)}


def _held(
    declarations: list[Declaration],
    wrappers: Mapping[str, ast.ClassDef],
    uses: tuple[_Sites, Counter[str]],
) -> Iterator[tuple[Declaration, str, str]]:
    """Yield each of ``wrappers`` one class holds, with the holder and its module.

    ``uses`` are the mentions of each wrapper's name in the tree, and how
    many classes of the tree have each name.
    """
    sites, named = uses
    for owner in declarations:
        node = wrappers.get(owner.symbol)
        if node is not None and node is owner.node:
            holder, module = _holder(node, sites[node.name], named)
            if holder:
                yield owner, holder, module


def _sites(
    modules: Iterable[Module], wrappers: Mapping[str, ast.ClassDef]
) -> dict[str, list[_Site]]:
    """Return every mention in ``modules`` of each name of ``wrappers``."""
    found: dict[str, list[_Site]] = {name: [] for name in wrappers}
    own = _own(wrappers.values())
    for module in modules:
        nodes = list(ast.walk(module.tree))
        for name, holder, allowed in chain(_mentions(nodes, own), _quoted(nodes)):
            if name in found:
                found[name].append((module.key, holder, allowed))
    return found


def _own(wrappers: Iterable[ast.ClassDef]) -> set[int]:
    """Return the return annotations of the methods of ``wrappers``."""
    return {id(m.returns) for c in wrappers for m in functions_in(c.body)}


def _mentions(nodes: list[ast.AST], own: set[int]) -> Iterator[_Mention]:
    """Yield each name ``nodes`` mention, and whether as a field or in a call.

    A field is the whole annotation of a name in a class body, and comes with
    that class. A node of ``own``, the return annotations of the wrappers' own
    methods, is no mention.
    """
    held = _field_types(nodes)
    built = {id(n.func) for n in of_kind(nodes, ast.Call)}
    for node in nodes:
        holder = held.get(id(node))
        if id(node) not in own:
            yield bare_name(node), holder, holder is not None or id(node) in built


def _field_types(nodes: list[ast.AST]) -> dict[int, ast.ClassDef]:
    """Return the annotation of each field declared among ``nodes``, with its class."""
    classes = of_kind(nodes, ast.ClassDef)
    return {
        id(f.annotation): c for c in classes for f in of_kind(c.body, ast.AnnAssign)
    }


def _quoted(nodes: list[ast.AST]) -> list[_Mention]:
    """Return every name in a string among ``nodes`` that reads as an expression.

    A docstring is left out. A quoted annotation and an ``__all__`` name a
    class this way; neither is an allowed use.
    """
    docs = {id(n.value) for n in of_kind(nodes, ast.Expr)}
    values = (n.value for n in of_kind(nodes, ast.Constant) if id(n) not in docs)
    texts = map(str, filter(lambda value: isinstance(value, str), values))
    names = chain.from_iterable(map(quoted_names, texts))
    return [(bare_name(name), None, False) for name in names]


def _holder(
    node: ast.ClassDef, sites: list[_Site], named: Counter[str]
) -> tuple[str, str]:
    """Return the one class that holds ``node`` and its module, else two "".

    ``sites`` are the mentions of the name of ``node``: fields of one other
    class and calls, all in one module. ``named`` counts the classes of each
    name: the name of ``node`` and the holder's are each that of one class.
    """
    holder = _one_holder(sites)
    module = _one_module(sites)
    if holder is None or holder is node or not module:
        return "", ""
    alone = (named[holder.name], named[node.name]) == (1, 1)
    return (holder.name, module) if alone else ("", "")


def _one_holder(sites: list[_Site]) -> ast.ClassDef | None:
    """Return the class with a field among ``sites`` when there is one, else None."""
    holders = {id(holder): holder for _, holder, _ in sites if holder is not None}
    return min(holders.values(), key=id) if len(holders) == 1 else None


def _one_module(sites: list[_Site]) -> str:
    """Return the one module of ``sites`` when each is an allowed use, else ""."""
    modules = {module for module, _, _ in sites}
    allowed = all(ok for _, _, ok in sites)
    return min(modules) if allowed and len(modules) == 1 else ""
