"""What one class definition holds: state, methods, accessors, abstractness."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, ClassVar, Self

from .astnames import Method, is_property, is_setter, name_of, slot_names
from .state import StateProbe

if TYPE_CHECKING:
    from collections.abc import Iterable


class _ValueWrapper:
    """Decide whether a class is an immutable wrapper around plain data.

    That means non-empty ``__slots__``, every field annotated in the body with
    builtin data types only (``dict[str, object]``, ``str``, ``int | None``),
    and fields written only by ``__new__``/``__init__``. ``JsonObject`` is
    one; a class holding a ``Path``, a client or any other collaborator is
    not, since importing it couples the caller to that behavior.
    """

    _DATA_TYPES: ClassVar[frozenset[str]] = frozenset(
        {
            "str", "int", "float", "bool", "bytes", "complex", "object", "None",
            "dict", "list", "tuple", "set", "frozenset", "Mapping", "Sequence",
            "Literal", "Optional", "Union", "Final", "Any",
        }
    )  # fmt: skip
    _CONSTRUCTORS: ClassVar[frozenset[str]] = frozenset({"__new__", "__init__"})

    _found: bool

    def __new__(cls, node: ast.ClassDef, methods: tuple[Method, ...]) -> Self:
        """Decide whether the class ``node`` with ``methods`` wraps plain data."""
        self = super().__new__(cls)
        mutators = tuple(m for m in methods if m.name not in cls._CONSTRUCTORS)
        self._found = (
            StateProbe.declares_slots(node)
            and cls._plain_fields(node)
            and not StateProbe.writes_any(mutators)
        )
        return self

    @property
    def found(self) -> bool:
        """Return whether the class is a plain-data value wrapper."""
        return self._found

    @classmethod
    def _plain_fields(cls, node: ast.ClassDef) -> bool:
        fields = cls._annotations(node)
        slots = slot_names(node)
        if not slots or not slots <= fields.keys():
            return False
        return all(cls._names(a) <= cls._DATA_TYPES for a in fields.values())

    @staticmethod
    def _annotations(node: ast.ClassDef) -> dict[str, ast.expr]:
        return {
            item.target.id: item.annotation
            for item in node.body
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
        }

    @classmethod
    def _names(cls, node: ast.expr) -> set[str]:
        """Return the type names in an annotation, quoted parts included."""
        leaf = cls._leaf_names(node)
        if leaf is not None:
            return leaf
        names: set[str] = set()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                names |= cls._names(child)
        return names

    @classmethod
    def _leaf_names(cls, node: ast.expr) -> set[str] | None:
        if isinstance(node, ast.Constant):
            return cls._constant_names(node.value)
        if isinstance(node, ast.Name):
            return {node.id}
        if isinstance(node, ast.Attribute):
            return {node.attr}
        literal = isinstance(node, ast.Subscript) and cls._names(node.value) == {
            "Literal"
        }
        return {"Literal"} if literal else None

    @classmethod
    def _constant_names(cls, value: object) -> set[str]:
        if value is None:
            return {"None"}
        if not isinstance(value, str):
            return set()
        try:
            return cls._names(ast.parse(value, mode="eval").body)
        except SyntaxError:
            return {value}


class ClassShape:
    """Classify a ``ClassDef`` for the design rules.

    A class is *exempt* when it is a value or type declaration (exception,
    enum, dataclass, ``NamedTuple``, ``TypedDict``, pydantic model, or a
    value object defining ``__eq__``/``__hash__``), *abstract*
    when it is a ``Protocol``/``ABC`` or declares an ``@abstractmethod``, and a
    *subclass* when it names any base besides ``object``/``Generic``.
    """

    _VALUE_BASES: ClassVar[frozenset[str]] = frozenset(
        {
            "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "ReprEnum",
            "NamedTuple", "TypedDict", "BaseModel",
        }
    )  # fmt: skip
    _VALUE_DECORATORS: ClassVar[frozenset[str]] = frozenset(
        {"dataclass", "define", "frozen", "attrs", "dataclass_transform"}
    )
    _VALUE_METHODS: ClassVar[frozenset[str]] = frozenset({"__eq__", "__hash__"})
    _ABSTRACT_BASES: ClassVar[frozenset[str]] = frozenset({"Protocol", "ABC"})
    _NEUTRAL_BASES: ClassVar[frozenset[str]] = frozenset({"object", "Generic"})
    _ERROR_SUFFIXES: ClassVar[tuple[str, ...]] = ("Error", "Exception", "Warning")

    _node: ast.ClassDef
    _bases: tuple[str, ...]
    _methods: tuple[Method, ...]

    def __new__(cls, node: ast.ClassDef) -> Self:
        """Wrap the class ``node``, keeping its bases and its methods."""
        self = super().__new__(cls)
        self._node = node
        self._bases = tuple(
            name for name in map(name_of, node.bases) if name is not None
        )
        self._methods = tuple(
            item
            for item in node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        )
        return self

    @property
    def name(self) -> str:
        """Return the class name."""
        return self._node.name

    @property
    def line(self) -> int:
        """Return the line the class is defined on."""
        return self._node.lineno

    @property
    def is_exempt(self) -> bool:
        """Return whether the class is a value/type shape the rules skip."""
        decorators = {name_of(d) for d in self._node.decorator_list}
        return bool(
            self.is_error
            or decorators & self._VALUE_DECORATORS
            or self._VALUE_BASES.intersection(self._bases)
            or self._VALUE_METHODS.intersection(self.method_names())
        )

    @property
    def is_error(self) -> bool:
        """Return whether the class is an exception or a warning."""
        return any(b.endswith(self._ERROR_SUFFIXES) for b in self._bases)

    @property
    def is_plain_value(self) -> bool:
        """Return whether the class is a value or type shape and no exception."""
        return self.is_exempt and not self.is_error

    @property
    def is_value_wrapper(self) -> bool:
        """Return whether the class is a slotted wrapper around plain data."""
        return _ValueWrapper(self._node, self._methods).found

    @property
    def is_abstract(self) -> bool:
        """Return whether the class declares an interface."""
        return any(b in self._ABSTRACT_BASES for b in self._bases) or any(
            name_of(d) == "abstractmethod"
            for m in self._methods
            for d in m.decorator_list
        )

    @property
    def is_subclass(self) -> bool:
        """Return whether the class inherits from anything but ``object``."""
        return any(b not in self._NEUTRAL_BASES for b in self._bases)

    @property
    def has_state(self) -> bool:
        """Return whether any instance of the class carries its own data."""
        return StateProbe(self._node, self._methods).found

    @property
    def has_meaning(self) -> bool:
        """Return whether the class is an interface, or a type of its own data."""
        is_value = self.is_exempt and (self.has_state or self.is_subclass)
        return self.is_abstract or is_value

    def is_one_of_several(self, interfaces: Iterable[frozenset[str]]) -> bool:
        """Return whether the class is an interface or can stand in for one.

        ``interfaces`` holds the method names of each interface of the tree.
        """
        methods = set(self.method_names())
        inherits = self.is_subclass and not self.is_plain_value
        implements = any(names <= methods for names in interfaces)
        return self.is_abstract or inherits or implements

    def method_names(self) -> list[str]:
        """Return the names of every method the class body defines."""
        return [m.name for m in self._methods]

    def public_methods(self) -> list[str]:
        """Return public method names (``__call__`` counts; properties do not)."""
        return [
            m.name
            for m in self._methods
            if (not m.name.startswith("_") or m.name == "__call__")
            and not is_property(m)
        ]

    def namespace_methods(self) -> list[str]:
        """Return the public methods of a stateless class with no base, else none."""
        if not self._methods or self.is_subclass or self.has_state:
            return []
        return self.public_methods()

    def accessors(self) -> list[str]:
        """Return public properties and ``get_*`` methods that only read a field."""
        return [
            m.name
            for m in self._methods
            if not m.name.startswith("_")
            and (is_property(m) or m.name.startswith("get_"))
            and self._only_returns_field(m)
        ]

    def public_members(self) -> int:
        """Return how many public methods and properties the class exposes."""
        return sum(
            1 for m in self._methods if not m.name.startswith("_") and not is_setter(m)
        )

    @staticmethod
    def _only_returns_field(method: Method) -> bool:
        body = [
            s
            for s in method.body
            if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
        ]
        if len(body) != 1 or not isinstance(body[0], ast.Return):
            return False
        value = body[0].value
        return (
            isinstance(value, ast.Attribute)
            and isinstance(value.value, ast.Name)
            and value.value.id == "self"
        )
