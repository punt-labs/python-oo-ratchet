"""Shortlist pairs of classes that may do one job under different method names."""

from __future__ import annotations

import ast
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import combinations, islice
from typing import Self

from .astnames import Method, is_classvar, is_property, is_setter
from .declaration import Declaration
from .modules import Module, ModuleIndex
from .project_types import ProjectTypes
from .smell_candidate import Candidate, Skip, Smell, Span, skip_none

MOST_PAIRS = 5
"""The most pairs one request asks about: each shows two class outlines."""
_LEAST_FIELDS = 2

type _Key = tuple[str, str]
type _Pair = tuple[_Key, _Key]


@dataclass(frozen=True, slots=True)
class _Class:
    """A project class with its public method names and its field types."""

    declaration: Declaration
    node: ast.ClassDef

    @property
    def key(self) -> _Key:
        """Return the module key and the class name."""
        return self.declaration.key

    @property
    def functions(self) -> list[Method]:
        """Return the public methods, properties left out."""
        return [
            item
            for item in self.node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            and not item.name.startswith("_")
            and not (is_property(item) or is_setter(item))
        ]

    @property
    def methods(self) -> frozenset[str]:
        """Return the names of the public methods."""
        return frozenset(f.name for f in self.functions)

    @property
    def field_types(self) -> tuple[str, ...]:
        """Return the annotations of the public instance fields, sorted."""
        return tuple(
            sorted(
                ast.unparse(item.annotation)
                for item in self.node.body
                if isinstance(item, ast.AnnAssign)
                and isinstance(item.target, ast.Name)
                and not item.target.id.startswith("_")
                and not is_classvar(item.annotation)
            )
        )

    def outline(self) -> str:
        """Return the class as its fields and method signatures."""
        module = self.declaration.module
        fields = [f"    field: {kind}" for kind in self.field_types]
        signatures = [
            f"    def {f.name}({ast.unparse(f.args)})  # {_summary(f)}"
            for f in self.functions
        ]
        head = f"class {self.node.name}  # {module.key}:{self.node.lineno}"
        lines = [head, *fields, *signatures]
        return Span(1, len(lines)).excerpt(lines)

    def differs_from(self, other: _Class) -> bool:
        """Return whether each has a method the other lacks and neither is a base."""
        ours, theirs = self.methods, other.methods
        bases = {ast.unparse(b) for c in (self, other) for b in c.node.bases}
        related = bases & {self.node.name, other.node.name}
        return bool(ours - theirs) and bool(theirs - ours) and not related

    def paired_with(self, other: _Class, evidence: _Evidence) -> Candidate:
        """Return the shortlist entry for this class and ``other``."""
        return Candidate(
            Smell.ALTERNATIVE_CLASSES,
            self.declaration.module.path,
            self.node.lineno,
            f"{self.node.name} / {other.node.name}",
            evidence.hint,
            f"{self.outline()}\n{other.outline()}",
        )


@dataclass(frozen=True, slots=True)
class _Evidence:
    """Why a pair was picked: positions that take either, and alike fields."""

    uses: int
    shaped: bool

    @property
    def hint(self) -> str:
        """Return the evidence as words."""
        used = f"used in the same position {self.uses} time(s)"
        return " and ".join(
            [used] * bool(self.uses) + ["the same public field types"] * self.shaped
        )

    @property
    def rank(self) -> tuple[int, int]:
        """Return a key that sorts both kinds first, then the most positions."""
        return -(bool(self.uses) + self.shaped), -self.uses


