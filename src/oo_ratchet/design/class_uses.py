"""How a tree uses each class name: built and called on the spot, or otherwise."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING, Self

from .own_instance import handed_out, instances
from .syntax_nodes import arguments, functions_in, of_kind, reach

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from oo_ratchet.core.domain.astnames import Method
    from oo_ratchet.core.domain.modules import Module

__all__ = ["ClassUses"]


_CONSTRUCTORS = ("__new__", "__init__")
_TYPE_CHECKS = ("isinstance", "issubclass")
_REPEATS = (
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Lambda,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)

type _Kept = tuple[str, str, str]
type _Bound = tuple[str, ast.expr]


def _keeps_nothing(node: ast.ClassDef) -> set[int]:
    """Return the mentions of the name of ``node`` in its body that keep nothing.

    The return annotation of a constructor; the name as the owner of an
    attribute that is not a method decorated with anything but
    ``@staticmethod`` (``Name.LIMIT``, ``Name._static(...)``); and the name
    as an argument of ``isinstance`` or ``issubclass``. Any other mention can
    hand an instance or the class on.
    """
    inside = list(ast.walk(node))
    safe = [*_built_type(node), *_owners(node, inside), *_type_checked(inside)]
    return {id(n) for n in safe if isinstance(n, ast.Name) and n.id == node.name}


def _built_type(node: ast.ClassDef) -> list[ast.expr | None]:
    """Return the return annotations of the constructors of ``node``."""
    defs = functions_in(node.body)
    return [n.returns for n in defs if n.name in _CONSTRUCTORS]


def _owners(node: ast.ClassDef, inside: list[ast.AST]) -> list[ast.expr]:
    """Return the owner of each attribute that is not a builder of ``node``."""
    builders = _builders(node)
    reads = of_kind(inside, ast.Attribute)
    return [n.value for n in reads if n.attr not in builders]


def _builders(node: ast.ClassDef) -> set[str]:
    """Return the methods of ``node`` decorated with anything but ``@staticmethod``."""
    defs = functions_in(node.body)
    return {n.name for n in defs if _decorators(n) - {"staticmethod"}}


def _decorators(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return the decorators of ``node`` as written."""
    return set(map(ast.unparse, node.decorator_list))


def _type_checked(inside: list[ast.AST]) -> list[ast.expr]:
    """Return the arguments of each ``isinstance`` and ``issubclass`` call."""
    return arguments(inside, _TYPE_CHECKS)


def _straight(scope: ast.AST) -> list[ast.AST]:
    """Return the nodes of ``scope`` that run once per run of it.

    Nothing inside a loop, a comprehension or a nested function is returned.
    """
    return reach(scope, _REPEATS)


def _shared(scope: ast.AST) -> set[str]:
    """Return the names ``scope`` declares ``global`` or ``nonlocal``."""
    declared = [n for n in ast.walk(scope) if isinstance(n, ast.Global | ast.Nonlocal)]
    return {name for n in declared for name in n.names}


def _attribute_reads(nodes: list[ast.AST]) -> list[tuple[str, str]]:
    """Return ``(x, attr)`` for each ``x.attr`` in ``nodes`` that is not called."""
    return [
        (n.value.id, n.attr) for n in _reads(nodes) if isinstance(n.value, ast.Name)
    ]


def _reads(nodes: list[ast.AST]) -> list[ast.Attribute]:
    """Return each attribute among ``nodes`` that is read and is no call's callee."""
    called = {id(n.func) for n in of_kind(nodes, ast.Call)}
    loads = [n for n in of_kind(nodes, ast.Attribute) if isinstance(n.ctx, ast.Load)]
    return [n for n in loads if id(n) not in called]


def _kept(holder: ast.ClassDef) -> Iterator[tuple[ast.expr, _Kept]]:
    """Yield each callee a constructor of ``holder`` builds into a field called once.

    The field qualifies when the class body stores it once, in ``self.f =
    callee(...)`` in a constructor, and reads it once, as the receiver of
    ``self.f.method(...)`` in another method, each outside any loop,
    comprehension or nested function. ``self`` is the instance the method
    runs on (``_owns``): a field of another object does not count. With the
    callee come the name of ``holder``, the method that makes the call
    (``_root``) and the method called. The class-level annotation of the
    field is yielded the same way.
    """
    defs = functions_in(holder.body)
    touched = _touched(holder)
    others = [n for n in defs if n.name not in _CONSTRUCTORS]
    calls = _field_calls(others, touched, holder.name)
    for field, callee in _bindings(holder, defs):
        once = (touched[field, ast.Store], touched[field, ast.Load]) == (1, 1)
        if once and field in calls:
            yield callee, (holder.name, *calls[field])


