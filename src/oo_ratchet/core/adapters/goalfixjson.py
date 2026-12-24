"""The fix list and the single-cause status of ``goal show --json``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalplanner import Step


class FixDocument:
    """The JSON keys ``trade_cap``, ``next`` and ``causes`` for a ranked fix list."""

    _cap: int

    def __new__(cls, trade_cap: int) -> Self:
        """Bind ``trade_cap``, the most new lower-level gaps a fix may add.

        It is reported as the ``trade_cap`` key.
        """
        self = super().__new__(cls)
        self._cap = trade_cap
        return self

    def fields(
        self, steps: tuple[Step, ...], shown: int | None, every: tuple[Step, ...]
    ) -> dict[str, Any]:
        """Return the three keys: the cap, the first ``shown`` fixes, every cause.

        ``every`` holds the causes of tolerated gaps too, so a caller can tell
        which gaps a change added.
        """
        return {
            "trade_cap": self._cap,
            "next": [self.step(s) for s in steps[:shown]],
            "causes": [self.cause(s) for s in every],
        }

    @staticmethod
    def step(step: Step) -> dict[str, Any]:
        """Return one ranked fix as an object."""
        cause = step.cause
        return {
            "id": cause.id,
            "check": cause.check,
            "tier": cause.tier,
            "clears": cause.clears,
            "size": cause.shown_size,
            "priority": cause.shown_priority,
            "modules": cause.modules,
            "why": step.why,
            "advice": step.advice,
        }

    @staticmethod
    def cause(step: Step) -> dict[str, Any]:
        """Return one cause with each of its gaps."""
        cause = step.cause
        return {
            "id": cause.id,
            "check": cause.check,
            "tier": cause.tier,
            "size": cause.shown_size,
            "priority": cause.shown_priority,
            "gaps": [
                {"rule": g.rule, "module": g.module, "symbol": g.symbol}
                for g in cause.gaps
            ],
        }

    def status(self, cause_id: str, step: Step | None) -> dict[str, Any]:
        """Return the keys for ``--cause``: the cap and the cause's status."""
        if step is None:
            cleared = {"id": cause_id, "status": "cleared"}
            return {"trade_cap": self._cap, "cause": cleared}
        return {"trade_cap": self._cap, "cause": {**self.step(step), "status": "open"}}
