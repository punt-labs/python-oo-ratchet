"""Which names of a method are its instance, and which nodes they reach."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from .astnames import Method

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

__all__ = ["MethodScope", "Receivers"]

type _Function = Method | ast.Lambda

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_NAMED = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.ExceptHandler,
    ast.MatchAs,
    ast.MatchStar,
)
# Class methods without the decorator.
_IMPLICIT_CLASSMETHODS = frozenset({"__init_subclass__", "__class_getitem__"})


class MethodScope:
    """The names of one method and their reach into the scopes nested in it.

    The instance is the first parameter. ``__new__`` and a class method have no
    instance to be given: there it is each local they assign a new one, by
    ``....__new__(...)`` or by calling the class, and a local named ``self``
    that they assign. A static method has none.

    A nested function or lambda that binds a name itself, and everything inside
    its body, is out of that name's reach. It binds the name by taking a
    parameter of that name, unless the parameter defaults to the name itself
    (``self=self``), or by assigning it without declaring it ``nonlocal``. A
    class body closes over the method's locals, so it is within reach.

    A lambda stands for a method when a class body binds one.
    """

    _method: _Function

    def __new__(cls, method: _Function) -> Self:
        """Read the names of ``method``."""
        self = super().__new__(cls)
        self._method = method
        return self

    @property
    def instance_names(self) -> frozenset[str]:
        """Return the names the method knows its instance by."""
        if self._name == "__new__":
            return self._built() or frozenset({"self"})
        if self._is_decorated("staticmethod"):
            return frozenset()
        if self._is_class_method():
            return self._built()
        return frozenset({self._first_parameter()} - {None})

    @property
    def class_parameter(self) -> str | None:
        """Return the parameter that is the class, if the method has one."""
        if self._name != "__new__" and not self._is_class_method():
            return None
        return self._first_parameter()

    def body_nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the body where ``name`` keeps its meaning."""
        return self._reach(name, self._body(self._method))

    def nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the whole method where ``name`` keeps its meaning."""
        return self._reach(name, ast.iter_child_nodes(self._method))

    @property
    def _name(self) -> str:
        return "" if isinstance(self._method, ast.Lambda) else self._method.name

    def _is_class_method(self) -> bool:
        return self._name in _IMPLICIT_CLASSMETHODS or self._is_decorated("classmethod")

    def _is_decorated(self, decorator: str) -> bool:
        if isinstance(self._method, ast.Lambda):
            return False
        return any(
            isinstance(d, ast.Name) and d.id == decorator
            for d in self._method.decorator_list
        )

    def _first_parameter(self) -> str | None:
        args = self._method.args.posonlyargs + self._method.args.args
        return args[0].arg if args else None

    def _built(self) -> frozenset[str]:
        """Return the names of a constructor that hold the instance it builds.

        An instance built only in a nested factory counts when the method
        assigns that name too. A ``self`` the constructor is handed or assigns
        is the instance however it was made.
        """
        own = frozenset(map(id, self._own_nodes(self._method)))
        allocated = {
            name
            for node in ast.walk(self._method)
            for name in self._allocated(node, own=id(node) in own)
        }
        found = set(filter(self._assigns, {*allocated, "self"}))
        parameters = self._method.args.args[1:] + self._method.args.kwonlyargs
        if any(p.arg == "self" for p in parameters):
            found.add("self")
        return frozenset(found)

    def _assigns(self, name: str) -> bool:
        """Return whether the method's own scope assigns name."""
        return any(self._bound(node) == name for node in self.body_nodes(name))

    def _allocated(self, node: ast.AST, *, own: bool) -> list[str]:
        """Return the names ``node`` assigns a new instance to."""
        if not isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            return []
        if not any(self._builds(v, own=own) for v in self._values(node.value)):
            return []
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        return [t.id for t in targets if isinstance(t, ast.Name)]

    def _builds(self, value: ast.expr, *, own: bool) -> bool:
        """Return whether ``value`` is a new instance of the class.

        ``cls(...)``, or a ``__new__`` call. In the method's ``own`` scope, a
        ``__new__`` call on a name the method does not bind builds some other
        class. A nested factory's call is taken as it stands.
        """
        match value:
            case ast.Call(func=ast.Name(id=name)):
                return name == self._first_parameter()
            case ast.Call(func=ast.Attribute(attr="__new__"), args=[ast.Name() as of, *_]):
                return not own or of.id in self._bound_names()
            case ast.Call(func=ast.Attribute(attr="__new__")):
                return True
            case _:
                return False

    def _bound_names(self) -> set[str | None]:
        """Return the parameters and locals of the method."""
        parameters = {n.arg for n in ast.walk(self._method.args) if isinstance(n, ast.arg)}
        return parameters | {self._bound(n) for n in ast.walk(self._method)}

    @classmethod
    def _values(cls, value: ast.expr | None) -> list[ast.expr]:
        """Return what ``value`` may be: a branch, a cast or a binding opened."""
        match value:
            case ast.IfExp(body=body, orelse=orelse):
                return [*cls._values(body), *cls._values(orelse)]
            case ast.BoolOp(values=values):
                return [found for part in values for found in cls._values(part)]
            case ast.NamedExpr(value=inner) | ast.Call(
                func=ast.Name(id="cast"), args=[_, inner]
            ):
                return cls._values(inner)
            case None:
                return []
            case _:
                return [value]

    @classmethod
    def _reach(cls, name: str, roots: Iterable[ast.AST]) -> Iterator[ast.AST]:
        stack = list(roots)
        while stack:
            node = stack.pop()
            if isinstance(node, _FUNCTIONS) and cls._is_bound_by(node, name):
                # Decorators, defaults and annotations run outside the body.
                body = cls._body(node)
                stack.extend(c for c in ast.iter_child_nodes(node) if c not in body)
            else:
                yield node
                stack.extend(ast.iter_child_nodes(node))

    @classmethod
    def _is_bound_by(cls, function: _Function, name: str) -> bool:
        return cls._is_parameter(function.args, name) or cls._is_assigned(
            function, name
        )

    @classmethod
    def _is_parameter(cls, args: ast.arguments, name: str) -> bool:
        """Return whether a parameter takes ``name`` over from the method."""
        positional = args.posonlyargs + args.args
        parameters = [*positional, *args.kwonlyargs, args.vararg, args.kwarg]
        unset = [None] * (len(positional) - len(args.defaults))
        defaults = [*unset, *args.defaults, *args.kw_defaults, None, None]
        return any(
            p is not None
            and p.arg == name
            and not (isinstance(default, ast.Name) and default.id == name)
            for p, default in zip(parameters, defaults, strict=True)
        )

    @classmethod
    def _is_assigned(cls, function: _Function, name: str) -> bool:
        """Return whether the function's own body makes ``name`` its local."""
        own = list(cls._own_nodes(function))
        if any(isinstance(n, ast.Nonlocal) and name in n.names for n in own):
            return False
        return any(cls._bound(n) == name for n in own)

    @classmethod
    def _own_nodes(cls, function: _Function) -> Iterator[ast.AST]:
        """Yield the nodes of the function's body that share its local names."""
        stack: list[ast.AST] = list(cls._body(function))
        while stack:
            node = stack.pop()
            yield node
            if isinstance(node, ast.comprehension):
                # The loop variable of a comprehension is its own.
                stack.extend((node.iter, *node.ifs))
            elif not isinstance(node, (*_FUNCTIONS, ast.ClassDef)):
                stack.extend(ast.iter_child_nodes(node))

    @staticmethod
    def _body(function: _Function) -> list[ast.stmt] | list[ast.expr]:
        if isinstance(function, ast.Lambda):
            return [function.body]
        return function.body

    @staticmethod
    def _bound(node: ast.AST) -> str | None:
        """Return the name ``node`` binds in its scope, if it binds one."""
        if isinstance(node, ast.Name):
            return None if isinstance(node.ctx, ast.Load) else node.id
        if isinstance(node, ast.alias):
            return node.asname or node.name.partition(".")[0]
        if isinstance(node, ast.MatchMapping):
            return node.rest
        # A ``def``, ``class``, ``except ... as`` or capture pattern.
        return node.name if isinstance(node, _NAMED) else None


