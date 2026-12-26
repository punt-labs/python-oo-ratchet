"""Decide whether a class, or its instances, carry data of their own."""

from __future__ import annotations

import ast
from typing import Self

from .astnames import Method, is_classvar, slot_elements, slot_values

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
    ``setattr``/``object.__setattr__`` call on it. A nested function or lambda
    writes the instance too, unless it takes a parameter of the receiver's
    name; a nested class body never does. A value kept on the class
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
        receiver = cls._receiver(method)
        if receiver is None:
            return False
        return any(cls._is_write(n, receiver) for n in cls._own_nodes(method, receiver))

    @classmethod
    def _receiver(cls, method: Method) -> str | None:
        if method.name == "__new__":
            return cls._allocated(method)
        if any(
            isinstance(d, ast.Name) and d.id in {"staticmethod", "classmethod"}
            for d in method.decorator_list
        ):
            return None
        args = method.args.posonlyargs + method.args.args
        return args[0].arg if args else None

    @classmethod
    def _own_nodes(cls, method: Method, receiver: str) -> list[ast.AST]:
        """Return the method's nodes wherever ``receiver`` is still the instance."""
        out: list[ast.AST] = []
        stack: list[ast.AST] = list(method.body)
        while stack:
            node = stack.pop()
            if not cls._hides_instance(node, receiver):
                out.append(node)
                stack.extend(ast.iter_child_nodes(node))
        return out

    @staticmethod
    def _hides_instance(node: ast.AST, receiver: str) -> bool:
        """Return whether ``node`` opens a scope that is not about the instance.

        A nested class body does, and so does a nested function or lambda with
        its own parameter named ``receiver``. Any other one closes over it.
        """
        if isinstance(node, ast.ClassDef):
            return True
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return False
        a = node.args
        params = (*a.posonlyargs, *a.args, a.vararg, *a.kwonlyargs, a.kwarg)
        return any(p is not None and p.arg == receiver for p in params)

    @staticmethod
    def _allocated(method: Method) -> str:
        """Return the local a ``__new__`` binds to ``....__new__(cls)``."""
        for node in ast.walk(method):
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "__new__"
                and isinstance(node.targets[0], ast.Name)
            ):
                return node.targets[0].id
        return "self"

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
    owners = {name, *_class_parameter(method)}
    return any(
        any(_writes_class(node, owner) for owner in owners) for node in ast.walk(method)
    )


def _class_parameter(method: Method) -> list[str]:
    """Return the parameter of ``method`` that is the class, if it has one."""
    if method.name != "__new__" and not _is_classmethod(method):
        return []
    args = method.args.posonlyargs + method.args.args
    return [arg.arg for arg in args[:1]]


def _is_classmethod(method: Method) -> bool:
    return any(_named(d, "classmethod") for d in method.decorator_list)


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
