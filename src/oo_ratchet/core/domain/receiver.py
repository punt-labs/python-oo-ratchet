"""Which names of a method are its instance, and which nodes they reach."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from .allocation import Allocations
from .astnames import Method
from .namescope import NameScope

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["MethodScope"]

type _Function = Method | ast.Lambda

# Class methods without the decorator.
_IMPLICIT_CLASSMETHODS = frozenset({"__init_subclass__", "__class_getitem__"})


class MethodScope:
    """The names one method knows its instance by.

    The instance is the first parameter, or the first name unpacked from
    ``*args`` when there is none. ``__new__``, a class method and a static
    method are given no instance: there it is each local they assign a new
    one, a local named ``self`` that they assign and a ``self`` they are handed.

    A lambda stands for a method when it becomes one (``Receivers``).
    """

    _method: _Function
    _scope: NameScope
    _owner: str

    def __new__(cls, method: _Function, owner: str) -> Self:
        """Read the names of ``method`` of the class named ``owner``."""
        self = super().__new__(cls)
        self._method = method
        self._scope = NameScope(method)
        self._owner = owner
        return self

    @property
    def instance_names(self) -> frozenset[str]:
        """Return the names the method knows its instance by."""
        if self._name == "__new__":
            return self._built() or frozenset({"self"})
        if self.is_factory:
            return self._built()
        first = self._first_parameter()
        return self._unpacked() if first is None else frozenset({first})

    @property
    def class_parameter(self) -> str | None:
        """Return the parameter that is the class, if the method has one."""
        if self._name != "__new__" and not self._is_class_method():
            return None
        return self._first_parameter()

    @property
    def stored_new(self) -> list[ast.expr]:
        """Return what a constructor binds a new instance to."""
        if self._name != "__new__" and not self.is_factory:
            return []
        return list(self._allocated())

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

    @property
    def is_factory(self) -> bool:
        """Return whether the method is a class or static method."""
        return self._is_class_method() or self._is_decorated("staticmethod")

    def _unpacked(self) -> frozenset[str]:
        """Return the first name taken out of ``*args``."""
        rest = self._method.args.vararg
        if rest is None or isinstance(self._method, ast.Lambda):
            return frozenset()
        found: set[str] = set()
        for node in self._scope.own_nodes():
            match node:
                case (
                    ast.Assign(
                        targets=[ast.Tuple(elts=[ast.Name(id=name), *_])],
                        value=ast.Name(id=source),
                    )
                    | ast.Assign(
                        targets=[ast.Name(id=name)],
                        value=ast.Subscript(
                            value=ast.Name(id=source), slice=ast.Constant(value=0)
                        ),
                    )
                ) if source == rest.arg:
                    found.add(name)
                case _:
                    pass
        return frozenset(found)

    def _allocated(self) -> Iterator[ast.expr]:
        method = self._method
        if isinstance(method, ast.Lambda):
            return iter(())
        classes = {self._owner}
        bound: set[str | None] = {self._owner}
        if not self._is_decorated("staticmethod"):
            classes.add(self._first_parameter() or self._owner)
            nodes = list(ast.walk(method))
            bound.update(map(NameScope.bound, nodes))
            bound.update(n.arg for n in nodes if isinstance(n, ast.arg))
        own = frozenset(map(id, self._scope.own_nodes()))
        return Allocations(frozenset(classes), frozenset(bound)).targets(method, own)

    def _first_parameter(self) -> str | None:
        args = self._method.args.posonlyargs + self._method.args.args
        return args[0].arg if args else None

    def _built(self) -> frozenset[str]:
        """Return the names of a constructor that hold the instance it builds.

        An instance built only in a nested factory counts when the method
        assigns that name too. A ``self`` the constructor is handed or assigns
        is the instance however it was made.
        """
        found = {"self"}
        found.update(n.id for n in self._allocated() if isinstance(n, ast.Name))
        found = set(filter(self._assigns, found))
        args = self._method.args
        # A static method is given no class: each of its parameters was handed it.
        given = int(not self._is_decorated("staticmethod"))
        handed = (args.posonlyargs + args.args)[given:] + args.kwonlyargs
        if any(p.arg == "self" for p in handed):
            found.add("self")
        return frozenset(found)

    def _assigns(self, name: str) -> bool:
        """Return whether the method's own scope assigns name."""
        nodes = self._scope.body_nodes(name)
        return any(NameScope.bound(node) == name for node in nodes)
