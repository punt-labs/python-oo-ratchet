"""Whether a class is an interface that behavior cannot move onto."""

from __future__ import annotations

import ast
from typing import Self

from .modules import Module
from .protocol_imports import ProtocolImports
from .type_reference import type_name


class _AbcImports(ProtocolImports):
    """The same import matching, for ``abc.ABC`` instead of ``Protocol``."""

    _MARKERS = frozenset({"ABC"})
    _MODULES = frozenset({"abc"})


class _AbstractImports(ProtocolImports):
    """The same import matching, for the ``abc`` abstract-method decorators."""

    _MARKERS = frozenset(
        {"abstractmethod", "abstractproperty", "abstractclassmethod",
         "abstractstaticmethod"}
    )  # fmt: skip
    _MODULES = frozenset({"abc"})


class InterfaceClass:
    """A ``typing.Protocol`` class, or an ABC that declares an abstract method.

    Bases are resolved through the module's imports: a ``Protocol`` imported
    from ``asyncio`` or Twisted is a concrete callback base, and an ABC with no
    ``@abstractmethod`` is instantiable, so neither takes this shape.
    """

    _module: Module
    _node: ast.ClassDef

    def __new__(cls, module: Module, node: ast.ClassDef) -> Self:
        """Wrap the class ``node`` of ``module``."""
        self = super().__new__(cls)
        self._module = module
        self._node = node
        return self

    @property
    def found(self) -> bool:
        """Return whether the class declares an interface."""
        return self._resolves(ProtocolImports) or (
            self._declares_abstract() and self._resolves(_AbcImports)
        )

    def _resolves(self, markers: type[ProtocolImports]) -> bool:
        names = markers(self._module).names()
        return any(
            type_name(b.value if isinstance(b, ast.Subscript) else b) in names
            for b in self._node.bases
        )

    def _declares_abstract(self) -> bool:
        names = _AbstractImports(self._module).names()
        return any(
            type_name(d.func if isinstance(d, ast.Call) else d) in names
            for n in self._node.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            for d in n.decorator_list
        )
