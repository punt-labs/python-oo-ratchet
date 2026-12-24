"""How a tree uses each class name: built and called on the spot, or otherwise."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from oo_ratchet.core.domain.astnames import Method
    from oo_ratchet.core.domain.modules import Module

__all__ = ["ClassUses"]


_CONSTRUCTORS = ("__new__", "__init__")
_TYPE_CHECKS = ("isinstance", "issubclass")
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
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
    defs = [n for n in node.body if isinstance(n, _FUNCTIONS)]
    return [n.returns for n in defs if n.name in _CONSTRUCTORS]


def _owners(node: ast.ClassDef, inside: list[ast.AST]) -> list[ast.expr]:
    """Return the owner of each attribute that is not a builder of ``node``."""
    builders = _builders(node)
    reads = [n for n in inside if isinstance(n, ast.Attribute)]
    return [n.value for n in reads if n.attr not in builders]


def _builders(node: ast.ClassDef) -> set[str]:
    """Return the methods of ``node`` decorated with anything but ``@staticmethod``."""
    defs = [n for n in node.body if isinstance(n, _FUNCTIONS)]
    return {n.name for n in defs if _decorators(n) - {"staticmethod"}}


def _decorators(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return the decorators of ``node`` as written."""
    return set(map(ast.unparse, node.decorator_list))


def _type_checked(inside: list[ast.AST]) -> list[ast.expr]:
    """Return the arguments of each ``isinstance`` and ``issubclass`` call."""
    calls = [n for n in inside if isinstance(n, ast.Call)]
    checks = [n for n in calls if ast.unparse(n.func) in _TYPE_CHECKS]
    return [a for n in checks for a in n.args]


def _straight(scope: ast.AST) -> Iterator[ast.AST]:
    """Yield the nodes of ``scope`` that run once per run of it.

    Nothing inside a loop, a comprehension or a nested function is yielded.
    """
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, _REPEATS):
            stack.extend(ast.iter_child_nodes(node))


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
    defs = [n for n in holder.body if isinstance(n, _FUNCTIONS)]
    touched = _touched(holder)
    calls = _field_calls([n for n in defs if n.name not in _CONSTRUCTORS], touched)
    for field, callee in _bindings(holder, defs):
        once = (touched[field, ast.Store], touched[field, ast.Load]) == (1, 1)
        if callee is not None and once and field in calls:
            yield callee, (holder.name, *calls[field])


def _kept_uses(nodes: list[ast.AST]) -> dict[int, _Kept]:
    """Return the use of each callee a class among ``nodes`` keeps in a field."""
    classes = [n for n in nodes if isinstance(n, ast.ClassDef)]
    return {id(callee): use for c in classes for callee, use in _kept(c)}


def _touched(holder: ast.ClassDef) -> Counter[tuple[str, type]]:
    """Count the stores and loads of each attribute name in ``holder``."""
    named = [n for n in ast.walk(holder) if isinstance(n, ast.Attribute)]
    return Counter((n.attr, type(n.ctx)) for n in named)


def _bindings(
    holder: ast.ClassDef, defs: list[Method]
) -> list[tuple[str, ast.expr | None]]:
    """Return each field of ``holder`` with what it is built from or annotated as.

    The constructors among ``defs``, the methods of ``holder``, give the
    ``self.f = callee(...)`` bindings; the class body gives the annotations.
    """
    builders = [n for n in defs if n.name in _CONSTRUCTORS]
    bound = [_field_binding(n, b) for b in builders for n in _straight(b)]
    return [*bound, *_noted(holder, bound)]


def _noted(
    holder: ast.ClassDef, bound: list[tuple[str, ast.expr | None]]
) -> list[tuple[str, ast.expr | None]]:
    """Return each annotation of ``holder`` that names what its field is built from.

    ``bound`` holds the ``(f, callee)`` bindings of the constructors. A field
    built from something else keeps no instance of the class it is annotated as.
    """
    built = [(f, ast.unparse(c)) for f, c in bound if c is not None]
    notes = [(f, a) for f, a in map(_annotated, holder.body) if a is not None]
    return [(f, a) for f, a in notes if (f, ast.unparse(a)) in built]


