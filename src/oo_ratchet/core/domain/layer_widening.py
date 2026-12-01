"""How a layer policy allows more than the base commit's policy did."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Self

from oo_ratchet.core.domain.layer_config import LayerConfig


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
    layers, a layer new to the table is judged through the modules that moved
    into it, not as a widening of its own. Only layers that match modules count.
    """

    _current: LayerConfig
    _base: LayerConfig
    _ordered: bool

    def __new__(cls, current: LayerConfig, base: LayerConfig) -> Self:
        self = super().__new__(cls)
        self._current = current
        self._base = base
        self._ordered = all((current.ORDERED, base.ORDERED))
        return self

    def lines(self) -> list[str]:
        """Return one line per layer whose permitted imports grew since the base."""
        was = self._permissions(self._base)
        now = self._permissions(self._current)
        fresh = {True: {}, False: now}[self._ordered]
        start = {**fresh, **was}
        lines = (
            self._grown(name, allowed, start.get(name, frozenset({name})))
            for name, allowed in now.items()
        )
        return list(filter(None, lines))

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

    def moved(self, modules: Iterable[str]) -> dict[str, tuple[str | None, str | None]]:
        """Map each of ``modules`` whose layer changed to its base and current layer."""
        pairs = {m: (self._base.layer(m), self._current.layer(m)) for m in modules}
        return dict(filter(self._changed, pairs.items()))

    @staticmethod
    def _changed(item: tuple[str, tuple[str | None, str | None]]) -> bool:
        was, now = item[1]
        return was != now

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

    @staticmethod
    def _gained(what: str, layers: frozenset[str]) -> str:
        """Return ``; what a, b`` for the layers gained, or ``""`` for none."""
        return f"; {what} {', '.join(sorted(layers))}" if layers else ""

    @staticmethod
    def _label(layer: str | None) -> str:
        return "no layer" if layer is None else repr(layer)
