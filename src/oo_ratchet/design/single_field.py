"""Whether a class is one field and no behaviour."""

from __future__ import annotations

import ast
from itertools import filterfalse

from oo_ratchet.core.domain.astnames import Method, name_of

from .syntax_nodes import functions_in, of_kind, says_nothing

__all__ = ["single_field"]

_CONSTRUCTORS = ("__init__", "__new__")
_BEHAVIOUR = frozenset({"order", "unsafe_hash"})
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def single_field(node: ast.ClassDef) -> str:
    """Return the one field of the class ``node``, or "" when it holds more.

    The class has no base, no keyword and no type parameter. It is a
    dataclass with one annotated field (``_declared``), or its first method
    is a constructor that only stores one parameter (``_stored``). Beside the
    field it may have a docstring and one property that only returns the
    field. Any other method, a second field or a constant is more.
    """
    if any((node.bases, node.keywords, node.type_params)):
        return ""
    body = list(filterfalse(says_nothing, node.body))
    data = [stmt for stmt in body if not isinstance(stmt, _FUNCTIONS)]
    if node.decorator_list:
        return _declared(node.decorator_list, data, functions_in(body))
    return _stored(data, functions_in(body))


def _declared(
    marks: list[ast.expr], data: list[ast.stmt], methods: list[Method]
) -> str:
    """Return the one field a dataclass declares, or "" when it is more.

    ``marks`` are the decorators: ``@dataclass`` alone, with any argument but
    one that adds behaviour. ``data`` are the statements of the class besides
    ``methods``: one annotated name.
    """
    fields = of_kind(data, ast.AnnAssign)
    counts = (len(marks), len(data), len(fields))
    if counts != (1, 1, 1) or not _is_plain(marks[0]):
        return ""
    name = _name(fields[0])
    return name if _only_read(methods, name) else ""


def _name(field: ast.AnnAssign) -> str:
    """Return the name ``field`` declares, or "" when it is no plain field.

    A plain field has no value or a constant one, and is not a ``ClassVar``.
    """
    fixed = field.value is None or isinstance(field.value, ast.Constant)
    classwide = "ClassVar" in ast.unparse(field.annotation)
    return ast.unparse(field.target) if fixed and not classwide else ""


def _is_plain(mark: ast.expr) -> bool:
    """Return whether ``mark`` is ``dataclass`` and asks for no behaviour.

    ``order=True`` and ``unsafe_hash=True`` ask for some; ``frozen=True`` does
    not.
    """
    given: list[ast.keyword] = getattr(mark, "keywords", [])
    asked = [
        k for k in given if k.arg in _BEHAVIOUR and ast.unparse(k.value) != "False"
    ]
    return name_of(mark) == "dataclass" and not asked


def _stored(data: list[ast.stmt], methods: list[Method]) -> str:
    """Return the one field a constructor stores, or "" when the class is more.

    The first of ``methods`` is the constructor; a property may follow.
    ``data`` may declare the field (``_value: int``) and ``__slots__``.
    """
    field = _kept(methods[0]) if methods else ""
    declares = (f"{field}: ", "__slots__ = ")
    noted = all(text.startswith(declares) for text in map(ast.unparse, data))
    return field if noted and _only_read(methods[1:], field) else ""


def _only_read(methods: list[Method], field: str) -> bool:
    """Return whether ``methods`` are at most one property that returns ``field``."""
    return len(methods) <= 1 and all(_reads(m, field) for m in methods)


def _reads(method: Method, field: str) -> bool:
    """Return whether ``method`` is a property that only returns ``self.field``."""
    marks = list(map(ast.unparse, method.decorator_list))
    body = list(map(ast.unparse, filterfalse(says_nothing, method.body)))
    receiver = "".join(_names(method.args)[:1])
    return marks == ["property"] and body == [f"return {receiver}.{field}"]


def _kept(builder: Method) -> str:
    """Return the field ``builder`` stores its one parameter in, unchanged.

    "" when ``builder`` is no constructor, and when it does anything else: a
    check, a conversion, a second store, or a default that is computed.
    """
    names = _names(builder.args)
    receiver, body = _work(builder, "".join(names[:1]))
    fields = _targets(body)
    stores = [f"{receiver}.{field} = {name}" for field in fields for name in names[1:]]
    same = list(map(_plain, body)) == stores
    return "".join(fields) if same and _takes_one(builder) else ""


def _names(args: ast.arguments) -> list[str]:
    """Return the parameters of ``args`` that have a name of their own, in order."""
    return [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]


def _takes_one(builder: Method) -> bool:
    """Return whether ``builder`` is a constructor of one plain parameter.

    Beside its receiver. A default is a constant; there is no ``*args``,
    ``**kwargs`` or decorator.
    """
    args = builder.args
    defaults = filter(None, [*args.defaults, *args.kw_defaults])
    fixed = all(isinstance(default, ast.Constant) for default in defaults)
    extras = any((args.vararg, args.kwarg, builder.decorator_list))
    named = builder.name in _CONSTRUCTORS and len(_names(args)) == 2
    return named and fixed and not extras


def _work(builder: Method, first: str) -> tuple[str, list[ast.stmt]]:
    """Return the object ``builder`` fills and the statements that fill it.

    ``__init__`` fills its first parameter, ``first``. ``__new__`` fills the
    name it gives ``super().__new__(cls)`` and returns; any other ``__new__``
    gives no statements.
    """
    body = list(filterfalse(says_nothing, builder.body))
    if builder.name == "__init__":
        return first, body
    made = "".join(_made(stmt, first) for stmt in body[:1])
    closed = list(map(ast.unparse, body[-1:])) == [f"return {made}"]
    return (made, body[1:-1]) if closed else ("", [])


def _made(stmt: ast.stmt, cls: str) -> str:
    """Return the name ``stmt`` gives a new object of ``cls``, else ""."""
    name, _, call = ast.unparse(stmt).partition(" = ")
    makes = (f"super().__new__({cls})", f"object.__new__({cls})")
    return name if call in makes else ""


def _targets(body: list[ast.stmt]) -> list[str]:
    """Return the attribute ``body`` stores to when it is one store, else none."""
    assigns, noted = of_kind(body, ast.Assign), of_kind(body, ast.AnnAssign)
    stores: list[ast.Assign | ast.AnnAssign] = [*assigns, *noted]
    if len(body) != 1 or not stores:
        return []
    target = _target(stores[0])
    return [target.attr] if isinstance(target, ast.Attribute) else []


def _target(stmt: ast.Assign | ast.AnnAssign) -> ast.expr:
    """Return what ``stmt`` stores to; the first when it stores to several."""
    return stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target


def _plain(stmt: ast.stmt) -> str:
    """Return ``stmt`` as written, an annotated store without its annotation."""
    if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
        return f"{ast.unparse(stmt.target)} = {ast.unparse(stmt.value)}"
    return ast.unparse(stmt)