class _Classes:
    """The project classes an alternative could be among: no errors, no interfaces."""

    _by_key: dict[_Key, _Class]
    _types: ProjectTypes
    _index: ModuleIndex

    def __new__(cls, index: ModuleIndex) -> Self:
        self = super().__new__(cls)
        self._index = index
        found = [
            (module, node)
            for module in index.modules()
            for node in module.tree.body
            if isinstance(node, ast.ClassDef)
        ]
        declarations = [Declaration(m, n, n.name, "class") for m, n in found]
        self._types = ProjectTypes(index, declarations)
        self._by_key = {
            d.key: _Class(d, node)
            for d, (module, node) in zip(declarations, found, strict=True)
            if not _is_set_apart(module, node)
        }
        return self

    @property
    def index(self) -> ModuleIndex:
        """Return the modules the classes come from."""
        return self._index

    def all(self) -> list[_Class]:
        """Return the classes in the order of their module and name."""
        return [self._by_key[k] for k in sorted(self._by_key)]

    def get(self, key: _Key) -> _Class | None:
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
    """Return at most ``MOST_PAIRS`` class pairs to judge, most evidence first.

    A pair is evidence when one caller takes either class in the same position
    (a union annotation, or one function that returns or names either), or when
    both classes have the same two or more public field types. Each must have a
    public method the other lacks, and neither may name the other as a base. A
    pair ``skip`` accepts is left out before the cap.
    """
    classes = _Classes(index)
    positions = Counter(_positions(classes))
    shaped = set(_same_shapes(classes))
    ranked: list[tuple[tuple[int, int], int, _Pair, Candidate]] = []
    for pair in positions.keys() | shaped:
        first, second = classes.get(pair[0]), classes.get(pair[1])
        if first and second and first.differs_from(second):
            evidence = _Evidence(positions[pair], pair in shaped)
            unlike = -len(first.methods ^ second.methods)
            found = first.paired_with(second, evidence)
            ranked.append((evidence.rank, unlike, pair, found))
    ranked.sort(key=lambda entry: entry[:3])
    wanted = (entry[3] for entry in ranked if not skip(entry[3]))
    return tuple(islice(wanted, MOST_PAIRS))


def _summary(method: Method) -> str:
    """Return the first line of the docstring, else the empty string."""
    return (ast.get_docstring(method) or "").split("\n")[0]


def _is_set_apart(module: Module, node: ast.ClassDef) -> bool:
    shape = module.classes[node.name]
    return shape.is_error or shape.is_abstract


def _pairs(keys: list[_Key]) -> Iterator[_Pair]:
    return iter(combinations(sorted(set(keys)), 2))


def _same_shapes(classes: _Classes) -> Iterator[_Pair]:
    shapes: defaultdict[tuple[str, ...], list[_Key]] = defaultdict(list)
    for found in classes.all():
        if len(found.field_types) >= _LEAST_FIELDS:
            shapes[found.field_types].append(found.key)
    for keys in shapes.values():
        yield from _pairs(keys)


def _positions(classes: _Classes) -> Iterator[_Pair]:
    """Yield a pair each time one position takes either class."""
    for module in classes.index.modules():
        for node in ast.walk(module.tree):
            for union in _unions(node):
                yield from _united(classes, module, union)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield from _chosen(classes, module, node)


def _united(classes: _Classes, module: Module, union: ast.expr) -> Iterator[_Pair]:
    """Yield the pairs a ``A | B`` annotation accepts."""
    named = [classes.named(module, part) for part in _arms(union)]
    yield from _pairs([key for key in named if key])


def _chosen(classes: _Classes, module: Module, function: Method) -> Iterator[_Pair]:
    """Yield the pairs one function returns, or binds to one name."""
    slots: defaultdict[str, list[_Key]] = defaultdict(list)
    for node in ast.walk(function):
        if isinstance(node, ast.Return):
            slots["return"] += classes.built(module, node.value)
        elif isinstance(node, ast.Assign):
            built = classes.built(module, node.value)
            for target in node.targets:
                slots[ast.unparse(target)] += built
    for keys in slots.values():
        yield from _pairs(keys)


def _unions(node: ast.AST) -> list[ast.expr]:
    """Return the annotations ``node`` holds."""
    found: list[ast.expr | None] = []
    if isinstance(node, ast.arg):
        found = [node.annotation]
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        found = [node.returns]
    elif isinstance(node, ast.AnnAssign):
        found = [node.annotation]
    elif isinstance(node, ast.TypeAlias):
        found = [node.value]
    return [f for f in found if f is not None]


def _arms(annotation: ast.expr) -> list[ast.expr]:
    """Return the members of a ``A | B`` union, else the annotation itself."""
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        return [*_arms(annotation.left), *_arms(annotation.right)]
    return [annotation]