def _kept_uses(nodes: list[ast.AST]) -> dict[int, _Kept]:
    """Return the use of each callee a class among ``nodes`` keeps in a field."""
    classes = of_kind(nodes, ast.ClassDef)
    return {id(callee): use for c in classes for callee, use in _kept(c)}


def _touched(holder: ast.ClassDef) -> Counter[tuple[str, type]]:
    """Count the stores and loads of each attribute name in ``holder``."""
    named = of_kind(ast.walk(holder), ast.Attribute)
    return Counter((n.attr, type(n.ctx)) for n in named)


def _bindings(holder: ast.ClassDef, defs: list[Method]) -> list[_Bound]:
    """Return each field of ``holder`` with what it is built from or annotated as.

    The constructors among ``defs``, the methods of ``holder``, give the
    ``self.f = callee(...)`` bindings; the class body gives the annotations.
    """
    builders = [n for n in defs if n.name in _CONSTRUCTORS]
    found = [_field_binding(n, b, holder.name) for b in builders for n in _straight(b)]
    bound = list(filter(None, found))
    return [*bound, *_noted(holder, bound)]


def _noted(holder: ast.ClassDef, bound: list[_Bound]) -> list[_Bound]:
    """Return each annotation of ``holder`` that names what its field is built from.

    ``bound`` holds the ``(f, callee)`` bindings of the constructors. A field
    built from something else keeps no instance of the class it is annotated as.
    """
    built = [(f, ast.unparse(c)) for f, c in bound]
    notes = filter(None, map(_annotated, holder.body))
    return [(f, a) for f, a in notes if (f, ast.unparse(a)) in built]


def _field_calls(
    methods: list[Method], touched: Counter[tuple[str, type]], owner: str
) -> dict[str, tuple[str, str]]:
    """Return each field a method calls once per run, with the caller and the callee.

    ``self.f.method(...)`` gives ``{"f": (<root of the method it is in>,
    "method")}``. ``touched`` counts the stores and loads of each attribute
    name in the class.
    """
    calls = _own_calls(methods, owner)
    callers = {f.attr: m for m, f in calls if isinstance(f.value, ast.Name)}
    return {
        f.value.attr: (_root(m, callers, touched), f.attr)
        for m, f in calls
        if isinstance(f.value, ast.Attribute)
    }


def _own_calls(methods: list[Method], owner: str) -> list[tuple[str, ast.Attribute]]:
    """Return the calls each method makes once per run on its own instance.

    ``self.method(...)`` and ``self.f.method(...)`` each give the name of the
    method that makes the call and the ``x.method`` called. A call on another
    object, or on a field of one, is left out.
    """
    calls = [(m, f) for m in methods for f in filter(None, map(_called, _straight(m)))]
    return [(m.name, f) for m, f in calls if _owns(m, owner, _receiver(f))]


def _receiver(func: ast.Attribute) -> ast.expr:
    """Return ``x`` of ``x.method`` and of ``x.f.method``."""
    owner = func.value
    return owner.value if isinstance(owner, ast.Attribute) else owner


def _owns(method: Method, owner: str, node: ast.expr) -> bool:
    """Return whether ``node`` names the instance ``method`` runs on."""
    return isinstance(node, ast.Name) and node.id in instances(method, owner)


def _called(node: ast.AST) -> ast.Attribute | None:
    """Return the ``x.method`` of the call ``x.method(...)``, else None."""
    func = node.func if isinstance(node, ast.Call) else None
    return func if isinstance(func, ast.Attribute) else None


def _root(
    method: str, callers: dict[str, str], touched: Counter[tuple[str, type]]
) -> str:
    """Return the method each run of which runs ``method`` once.

    ``method`` itself, unless the class names it once, in a call that runs
    once per run of another method: then the root of that method.
    """
    seen = {method}
    while touched[method, ast.Load] == 1 and callers.get(method, method) not in seen:
        method = callers[method]
        seen.add(method)
    return method


