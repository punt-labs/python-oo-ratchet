"""Decide whether a class, or its instances, carry data of their own."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from .astnames import Method, is_classvar, slot_elements, slot_values

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

# The calls that change the list, set or dict they are made on.
_MUTATORS = frozenset(
    {
        "append",
        "add",
        "update",
        "pop",
        "clear",
        "setdefault",
        "extend",
        "remove",
        "discard",
        "insert",
    }
)


class StateProbe:
    """Look for state in a class body and its methods.

    State is a non-``ClassVar`` annotated field in the class body, a non-empty
    ``__slots__``, or any write to an attribute of the instance: ``self.x =`` or
    ``self.__dict__[k] =`` in a method, the local a ``__new__`` constructor
    binds to ``super().__new__(cls)``, or a
    ``setattr``/``object.__setattr__`` call on it. A nested scope writes the
    instance too, as far as ``_MethodScope`` follows the receiver into it. A value
    kept on the class
    is state too when one of the class's own methods changes it
    (``_changes_class``). Class-level constants that are only read are shared
    configuration, not state.
    """

    _found: bool

    def __new__(cls, node: ast.ClassDef, methods: tuple[Method, ...]) -> Self:
        """Probe the class ``node`` and its ``methods`` for instance state."""
        self = super().__new__(cls)
        self._found = (
            cls._declares_field(node)
            or cls.declares_slots(node)
            or cls.writes_any(methods)
            or any(_changes_class(m, node.name) for m in methods)
        )
        return self

    @property
    def found(self) -> bool:
        """Return whether the class holds state, on its instances or itself."""
        return self._found

    @classmethod
    def declares_slots(cls, node: ast.ClassDef) -> bool:
        """Return whether the class body declares a non-empty ``__slots__``."""
        return any(cls._names_a_slot(value) for value in slot_values(node))

    @classmethod
    def writes_any(cls, methods: tuple[Method, ...]) -> bool:
        """Return whether any of ``methods`` writes an instance attribute."""
        return any(cls._writes_instance(m) for m in methods)

    @staticmethod
    def _declares_field(node: ast.ClassDef) -> bool:
        return any(
            isinstance(item, ast.AnnAssign) and not is_classvar(item.annotation)
            for item in node.body
        )

    @staticmethod
    def _names_a_slot(value: ast.expr) -> bool:
        if isinstance(value, ast.Constant):
            return value.value != ""
        return bool(slot_elements(value))

    @classmethod
    def _writes_instance(cls, method: Method) -> bool:
        scope = _MethodScope(method)
        receiver = scope.receiver
        if receiver is None:
            return False
        return any(cls._is_write(n, receiver) for n in scope.body_nodes(receiver))

    @classmethod
    def _is_write(cls, node: ast.AST, receiver: str) -> bool:
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            return any(cls.targets_attribute(t, receiver) for t in targets)
        if isinstance(node, ast.Call):
            return cls._is_setattr(node, receiver)
        return False

    @staticmethod
    def targets_attribute(target: ast.expr, receiver: str) -> bool:
        """Return whether ``target`` is an attribute of ``receiver``, or inside one.

        A tuple or list target counts when one of its elements does, and a
        subscript counts when what it indexes does.
        """
        if isinstance(target, (ast.Tuple, ast.List)):
            return any(StateProbe.targets_attribute(t, receiver) for t in target.elts)
        if isinstance(target, ast.Subscript):
            return StateProbe.targets_attribute(target.value, receiver)
        return isinstance(target, ast.Attribute) and StateProbe._is_name(
            target.value, receiver
        )

    @classmethod
    def _is_setattr(cls, node: ast.Call, receiver: str) -> bool:
        func = node.func
        passes_receiver = any(cls._is_name(a, receiver) for a in node.args[:1])
        if isinstance(func, ast.Name):
            return func.id == "setattr" and passes_receiver
        if isinstance(func, ast.Attribute) and func.attr == "__setattr__":
            return passes_receiver or cls._bound_to(func.value, receiver)
        return False

    @classmethod
    def _bound_to(cls, owner: ast.expr, receiver: str) -> bool:
        """Return whether ``owner.__setattr__`` is bound to the instance."""
        if isinstance(owner, ast.Call):
            return cls._is_name(owner.func, "super")
        return cls._is_name(owner, receiver)

    @staticmethod
    def _is_name(node: ast.expr, name: str) -> bool:
        return isinstance(node, ast.Name) and node.id == name


def _changes_class(method: Method, name: str) -> bool:
    """Return whether ``method`` changes a value kept on the class ``name``.

    The class is reached as ``name`` or as the first parameter of a class
    method or of ``__new__``. A change is an assignment, augmented assignment
    or ``del`` of one of its attributes, a store into a subscript of one
    (``cls.x[k] = v``), a ``setattr`` on the class, or one of the ``_MUTATORS``
    calls on one of its attributes (``cls.x.append(v)``). Reading an attribute
    is no change.
    """
    scope = _MethodScope(method)
    return any(
        _writes_class(node, owner)
        for owner in {name, scope.class_parameter or name}
        for node in scope.nodes(owner)
    )


def _named(node: ast.expr, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _writes_class(node: ast.AST, owner: str) -> bool:
    """Return whether ``node`` changes an attribute of the class named ``owner``."""
    if isinstance(node, ast.Call):
        return _sets_attribute(node, owner) or _calls_mutator(node.func, owner)
    return any(StateProbe.targets_attribute(t, owner) for t in _targets(node))


def _targets(node: ast.AST) -> list[ast.expr]:
    """Return what an assignment or ``del`` statement stores into or removes."""
    if isinstance(node, (ast.Assign, ast.Delete)):
        return node.targets
    if isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        return [node.target]
    return []


def _sets_attribute(call: ast.Call, owner: str) -> bool:
    """Return whether ``call`` is ``setattr(owner, ...)``."""
    return _named(call.func, "setattr") and any(
        _named(arg, owner) for arg in call.args[:1]
    )


def _calls_mutator(func: ast.expr, owner: str) -> bool:
    """Return whether ``func`` is a mutator of an attribute: ``owner.x.append``."""
    return (
        isinstance(func, ast.Attribute)
        and func.attr in _MUTATORS
        and StateProbe.targets_attribute(func.value, owner)
    )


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


class _MethodScope:
    """The names of one method and their reach into the scopes nested in it.

    A nested function or lambda that binds a name itself, and everything inside
    its body, is out of that name's reach. It binds the name by taking a
    parameter of that name, unless the parameter defaults to the name itself
    (``self=self``), or by assigning it without declaring it ``nonlocal``. A
    class body closes over the method's locals, so it is within reach.
    """

    _method: Method

    def __new__(cls, method: Method) -> Self:
        """Read the names of ``method``."""
        self = super().__new__(cls)
        self._method = method
        return self

    @property
    def receiver(self) -> str | None:
        """Return the name of the instance, if the method has one."""
        if self._method.name == "__new__":
            return self._allocated()
        if self._is_decorated("staticmethod") or self._is_decorated("classmethod"):
            return None
        return self._first_parameter()

    @property
    def class_parameter(self) -> str | None:
        """Return the parameter that is the class, if the method has one."""
        if self._method.name != "__new__" and not self._is_decorated("classmethod"):
            return None
        return self._first_parameter()

    def body_nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the body where ``name`` keeps its meaning."""
        return self._reach(name, self._method.body)

    def nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the whole method where ``name`` keeps its meaning."""
        return self._reach(name, ast.iter_child_nodes(self._method))

    def _is_decorated(self, decorator: str) -> bool:
        return any(
            isinstance(d, ast.Name) and d.id == decorator
            for d in self._method.decorator_list
        )

    def _first_parameter(self) -> str | None:
        args = self._method.args.posonlyargs + self._method.args.args
        return args[0].arg if args else None

    def _allocated(self) -> str:
        """Return the local a ``__new__`` binds to ``....__new__(cls)``.

        The method's own allocation comes first. One made only in a nested
        factory names the instance when the method assigns that name too.
        """
        names = [
            name
            for node in ast.walk(self._method)
            if (name := self._allocation(node)) is not None
        ]
        return next(filter(self._assigns, names), "self")

    def _assigns(self, name: str) -> bool:
        """Return whether the method's own scope assigns name."""
        return any(self._bound(node) == name for node in self.body_nodes(name))

    @staticmethod
    def _allocation(node: ast.AST) -> str | None:
        """Return the local ``node`` assigns a ``....__new__(...)`` call to."""
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and node.value.func.attr == "__new__"
            and isinstance(node.targets[0], ast.Name)
        ):
            return node.targets[0].id
        return None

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