def _field_calls(
    methods: list[Method], touched: Counter[tuple[str, type]]
) -> dict[str, tuple[str, str]]:
    """Return each field a method calls once per run, with the caller and the callee.

    ``self.f.method(...)`` gives ``{"f": (<root of the method it is in>,
    "method")}``. ``touched`` counts the stores and loads of each attribute
    name in the class.
    """
    calls = _own_calls(methods)
    names = {m.name for m in methods}
    helpers = [(m, f) for m, f in calls if isinstance(f.value, ast.Name)]
    callers = {f.attr: m for m, f in helpers if f.attr in names}
    return {
        f.value.attr: (_root(m, callers, touched), f.attr)
        for m, f in calls
        if isinstance(f.value, ast.Attribute)
    }


def _own_calls(methods: list[Method]) -> list[tuple[str, ast.Attribute]]:
    """Return the calls each method makes once per run on its own instance.

    ``self.method(...)`` and ``self.f.method(...)`` each give the name of the
    method that makes the call and the ``x.method`` called. A call on another
    object, or on a field of one, is left out.
    """
    calls = [(m, f) for m in methods for f in map(_called, _straight(m)) if f]
    return [(m.name, f) for m, f in calls if _owns(m, _receiver(f))]


def _receiver(func: ast.Attribute) -> ast.expr:
    """Return ``x`` of ``x.method`` and of ``x.f.method``."""
    owner = func.value
    return owner.value if isinstance(owner, ast.Attribute) else owner


def _owns(method: Method, node: ast.expr) -> bool:
    """Return whether ``node`` names the instance ``method`` runs on.

    The first parameter; in ``__new__``, any name that is not a parameter,
    which is the instance it builds.
    """
    if not isinstance(node, ast.Name):
        return False
    spec = method.args
    params = [a.arg for a in (*spec.posonlyargs, *spec.args, *spec.kwonlyargs)]
    if method.name == "__new__":
        return node.id not in params
    return node.id in params[:1]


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


def _field_binding(node: ast.AST, builder: Method) -> tuple[str, ast.expr | None]:
    """Return ``(f, callee)`` when ``node`` is ``self.f = callee(...)``.

    ``self`` is the instance ``builder``, a constructor, runs on.
    """
    if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
        return "", None
    target = node.targets[0]
    if len(node.targets) != 1 or not isinstance(target, ast.Attribute):
        return "", None
    if not _owns(builder, target.value):
        return "", None
    return target.attr, node.value.func


def _annotated(node: ast.stmt) -> tuple[str, ast.expr | None]:
    """Return ``(f, annotation)`` when ``node`` is the declaration ``f: annotation``."""
    if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
        return "", None
    return node.target.id, node.annotation


