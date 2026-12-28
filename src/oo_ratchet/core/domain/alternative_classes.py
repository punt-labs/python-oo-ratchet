"""Shortlist pairs of classes that may do one job under different method names."""

from __future__ import annotations

import ast
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import chain, combinations, islice
from typing import Self

from .astnames import Method, is_classvar, is_property, is_setter
from .declaration import Declaration
from .modules import Module, ModuleIndex
from .project_types import ProjectTypes
from .scopes import module_nodes
from .smell_candidate import (
    EXCERPT_LINES,
    LINE_CHARS,
    Candidate,
    Skip,
    Smell,
    skip_none,
)
from .type_reference import unions

MOST_PAIRS = 5
"""The most pairs one request asks about: each shows two class outlines."""

# The field of each node that holds an annotation.
_ANNOTATION_FIELDS: dict[type[ast.AST], str] = {
    ast.arg: "annotation",
    ast.FunctionDef: "returns",
    ast.AsyncFunctionDef: "returns",
    ast.AnnAssign: "annotation",
    ast.TypeAlias: "value",
}

type _Key = tuple[str, str]
type _Pair = tuple[_Key, _Key]


@dataclass(frozen=True, slots=True)
class _ClassInterface:
    """A project class with everything it inherits from, ``lineage`` first itself."""

    lineage: tuple[Declaration, ...]

    @property
    def declaration(self) -> Declaration:
        """Return the class itself."""
        return self.lineage[0]

    @property
    def key(self) -> tuple[str, str]:
        """Return the module key and the class name."""
        return self.declaration.key

    @property
    def functions(self) -> list[Method]:
        """Return the public methods, inherited ones too, properties left out."""
        return [f for f in _nearest(self.lineage) if _is_public_call(f)]

    @property
    def methods(self) -> frozenset[str]:
        """Return the names of the public methods."""
        return frozenset(f.name for f in self.functions)

    @property
    def field_types(self) -> tuple[str, ...]:
        """Return the annotations of the class's own instance fields, sorted."""
        return tuple(
            sorted(
                ast.unparse(item.annotation)
                for item in self.declaration.node.body
                if isinstance(item, ast.AnnAssign) and not is_classvar(item.annotation)
            )
        )

    def outline(self) -> list[str]:
        """Return the class as its fields and method signatures."""
        module, line = self.declaration.module, self.declaration.node.lineno
        fields = [f"    field: {kind}" for kind in self.field_types]
        signatures = [
            f"    def {f.name}({ast.unparse(f.args)})  # {_summary(f)}"
            for f in self.functions
        ]
        head = f"class {self.declaration.symbol}  # {module.key}:{line}"
        return [text[:LINE_CHARS] for text in (head, *fields, *signatures)]

    def differs_from(self, other: _ClassInterface) -> bool:
        """Return whether each has a method the other lacks and neither inherits."""
        ours, theirs = self.methods, other.methods
        kin = self.key in {d.key for d in other.lineage}
        kin = kin or other.key in {d.key for d in self.lineage}
        return bool(ours - theirs) and bool(theirs - ours) and not kin

    def paired_with(self, other: _ClassInterface, uses: int) -> Candidate:
        """Return the shortlist entry for this class and ``other``.

        The two outlines share the excerpt's lines; a short one leaves the other
        more.
        """
        first, second = self.outline(), other.outline()
        room = EXCERPT_LINES - min(len(second), EXCERPT_LINES // 2)
        shown = first[:room]
        shown += second[: EXCERPT_LINES - len(shown)]
        return Candidate(
            Smell.ALTERNATIVE_CLASSES,
            self.declaration.module.path,
            self.declaration.node.lineno,
            f"{self.declaration.symbol} / {other.declaration.symbol}",
            f"used in the same position {uses} time(s)",
            "\n".join(shown),
        )


class _Classes:
    """The project classes an alternative could be among: no errors, no interfaces."""

    _by_key: dict[_Key, _ClassInterface]
    _types: ProjectTypes
    _index: ModuleIndex

    def __new__(cls, index: ModuleIndex) -> Self:
        self = super().__new__(cls)
        self._index = index
        declarations = _top_classes(index)
        self._types = ProjectTypes(index, declarations)
        self._by_key = {
            d.key: _ClassInterface(lineage)
            for d in declarations
            if (lineage := self._types.lineage(d))
            and not _is_set_apart(d.module, d.symbol)
        }
        return self

    @property
    def index(self) -> ModuleIndex:
        """Return the modules the classes come from."""
        return self._index

    def get(self, key: _Key) -> _ClassInterface | None:
        """Return the class named by ``key``, if it can be an alternative."""
        return self._by_key.get(key)

    def named(self, module: Module, node: ast.expr | None) -> _Key | None:
        """Return the key of the class that ``node`` names in ``module``."""
        found = self._types.resolve(module, node)
        return found.key if found and found.key in self._by_key else None

    def built(self, module: Module, node: ast.AST | None) -> list[_Key]:
        """Return the classes ``node`` constructs, both arms of a conditional."""
        if isinstance(node, ast.IfExp):
            return [*self.built(module, node.body), *self.built(module, node.orelse)]
        if not isinstance(node, ast.Call):
            return []
        key = self.named(module, node.func)
        return [key] if key else []


def alternative_classes(
    index: ModuleIndex, skip: Skip = skip_none
) -> tuple[Candidate, ...]:
    """Return at most ``MOST_PAIRS`` class pairs to judge, most used first.

    A pair is picked when one caller takes either class in the same position: a
    union annotation, or one function that returns or names either. Each must
    have a public method the other lacks, and neither may name the other as a
    base. A pair ``skip`` accepts is left out before the cap.
    """
    ranked = sorted(_ranked(_Classes(index)), key=lambda entry: entry[:3])
    wanted = (entry[3] for entry in ranked if not skip(entry[3]))
    return tuple(islice(wanted, MOST_PAIRS))


def _ranked(classes: _Classes) -> Iterator[tuple[int, int, _Pair, Candidate]]:
    """Yield each pair that differs, with what orders it: uses, then unlikeness."""
    for pair, uses in Counter(_positions(classes)).items():
        first, second = classes.get(pair[0]), classes.get(pair[1])
        if first and second and first.differs_from(second):
            unlike = -len(first.methods ^ second.methods)
            yield -uses, unlike, pair, first.paired_with(second, uses)


def _top_classes(index: ModuleIndex) -> list[Declaration]:
    """Return every class defined at the top of a module."""
    return [
        Declaration(module, node, node.name, "class")
        for module in index.modules()
        for node in module.tree.body
        if isinstance(node, ast.ClassDef)
    ]


def _is_set_apart(module: Module, name: str) -> bool:
    shape = module.classes[name]
    return shape.is_error or shape.is_abstract


def _pairs(keys: list[_Key]) -> Iterator[_Pair]:
    return iter(combinations(sorted(set(keys)), 2))


def _positions(classes: _Classes) -> Iterator[_Pair]:
    """Yield a pair each time one position takes either class."""
    for module in classes.index.modules():
        for node in ast.walk(module.tree):
            taken = chain(
                _annotated(classes, module, node), _chosen(classes, module, node)
            )
            for keys in taken:
                yield from _pairs(keys)


def _annotated(
    classes: _Classes, module: Module, node: ast.AST
) -> Iterator[list[_Key]]:
    """Yield the classes each union in ``node``'s annotation accepts."""
    for annotation in _annotations(node):
        for members in unions(annotation):
            yield [key for part in members if (key := classes.named(module, part))]


def _chosen(classes: _Classes, module: Module, node: ast.AST) -> Iterator[list[_Key]]:
    """Yield the classes a function returns, and those it binds to each name."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return
    slots: defaultdict[str, list[_Key]] = defaultdict(list)
    for inner in module_nodes(ast.Module(node.body, [])):
        for slot, value in _filled(inner):
            slots[slot] += classes.built(module, value)
    yield from slots.values()


def _filled(node: ast.AST) -> list[tuple[str, ast.expr | None]]:
    """Return the places ``node`` puts a value in, each with that value."""
    if isinstance(node, ast.Return):
        return [("return", node.value)]
    if isinstance(node, ast.Assign):
        return [(ast.unparse(target), node.value) for target in node.targets]
    return []


def _annotations(node: ast.AST) -> list[ast.expr]:
    """Return the annotations ``node`` holds."""
    field = _ANNOTATION_FIELDS.get(type(node))
    found: ast.expr | None = getattr(node, field) if field else None
    return [found] if found else []


def _nearest(lineage: Sequence[Declaration]) -> list[Method]:
    """Return each method of the lineage once, the nearest definition of each."""
    named: dict[str, Method] = {}
    for owner in lineage:
        for item in owner.node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                named.setdefault(item.name, item)
    return list(named.values())


def _is_public_call(method: Method) -> bool:
    """Return whether callers call ``method``: public, and no property."""
    private = method.name.startswith("_")
    return not (private or is_property(method) or is_setter(method))


def _summary(method: Method) -> str:
    """Return the first line of the docstring, else the empty string."""
    return (ast.get_docstring(method) or "").split("\n")[0]
