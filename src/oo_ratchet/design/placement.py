"""Whether a function, or a whole module, could move into another module."""

from __future__ import annotations

import ast
import logging
from collections.abc import Callable
from typing import ClassVar, Self

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.modules import Module, ModuleIndex
from oo_ratchet.core.domain.project_types import ProjectTypes
from oo_ratchet.oo.metrics import complexity_excess, excess_per_span
from oo_ratchet.oo.thresholds import OO_METRICS

from .module_names import ModuleNames
from .move_imports import MoveImports, typing_only
from .name_bindings import has_symbols

_LOG = logging.getLogger(__name__)


def _walk(
    roots: list[ast.AST], skipped: Callable[[ast.AST], list[ast.AST]]
) -> list[ast.AST]:
    """Return the nodes under ``roots``, leaving out what ``skipped`` names per node."""
    found: list[ast.AST] = []
    stack = list(roots)
    while stack:
        node = stack.pop()
        found.append(node)
        left_out = {id(child) for child in skipped(node)}
        stack.extend(c for c in ast.iter_child_nodes(node) if id(c) not in left_out)
    return found


def _annotations(node: ast.AST) -> list[ast.AST]:
    """Return the annotation expressions ``node`` holds directly."""
    held = (getattr(node, name, None) for name in ("annotation", "returns"))
    return [expr for expr in held if isinstance(expr, ast.AST)]


def _run_time_names(function: ast.AST) -> list[ast.expr]:
    """Return the names ``function`` needs when it runs, annotations left out."""
    nodes = _walk([function], _annotations)
    return [n for n in nodes if isinstance(n, (ast.Name, ast.Attribute))]


def _names(node: ast.AST) -> list[ast.expr]:
    """Return every name under ``node``, annotations included."""
    return [n for n in ast.walk(node) if isinstance(n, (ast.Name, ast.Attribute))]


def _contents(module: Module) -> Declaration:
    """Return what ``module`` defines, without its imports, as one declaration."""
    kinds = (ast.Import, ast.ImportFrom)
    every = module.tree.body
    body = [n for n in every if not (isinstance(n, kinds) or typing_only(n))]
    whole = ast.ClassDef("contents", [], [], body or [ast.Pass()], [], [])
    return Declaration(module, whole, "", "module")


def _hint_nodes(module: Module) -> set[int]:
    """Return the ids of the nodes only a type checker reads."""
    blocks = [node for node in module.tree.body if typing_only(node)]
    return {id(part) for part in ast.walk(ast.Module(blocks, []))}