class Receivers:
    """Which expressions of some methods are the instance they run on."""

    _names: frozenset[int]
    _reached: frozenset[int]

    def __new__(cls, methods: Iterable[_Function]) -> Self:
        """Follow the instance through each of ``methods``."""
        self = super().__new__(cls)
        names: set[int] = set()
        reached: set[int] = set()
        for method in methods:
            scope = MethodScope(method)
            for name in scope.instance_names:
                for node in scope.body_nodes(name):
                    reached.add(id(node))
                    if isinstance(node, ast.Name) and node.id == name:
                        names.add(id(node))
        self._names = frozenset(names)
        self._reached = frozenset(reached)
        return self

    @classmethod
    def of_class(cls, node: ast.ClassDef) -> Self:
        """Follow the instance through every method of ``node``.

        A method may sit under any statement of the class body, and a lambda
        bound there is one too. A nested class's methods are its own.
        """
        methods: list[_Function] = []
        stack: list[ast.AST] = list(node.body)
        while stack:
            item = stack.pop()
            if isinstance(item, _FUNCTIONS):
                methods.append(item)
            elif not isinstance(item, ast.ClassDef):
                stack.extend(ast.iter_child_nodes(item))
        return cls(methods)

    def __contains__(self, node: object) -> bool:
        """Return whether the expression ``node`` is the instance."""
        return id(node) in self._names

    def reaches(self, node: ast.AST) -> bool:
        """Return whether ``node`` runs where a method has its instance."""
        return id(node) in self._reached

    def field(self, node: ast.AST) -> str:
        """Return X when ``node`` is ``X`` of the instance, else ""."""
        if isinstance(node, ast.Attribute) and node.value in self:
            return node.attr
        return ""
