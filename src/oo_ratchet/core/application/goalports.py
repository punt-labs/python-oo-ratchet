"""What a gauge may offer beyond its gaps, and how GoalCheck asks for it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from oo_ratchet.core.domain.distance import Distance, Standing

if TYPE_CHECKING:
    from oo_ratchet.core.domain.gaps import Gap
    from oo_ratchet.core.domain.goalspec import Target


class Gauge(Protocol):
    """Reads one check's gaps from the working tree."""

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        ...

    def gaps(self) -> tuple[Gap, ...]:
        """Return every gap the check finds."""
        ...

    def measure(self, target: Target) -> Standing:
        """Measure this gauge against ``target``; rings only if it knows them."""
        return measure_gauge(self, target)


def measure_gauge(gauge: Gauge, target: Target) -> Standing:
    """Measure any gauge, inheriting or structural, against ``target``.

    Rings are read only from gauges that implement ``RingSource``.
    """
    distance = Distance(tuple(gauge.gaps()))
    if not isinstance(gauge, RingSource):
        return Standing(gauge.check, target, distance)
    return Standing(
        gauge.check,
        target,
        distance,
        gauge.rings(),
        gauge.modules(),
        gauge.layer_names(),
    )


@runtime_checkable
class RingSource(Protocol):
    """A gauge that also knows each module's layer and which modules exist."""

    def rings(self) -> dict[str, str]:
        """Return the layer of each module the check knows one for."""
        ...

    def modules(self) -> frozenset[str]:
        """Return every module in the scanned tree."""
        ...

    def layer_names(self) -> frozenset[str]:
        """Return the names of the declared layers."""
        ...