class Placement:
    """Decide a move by the imports it would add to the class's module."""

    _types: ProjectTypes
    _imports: LayerImports
    _named: dict[str, Module]
    _importers: dict[str, set[str]]
    """The keys of the modules that import each module, by its dotted name."""
    _layers: LayerConfig | None
    _moves: MoveImports
    _judged: dict[tuple[str, str], bool]
    FILL: ClassVar[float] = 0.9
    """The share of the module size target a merged module may reach."""

    def __new__(
        cls,
        types: ProjectTypes,
        index: ModuleIndex,
        layers: LayerConfig | None,
        caps: dict[str, float],
    ) -> Self:
        """Bind the ``types`` that resolve a name to a project class.

        ``index`` holds the modules whose imports decide an import circle;
        ``layers`` is the layer table, None when the project declares none;
        ``caps`` holds, by the absolute path of a file, the import cap the
        coupling settings grant it.
        """
        self = super().__new__(cls)
        self._types = types
        self._imports = LayerImports(index)
        self._named = {
            self._imports.canonical_name(module): module for module in index.modules()
        }
        self._importers = {}
        for module in index.modules():
            for _, _, target in self._imports.imports(module):
                self._importers.setdefault(target, set()).add(module.key)
        self._layers = layers
        self._moves = MoveImports(index, caps)
        self._judged = {}
        return self

    def allows(self, owner: Declaration, target: Declaration) -> bool:
        """Return whether the function ``owner`` could move to the module of ``target``.

        The function's own code lines and complexity excess must fit the module
        of ``target`` (``_within``), that module must be allowed the imports
        the function takes along, and it must not have to import the module
        the function leaves in a circle. A function already there stays.
        """
        if owner.module.key == target.module.key:
            return True
        moved = ast.Module([owner.node], [])
        lines = owner.module.definition_lines(owner.node)
        excess = complexity_excess(moved)
        return (
            self._can_judge(owner)
            and self._within(target.module, lines, excess)
            and self._may_import(owner, target)
            and not self._moves.imports_back(
                owner,
                _run_time_names(owner.node),
                self._imports.canonical_name(target.module),
            )
        )

    def _can_judge(self, owner: Declaration) -> bool:
        """Return whether what ``owner`` reads from its module can be told.

        It cannot when Python builds no symbol table for it, and then nothing
        is said of a move of ``owner``. One warning names each such function.
        """
        key = owner.key
        if key not in self._judged:
            self._judged[key] = has_symbols(owner.code)
            if not self._judged[key]:
                _LOG.warning(
                    "%s in %s nests too deeply for a symbol table; "
                    "it is not judged as misplaced",
                    key[1],
                    key[0],
                )
        return self._judged[key]

    def _may_import(self, owner: Declaration, target: Declaration) -> bool:
        """Return whether the module of ``target`` may take the imports of ``owner``.

        The move adds, to the module of ``target``, an import of every
        project class of another module that the function names, and every
        import of the function's module, outside its functions, that binds
        a name the function uses and does not bind itself. It is not
        allowed when the layer of ``target`` may not import one of those
        modules, or a module the function imports in its own body: the
        layer table counts annotations, imports under ``if TYPE_CHECKING:``
        and imports inside functions. It is not allowed either when
        importing a module the function needs at run time loads the module
        of ``target``, directly or through the modules it imports, which
        makes an import circle, or when the imports the coupling gate would
        count take the module of ``target`` over its limit. A name used
        only in an annotation, an import under ``if TYPE_CHECKING:`` and an
        import inside a function make no circle and are not counted.
        A function already in the module of ``target`` adds no import.
        What the function reads from its own module is not counted here: a
        whole module takes it along, and ``allows`` asks it for a function.
        """
        home = self._imports.canonical_name(target.module)
        skipped = {owner.module.key, target.module.key}
        every, run = _names(owner.node), _run_time_names(owner.node)
        named = self._classes(owner, every)
        named.update(
            {self._named[name].key: self._named[name] for name in self._imported(owner)}
        )
        named.update(self._moves.needed(owner, every, typing=True))
        at_run_time = self._classes(owner, run)
        at_run_time.update(self._moves.needed(owner, run, typing=False))
        return not (
            self._forbidden(self._others(named, skipped), home)
            or self._moves.exceeds(
                target.module, self._moves.counted(owner, run) - skipped
            )
            or self._moves.reaches(self._others(at_run_time, skipped), home)
        )

    def takes_in(self, module: Module, user: Module) -> bool:
        """Return whether everything in ``module`` could move into ``user``.

        Nothing but ``user`` may import ``module``, and it must do so when it is
        itself loaded: an import inside a function, a ``try`` or an ``if`` is
        there to put the load off, or to do without it. No name one of them
        defines may mean something else in the other. Both must be in one layer,
        the imports the code needs must be allowed in ``user`` (``_may_import``),
        and ``user`` must have room for the size and complexity of ``module``
        (``_within``) and still have room afterwards (``_leaves_room``).
        The import limit holds for the imports of ``module`` as they are written,
        those only its annotations need included.
        """
        moved, target = _contents(module), _contents(user)
        return (
            self._loads(user, module)
            and self._layer(module) == self._layer(user)
            and not self._clash(module, user)
            and self._leaves_room(module, user)
            and self._within(user, module.code_lines(), complexity_excess(module.tree))
            and self._can_judge(moved)
            and self._may_import(moved, target)
            and not self._moves.exceeds(
                user, self._moves.counted(moved, _names(moved.node)) - {module.key}
            )
        )

    def _clash(self, module: Module, user: Module) -> bool:
        """Return whether a name of one means something else in the other.

        What they import from each other is no clash: the move ends it.
        """
        mine = ModuleNames(module, self._passed(module, user))
        return mine.clash(ModuleNames(user, self._passed(user, module)))

    def _passed(self, user: Module, module: Module) -> set[int]:
        """Return the ids of the statements by which ``user`` imports ``module``."""
        name = self._imports.canonical_name(module)
        return {id(n) for n, _, target in self._imports.imports(user) if target == name}

    def _loads(self, user: Module, module: Module) -> bool:
        """Return whether ``user`` alone imports ``module``, whenever it is loaded.

        A user that imports it for its type hints and nowhere else counts.
        """
        name = self._imports.canonical_name(module)
        plain = {id(node) for node in user.tree.body}
        passed = self._passed(user, module)
        alone = self._importers.get(name) == {user.key}
        return alone and (bool(plain & passed) or passed <= _hint_nodes(user))

    def _layer(self, module: Module) -> str | None:
        """Return the layer of ``module``, None without a layer table."""
        if self._layers is None:
            return None
        return self._layers.layer(self._imports.canonical_name(module))

    @classmethod
    def _leaves_room(cls, module: Module, user: Module) -> bool:
        """Return whether the two together leave ``user`` room to grow.

        A merge that fills a module to its size target is undone by the next
        change to it, so the two may reach ``FILL`` of the target and no more.
        """
        limit = OO_METRICS.metric("module_size").target
        return module.code_lines() + user.code_lines() <= cls.FILL * limit

    @staticmethod
    def size_together(module: Module, user: Module) -> str:
        """Return, in words, how long the two are against the module size target."""
        lines = module.code_lines() + user.code_lines()
        limit = OO_METRICS.metric("module_size").target
        return f"together they are {lines} code lines, limit {limit:g}"

    @staticmethod
    def _within(module: Module, lines: int, excess: int) -> bool:
        """Return whether ``module`` is within its ceilings with that much more.

        ``lines`` are code lines and ``excess`` is complexity excess. A module
        already over a ceiling takes nothing: it is fixed first. That is asked
        of the module as it is too, because excess is counted for each 100
        lines and plain lines moved in would lower it.
        """
        now, held = module.code_lines(), complexity_excess(module.tree)
        size_ok, excess_ok = (
            OO_METRICS.metric(name).meets
            for name in ("module_size", "complexity_excess")
        )
        return (
            size_ok(now + lines)
            and excess_ok(excess_per_span(held, now))
            and excess_ok(excess_per_span(held + excess, now + lines))
        )

    def _imported(self, owner: Declaration) -> set[str]:
        """Return the scanned modules the imports inside the function ``owner`` name.

        ``from a import b`` names the module ``a.b`` when it is one, not also
        its package ``a``: the layer table reads that import the same way.
        """
        found = self._moves.loaded(owner.module, owner.node) & self._named.keys()
        return {
            name
            for name in found
            if not any(other.startswith(f"{name}.") for other in found)
        }

    def _classes(self, owner: Declaration, names: list[ast.expr]) -> dict[str, Module]:
        """Return, by key, the modules of the project classes ``names`` resolve to."""
        used = (self._types.resolve(owner.module, name) for name in names)
        return {d.module.key: d.module for d in used if d is not None}

    @staticmethod
    def _others(modules: dict[str, Module], skipped: set[str]) -> list[Module]:
        """Return ``modules`` without those whose key is in ``skipped``."""
        return [module for key, module in modules.items() if key not in skipped]

    def _forbidden(self, needed: list[Module], home: str) -> bool:
        """Return whether the layer of the module ``home`` may not import ``needed``.

        A module in no layer forbids nothing and is forbidden to no layer.
        """
        layer = self._layers.layer(home) if self._layers is not None else None
        if self._layers is None or layer is None:
            return False
        names = (self._imports.canonical_name(module) for module in needed)
        layers = {self._layers.layer(name) for name in names} - {None}
        return not layers <= self._layers.allowed(layer)
