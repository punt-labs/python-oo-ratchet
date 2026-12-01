"""How a layer policy allows more than the base commit's policy did."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Self

from oo_ratchet.core.domain.layer_config import LayerConfig


class LayerWidening:
    """The current layer config measured against the base commit's.

    A layer widened when it may import more active layers than at the base. A
    module whose layer changed widens the policy too: with the fixed four-ring
    form on both sides, when it moved to an outer ring or to no layer; with
    declared layers on either side, when its new layer may import a layer its
    old layer could not (a layer may always import itself, so a move to a new
    layer name widens unless the old layer could import that name). A module
    that lost its layer may import nothing, so it never widens here; the scan
    reports it as unassigned. Only the layers that match modules are compared.
    """

    _current: LayerConfig
    _base: LayerConfig

    def __new__(cls, current: LayerConfig, base: LayerConfig) -> Self:
        self = super().__new__(cls)
        self._current = current
        self._base = base
        return self

    def lines(self, modules: Iterable[str] = ()) -> list[str]:
        """Return a line per layer whose imports grew or module that moved outward."""
        return self._imports() + self._moves(modules)

    def _imports(self) -> list[str]:
        """Return one line per layer whose permitted imports grew since the base."""
        was = self._permissions(self._base)
        lines = (
            self._grown(name, allowed, was.get(name, frozenset({name})))
            for name, allowed in self._permissions(self._current).items()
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

    def _moves(self, modules: Iterable[str]) -> list[str]:
        """Return one line per scanned module whose move widens the policy.

        Both sides in the fixed four-ring form judge a move by ring order;
        any other pair judges it by what the new layer may import.
        """
        ordered = all((self._current.ORDERED, self._base.ORDERED))
        judge = {True: self._outward, False: self._permissive}[ordered]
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

    def _permissive(self, module: str, was: str | None, now: str | None) -> str:
        """Return the line for a declared move that may import more, or ``""``."""
        extra = self._reach(self._current, now) - self._reach(self._base, was)
        if not extra:
            return ""
        return (
            f"module {module!r} moved from layer {self._label(was)} to "
            f"{self._label(now)}, which may import {', '.join(sorted(extra))}"
        )

    @classmethod
    def _reach(cls, config: LayerConfig, layer: str | None) -> frozenset[str]:
        """Return the active layers ``layer`` may import; no layer reaches none."""
        if layer is None:
            return frozenset()
        return cls._permissions(config).get(layer, frozenset())

    @staticmethod
    def _label(layer: str | None) -> str:
        return "no layer" if layer is None else repr(layer)
