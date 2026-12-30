"""How a layer policy allows more than the base commit's policy did."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Self

from oo_ratchet.core.domain.layer_config import LayerConfig

_Moves = dict[str, tuple[str | None, str | None]]
"""Each moved module mapped to its base layer and its current layer."""


class LayerWidening:
    """The current layer config measured against the base commit's.

    Two kinds of change loosen a layer policy. A layer widened when it may
    import more active layers than at the base. A module present at both sides
    changed membership when its new layer permits what its old one did not:
    with the fixed four-ring form on both sides, a move to an outer ring or to
    no layer (a move toward ``domain`` is allowed); with declared layers on
    either side, a move after which the module may import a layer its old layer
    could not, or may be imported by a layer that could not import its old
    layer. A layer may always import itself, so a move into another layer counts
    unless the two layers import each other and the new one permits no more in
    either direction. A module that lost its layer takes part in no import, so
    that move is left to the scan, which reports it unassigned. With declared
    layers, a layer new to the table is not an imports widening (``lines``) but
    a newcomer (``newcomers``): it loosens the policy when it may import beyond
    itself, unless it is a split of base layers that imports no more than they
    could. Only layers that match modules count.
    """

    _current: LayerConfig
    _base: LayerConfig
    _ordered: bool

    def __new__(cls, current: LayerConfig, base: LayerConfig) -> Self:
        """Compare the ``current`` layer config with the ``base`` commit's."""
        self = super().__new__(cls)
        self._current = current
        self._base = base
        self._ordered = all((current.ORDERED, base.ORDERED))
        return self

    def lines(self, modules: Iterable[str] = ()) -> list[str]:
        """Return one line per layer whose permitted imports grew since the base.

        An IO library dropped from the ``io`` key is one ``domain`` may now import,
        unless it is one of ``modules``, the scanned modules, which never count.

        In the fixed four-ring form a ring with no patterns at the base starts
        from itself; a declared layer new to the table is left to ``newcomers``.
        """
        was = self._permissions(self._base)
        now = self._permissions(self._current)
        fresh = {True: {}, False: now}[self._ordered]
        start = {**fresh, **was}
        lines = (
            self._grown(name, allowed, start.get(name, frozenset({name})))
            for name, allowed in now.items()
        )
        return [*filter(None, lines), *self._uncounted(modules)]

    def _uncounted(self, modules: Iterable[str]) -> list[str]:
        """Return the line for IO libraries ``domain`` was refused and no longer is.

        Only the fixed four-ring form has a ``domain`` that is refused IO, so
        declared layers in its place refuse none.
        """
        if not (self._base.ORDERED and "domain" in self._base.layer_names()):
            return []
        what = "layer 'domain' may now import"
        if not self._current.ORDERED:
            return [f"{what} every IO library: declared layers refuse none"]
        if "domain" not in self._current.layer_names():
            return []
        dropped = self._base.io.outside(modules).beyond(self._current.io)
        return [*filter(None, [self._listing(what, dropped)])]

    @staticmethod
    def _grown(name: str, allowed: frozenset[str], was: frozenset[str]) -> str:
        """Return the line for a layer that gained imports, or ``""``."""
        extra = allowed - was
        if not extra:
            return ""
        return f"layer {name!r} may now import {', '.join(sorted(extra))}"

    @staticmethod
    def _permissions(config: LayerConfig) -> dict[str, frozenset[str]]:
        """Map each active layer to the active layers it may import."""
        active = set(config.layer_names())
        return {name: config.allowed(name) & active for name in active}

    def moved(self, modules: Iterable[str]) -> _Moves:
        """Map each of ``modules`` whose layer changed to its base and current layer."""
        pairs = {m: (self._base.layer(m), self._current.layer(m)) for m in modules}
        return dict(filter(self._changed, pairs.items()))

    @staticmethod
    def _changed(item: tuple[str, tuple[str | None, str | None]]) -> bool:
        was, now = item[1]
        return was != now

    def newcomers(self, modules: Iterable[str]) -> list[str]:
        """Return one line per declared layer new to the table that permits more.

        A new layer that may import only itself permits nothing new. Otherwise
        it counts unless it is a split: every one of ``modules`` it holds came
        from a layer of the base, it holds at least one, and it may import only
        what those layers could. The fixed four-ring form has no new layers.
        """
        fresh = {True: {}, False: self._permissions(self._current)}[self._ordered]
        new = sorted(fresh.keys() - self._permissions(self._base).keys())
        moved = self.moved(modules)
        return list(filter(None, (self._newcomer(name, moved) for name in new)))

    def _newcomer(self, name: str, moved: _Moves) -> str:
        """Return the line for new layer ``name``, or ``""`` when it is a split."""
        sources = self._arrivals(name, moved)
        inherited: frozenset[str] = (
            self._inherited(sources) if all(sources) else frozenset()
        )
        extra = self._reach(self._current, name) - {name} - inherited
        return self._listing(
            f"layer {name!r} is new to the table and may import", extra
        )

    def _inherited(self, sources: Iterable[str | None]) -> frozenset[str]:
        """Return what the base layers ``sources`` could import, together.

        The caller passes only base layers; a module that had no layer at the
        base inherits nothing, so its new layer is not a split.
        """
        return frozenset[str]().union(*(self._reach(self._base, s) for s in sources))

    @staticmethod
    def _arrivals(name: str, moved: _Moves) -> set[str | None]:
        """Return the base layers of the modules that moved into ``name``."""
        return {pair[0] for pair in filter(lambda p: p[1] == name, moved.values())}

    def moves(self, modules: Iterable[str]) -> list[str]:
        """Return one line per module of ``modules`` whose move loosens the policy."""
        judge = {True: self._outward, False: self._relabel}[self._ordered]
        moves = self.moved(modules).items()
        return list(filter(None, (judge(m, *pair) for m, pair in moves)))

    def _outward(self, module: str, was: str | None, now: str | None) -> str:
        """Return the line for a ring move outward, or ``""`` for one inward.

        No layer ranks outside every ring.
        """
        ranks = (None, *self._current.ORDER)
        if ranks.index(now) >= ranks.index(was):
            return ""
        return f"module {module!r} moved from layer {was!r} to {self._label(now)}"

    def _relabel(self, module: str, was: str | None, now: str | None) -> str:
        """Return the line for a declared move that permits more, or ``""``."""
        reach = self._reach(self._current, now) - self._reach(self._base, was)
        callers = self._callers(self._current, now) - self._callers(self._base, was)
        if not reach | callers:
            return ""
        return (
            f"module {module!r} changed layer from {self._label(was)} to "
            f"{self._label(now)}{self._gained('it may now import', reach)}"
            f"{self._gained('layers that may now import it:', callers)}"
        )

    @classmethod
    def _reach(cls, config: LayerConfig, layer: str | None) -> frozenset[str]:
        """Return the active layers ``layer`` may import; no layer reaches none."""
        if layer is None:
            return frozenset()
        return cls._permissions(config).get(layer, frozenset())

    @classmethod
    def _callers(cls, config: LayerConfig, layer: str | None) -> frozenset[str]:
        """Return the active layers that may import ``layer``."""
        permitted = cls._permissions(config)
        return frozenset(filter(lambda name: layer in permitted[name], permitted))

    @classmethod
    def _gained(cls, what: str, layers: frozenset[str]) -> str:
        """Return ``; what a, b`` for the layers gained, or ``""`` for none."""
        listing = cls._listing(what, layers)
        return listing and f"; {listing}"

    @staticmethod
    def _listing(what: str, layers: frozenset[str]) -> str:
        """Return ``what a, b`` for the layers, or ``""`` for none."""
        return f"{what} {', '.join(sorted(layers))}" if layers else ""

    @staticmethod
    def _label(layer: str | None) -> str:
        return "no layer" if layer is None else repr(layer)