class ClassUses:
    """Record the uses of every name in a tree, by kind.

    A use is on the spot when the name is called and a method of the result is
    called once and nothing else is done with it: ``Name(...).method(...)``, or
    ``x = Name(...)`` where the one later mention of ``x`` in that function is
    ``x.method(...)``, outside any loop, comprehension or nested function. The
    object does not outlive the call. Every other mention of the name (a kept
    instance, an annotation, an argument, a base class) is another use, except
    three mentions of a class's own name inside its own body, which keep no
    instance (``_keeps_nothing``). A use is kept when a constructor of another
    class builds the name into a field that the class calls once (``_kept``):
    it is on the spot when that class is itself only built and called on the
    spot through the method that makes the call, and another use otherwise.
    Names are
    bare, so two classes of one name share their uses: a mention of either
    keeps both from reading as used only on the spot.
    """

    _SCOPES = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)

    _spot: dict[str, set[str]]
    _kept: dict[str, list[_Kept]]
    _other: Counter[str]

    def __new__(cls, modules: Iterable[Module]) -> Self:
        """Record the uses in ``modules``, the modules of one scan."""
        self = super().__new__(cls)
        self._spot = {}
        self._kept = {}
        self._other = Counter()
        for module in modules:
            self._read(module.tree)
        return self

    def sole_method(self, name: str, spots: Mapping[str, str]) -> str:
        """Return the one method every use of ``name`` builds it to call once.

        ``spots`` maps each class known to be only built and called on the
        spot to the method its users call. A use kept in a field of such a
        class, called from that method, is on the spot. Empty when ``name``
        has another use, or its uses call different methods.
        """
        kept = self._kept.get(name, [])
        if self._other[name] or any(spots.get(k) != via for k, via, _ in kept):
            return ""
        methods = self._spot.get(name, set()).union(m for _, _, m in kept)
        return min(methods) if len(methods) == 1 else ""

    def keepers(self, name: str) -> list[str]:
        """Return the classes that keep ``name`` in a field they call once."""
        return sorted({keeper for keeper, _, _ in self._kept.get(name, [])})

    def _read(self, tree: ast.Module) -> None:
        nodes = list(ast.walk(tree))
        built = self._built_uses(nodes)
        own = self._own(nodes)
        kept = _kept_uses(nodes)
        for node in nodes:
            name = self._name(node)
            if id(node) in built:
                self._spot.setdefault(name, set()).add(built[id(node)])
            elif name and id(node) in kept:
                self._kept.setdefault(name, []).append(kept[id(node)])
            elif name and id(node) not in own:
                self._other[name] += 1

    @classmethod
    def _built_uses(cls, nodes: list[ast.AST]) -> dict[int, str]:
        """Return each callee among ``nodes`` built on the spot, with its method."""
        built = dict(filter(None, map(cls._built, nodes)))
        for scope in nodes:
            if isinstance(scope, cls._SCOPES):
                built.update(cls._bound_once(scope))
        return built

    @staticmethod
    def _own(nodes: list[ast.AST]) -> set[int]:
        """Return the mentions that keep nothing, for each class of a unique name."""
        classes = [n for n in nodes if isinstance(n, ast.ClassDef)]
        names = Counter(n.name for n in classes)
        own: set[int] = set()
        return own.union(*(_keeps_nothing(c) for c in classes if names[c.name] == 1))

    @staticmethod
    def _built(node: ast.AST) -> tuple[int, str] | None:
        """Return the callee and method of ``callee(...).method(...)``."""
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            return None
        inner = node.func.value
        return (id(inner.func), node.func.attr) if isinstance(inner, ast.Call) else None

    @classmethod
    def _bound_once(cls, scope: ast.AST) -> dict[int, str]:
        """Return the callees of ``x = callee(...)`` whose ``x`` is called once.

        ``x`` qualifies when ``scope`` mentions it once more, as the receiver
        of a method call that runs once per run of ``scope``. Each callee maps
        to that method's name.
        """
        straight = list(_straight(scope))
        once = cls._called_once(scope, straight)
        bound = map(cls._binding, straight)
        return {id(callee): once[x] for x, callee in bound if x in once}

    @classmethod
    def _called_once(cls, scope: ast.AST, straight: list[ast.AST]) -> dict[str, str]:
        """Return each name ``scope`` mentions twice and calls once, with the method."""
        names = [n.id for n in ast.walk(scope) if isinstance(n, ast.Name)]
        calls = list(filter(all, map(cls._receiver, straight)))
        called = Counter(x for x, _ in calls)
        mentions = Counter(names)
        return {x: m for x, m in calls if (called[x], mentions[x]) == (1, 2)}

    @staticmethod
    def _receiver(node: ast.AST) -> tuple[str, str]:
        """Return ``(x, method)`` when ``node`` is the call ``x.method(...)``."""
        func = node.func if isinstance(node, ast.Call) else None
        if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
            return "", ""
        return func.value.id, func.attr

    @staticmethod
    def _binding(node: ast.AST) -> tuple[str, ast.expr | None]:
        """Return ``(x, callee)`` when ``node`` is ``x = callee(...)``."""
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            return "", None
        target = node.targets[0]
        if len(node.targets) != 1 or not isinstance(target, ast.Name):
            return "", None
        return target.id, node.value.func

    @staticmethod
    def _name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        return node.attr if isinstance(node, ast.Attribute) else ""