def _built_into(node: ast.AST) -> tuple[ast.expr, ast.expr] | None:
    """Return ``(target, callee)`` when ``node`` is ``target = callee(...)``.

    ``a = b = callee(...)`` gives the object two names, and is None.
    """
    if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
        return None
    return (node.targets[0], node.value.func) if len(node.targets) == 1 else None


def _field_binding(node: ast.AST, builder: Method, owner: str) -> _Bound | None:
    """Return ``(f, callee)`` when ``node`` is ``self.f = callee(...)``.

    ``self`` is the instance ``builder``, a constructor, runs on.
    """
    target, callee = _built_into(node) or (None, None)
    if callee is None or not isinstance(target, ast.Attribute):
        return None
    return (target.attr, callee) if _owns(builder, owner, target.value) else None


def _annotated(node: ast.stmt) -> _Bound | None:
    """Return ``(f, annotation)`` when ``node`` is the declaration ``f: annotation``."""
    if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
        return None
    return node.target.id, node.annotation


class ClassUses:
    """Record the uses of every name in a tree, by kind.

    A use is on the spot when the name is called and a method of the result is
    called once and nothing else is done with it: ``Name(...).method(...)``, or
    ``x = Name(...)`` where the one later mention of ``x`` in that function is
    ``x.method(...)``, outside any loop, comprehension or nested function. The
    object does not outlive the call. A name bound at module level, in a class
    body, or declared ``global`` or ``nonlocal`` is within reach of other code,
    so a binding to one is another use. Every other mention of the name (a kept
    instance, an annotation, an argument, a base class) is another use, except
    three mentions of a class's own name inside its own body, which keep no
    instance (``_keeps_nothing``). A use is kept when a constructor of another
    class builds the name into a field that the class calls once (``_kept``):
    it is on the spot when that class is itself only built and called on the
    spot through the method that makes the call, and another use otherwise.
    A class one of whose methods stores, passes or returns its own instance
    (``handed_out``) has another use: the instance can outlive the call.
    Names are
    bare, so two classes of one name share their uses: a mention of either
    keeps both from reading as used only on the spot. The mentions of a name
    in the base list of a class are counted too (``is_only_a_base``).
    """

    _SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef)

    _spot: dict[str, set[str]]
    _kept: dict[str, list[_Kept]]
    _other: Counter[str]
    _inherited: Counter[str]

    def __new__(cls, modules: Iterable[Module]) -> Self:
        """Record the uses in ``modules``, the modules of one scan."""
        self = super().__new__(cls)
        self._spot = {}
        self._kept = {}
        self._other = Counter()
        self._inherited = Counter()
        for module in modules:
            self._read(module.tree)
            self._other.update(handed_out(module.tree))
        return self

    def sole_method(self, name: str, spots: Mapping[str, str]) -> str:
        """Return the one use every mention of ``name`` builds it for, once.

        ``method(...)`` for a call and ``name`` for a read of an attribute.

        ``spots`` maps each class known to be only built and called on the
        spot to the method its users call. A use kept in a field of such a
        class, called from that method, is on the spot. Empty when ``name``
        has another use, or its uses call different methods.
        """
        kept = self._kept.get(name, [])
        if self._other[name] or any(spots.get(k) != via for k, via, _ in kept):
            return ""
        uses = self._spot.get(name, set()).union(f"{m}(...)" for _, _, m in kept)
        return min(uses) if len(uses) == 1 else ""

    def is_only_a_base(self, name: str) -> bool:
        """Return whether the tree names ``name`` only as a base of a class.

        Nothing builds it, holds it or passes it on, so nothing can hold a
        subclass as a ``name``. The mentions of a class's own name in its own
        body that keep nothing are no use.
        """
        built = self._spot.get(name) or self._kept.get(name)
        return not built and self._other[name] == self._inherited[name]

    def keepers(self, name: str) -> list[str]:
        """Return the classes that keep ``name`` in a field they call once."""
        return sorted({keeper for keeper, _, _ in self._kept.get(name, [])})

    def _read(self, tree: ast.Module) -> None:
        nodes = list(ast.walk(tree))
        built = self._built_uses(nodes)
        own = self._own(nodes)
        kept = _kept_uses(nodes)
        self._inherited.update(self._base_names(nodes))
        for node in filter(self._name, nodes):
            name = self._name(node)
            if id(node) in built:
                self._spot.setdefault(name, set()).add(built[id(node)])
            elif id(node) in kept:
                self._kept.setdefault(name, []).append(kept[id(node)])
            elif id(node) not in own:
                self._other[name] += 1

    @classmethod
    def _base_names(cls, nodes: list[ast.AST]) -> list[str]:
        """Return each name in the base list of a class among ``nodes``."""
        bases = [b for c in of_kind(nodes, ast.ClassDef) for b in c.bases]
        named = [cls._name(n) for b in bases for n in ast.walk(b)]
        return list(filter(None, named))

    @classmethod
    def _built_uses(cls, nodes: list[ast.AST]) -> dict[int, str]:
        """Return each callee among ``nodes`` built on the spot, with its method."""
        built = dict(filter(None, map(cls._read_built, nodes)))
        built.update(filter(None, map(cls._built, nodes)))
        for scope in nodes:
            if isinstance(scope, cls._SCOPES):
                built.update(cls._bound_once(scope))
        return built

    @staticmethod
    def _own(nodes: list[ast.AST]) -> set[int]:
        """Return the mentions that keep nothing, for each class of a unique name."""
        classes = of_kind(nodes, ast.ClassDef)
        names = Counter(n.name for n in classes)
        own: set[int] = set()
        return own.union(*(_keeps_nothing(c) for c in classes if names[c.name] == 1))

    @staticmethod
    def _built(node: ast.AST) -> tuple[int, str] | None:
        """Return the callee and use of ``callee(...).method(...)``."""
        func = getattr(node, "func", None) if isinstance(node, ast.Call) else None
        inner = (
            getattr(func, "value", None) if isinstance(func, ast.Attribute) else None
        )
        if not isinstance(func, ast.Attribute) or not isinstance(inner, ast.Call):
            return None
        return id(inner.func), f"{func.attr}(...)"

    @staticmethod
    def _read_built(node: ast.AST) -> tuple[int, str] | None:
        """Return the callee and attribute of ``callee(...).name``.

        The attribute of a call is read here too; ``_built`` names that use.
        """
        inner = (
            getattr(node, "value", None) if isinstance(node, ast.Attribute) else None
        )
        if not isinstance(node, ast.Attribute) or not isinstance(inner, ast.Call):
            return None
        return id(inner.func), node.attr

    @classmethod
    def _bound_once(cls, scope: ast.AST) -> dict[int, str]:
        """Return the callees of ``x = callee(...)`` whose ``x`` is called once.

        ``scope`` is a function. ``x`` qualifies when it is a local of
        ``scope`` that ``scope`` mentions once more, as the receiver of a
        method call that runs once per run of ``scope``. Each callee maps to
        that method's name.
        """
        straight = _straight(scope)
        once = cls._called_once(scope, straight)
        shared = _shared(scope)
        bound = filter(None, map(cls._binding, straight))
        return {id(callee): once[x] for x, callee in bound if x in once.keys() - shared}

    @classmethod
    def _calls(cls, straight: list[ast.AST]) -> list[tuple[str, str]]:
        """Return ``(x, "method(...)")`` for each ``x.method(...)`` in ``straight``."""
        calls = filter(all, map(cls._receiver, straight))
        return [(x, f"{m}(...)") for x, m in calls]

    @classmethod
    def _called_once(cls, scope: ast.AST, straight: list[ast.AST]) -> dict[str, str]:
        """Return each name ``scope`` mentions twice and uses once, with the use.

        The use is ``method(...)`` for a call on the name and ``attr`` for a
        read of one of its attributes.
        """
        names = [n.id for n in of_kind(ast.walk(scope), ast.Name)]
        uses = [*cls._calls(straight), *_attribute_reads(straight)]
        used = Counter(x for x, _ in uses)
        mentions = Counter(names)
        return {x: use for x, use in uses if (used[x], mentions[x]) == (1, 2)}

    @staticmethod
    def _receiver(node: ast.AST) -> tuple[str, str]:
        """Return ``(x, method)`` when ``node`` is the call ``x.method(...)``."""
        func = _called(node)
        if func is None or not isinstance(func.value, ast.Name):
            return "", ""
        return func.value.id, func.attr

    @staticmethod
    def _binding(node: ast.AST) -> _Bound | None:
        """Return ``(x, callee)`` when ``node`` is ``x = callee(...)``."""
        target, callee = _built_into(node) or (None, None)
        if callee is None or not isinstance(target, ast.Name):
            return None
        return target.id, callee

    @staticmethod
    def _name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        return node.attr if isinstance(node, ast.Attribute) else ""
