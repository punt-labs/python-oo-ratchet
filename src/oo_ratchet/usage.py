"""Record privacy-safe usage of each gate through ``punt-observe``.

Every gate run emits one ``oo-ratchet.cli.<gate>`` event, version 1, carrying
only a closed-enum outcome and the wall time. Paths, source text, baselines
and report lines never enter a signal. Capture is local SQLite under
``~/.punt-labs/oo-ratchet/`` by default and stops entirely under
``PUNT_TELEMETRY=off`` or ``OO_RATCHET_TELEMETRY=off``; the exporter is
configuration, so instrumentation here never names one.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Literal, Self, final

from punt_observe.telemetry import (
    CountAttr,
    DurationAttr,
    EnumAttr,
    SignalSchema,
    Telemetry,
    TelemetryConfig,
    open_telemetry,
)

from oo_ratchet.logging_config import TOOL

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink

__all__ = ["SCHEMA_VERSION", "Usage"]

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
_SHUTDOWN_TIMEOUT_S = 2.0

type Outcome = Literal["pass", "fail", "invalid", "error"]

_OUTCOMES: tuple[Outcome, ...] = ("pass", "fail", "invalid", "error")
_BY_EXIT_CODE: dict[int | None, Outcome] = {
    None: "pass",
    0: "pass",
    1: "fail",
    2: "invalid",
}
_LEVELS: dict[Outcome, int] = {
    "pass": logging.INFO,
    "fail": logging.INFO,
    # stderr already holds the one error line of an invalid run.
    "invalid": logging.INFO,
    "error": logging.ERROR,
}


_SIGNAL_PREFIX = f"{TOOL}.cli."
_PROPOSAL = f"{TOOL}.goal.proposal"
# How a proposal ended, never what it said: no path, prompt, model name or reply
# text is an attribute, and the schema drops any attribute it does not name.
_PROPOSAL_SCHEMA = SignalSchema(
    _PROPOSAL,
    SCHEMA_VERSION,
    "event",
    {
        "outcome": EnumAttr(
            ("planned", "rejected-path", "rejected-reply", "model-error")
        ),
        "provider": EnumAttr(("openai",)),
        "duration_ms": DurationAttr(),
        "steps": CountAttr(),
    },
)


class _ProposalSink:
    """A ``ProposalSink`` that records each proposal as one event."""

    _telemetry: Telemetry

    def __new__(cls, telemetry: Telemetry) -> Self:
        self = super().__new__(cls)
        self._telemetry = telemetry
        return self

    def proposed(self, outcome: str, steps: int, duration_ms: float) -> None:
        """Record how one proposal ended."""
        self._telemetry.event(
            _PROPOSAL,
            SCHEMA_VERSION,
            outcome=outcome,
            provider="openai",
            duration_ms=duration_ms,
            steps=steps,
        )


def _outcome_of(code: object) -> Outcome:
    """Return the outcome of an exit code; anything unexpected is an error."""
    return _BY_EXIT_CODE.get(code, "error") if isinstance(code, int | None) else "error"


@final
class Usage:
    """Record one usage event per gate run.

    Disabled until the entry point calls :meth:`start`, so importing the
    package or calling a gate's ``main`` directly never opens a store.
    """

    _schemas: tuple[SignalSchema, ...]
    _telemetry: Telemetry
    __slots__ = ("_schemas", "_telemetry")

    def __new__(cls, gates: Iterable[str]) -> Self:
        """Declare one ``oo-ratchet.cli.<gate>`` event per gate, capture disabled."""
        self = super().__new__(cls)
        attributes: dict[str, EnumAttr | DurationAttr] = {
            "outcome": EnumAttr(_OUTCOMES),
            "duration_ms": DurationAttr(),
        }
        self._schemas = (
            *(
                SignalSchema(_SIGNAL_PREFIX + gate, SCHEMA_VERSION, "event", attributes)
                for gate in gates
            ),
            _PROPOSAL_SCHEMA,
        )
        self._telemetry = open_telemetry(TOOL, (), TelemetryConfig(enabled=False))
        return self

    @property
    def schemas(self) -> tuple[SignalSchema, ...]:
        """Return the versioned event schema of every gate."""
        return self._schemas

    def start(self, config: TelemetryConfig | None = None) -> None:
        """Open capture for this process; the off switches always win."""
        self._telemetry = open_telemetry(
            TOOL, self._schemas, config if config is not None else TelemetryConfig()
        )

    def proposal_sink(self) -> ProposalSink:
        """Return the sink that records the advisor's proposals while capture is on."""
        return _ProposalSink(self._telemetry)

    def stop(self) -> None:
        """Stop capture, bounding the wait for the store to flush."""
        self._telemetry.shutdown(timeout_s=_SHUTDOWN_TIMEOUT_S)

    def run(self, gate: str, call: Callable[[], int]) -> int:
        """Run one gate, then log and record its outcome and duration.

        ``SystemExit`` (argparse's ``--help`` and usage errors) is classified
        by its exit code; any other exception propagates unchanged after
        recording an ``error`` outcome. Recording itself never raises.
        """
        outcome: Outcome = "error"
        failure: Exception | None = None
        started = time.monotonic()
        try:
            code = call()
        except (SystemExit, Exception) as exc:
            outcome, failure = self._classify(exc)
            raise
        else:
            outcome = _outcome_of(code)
            return code
        finally:
            duration_ms = (time.monotonic() - started) * 1000
            logger.log(
                _LEVELS[outcome],
                "Finished %s gate: %s in %.0f ms",
                gate,
                outcome,
                duration_ms,
                exc_info=failure,
            )
            self._telemetry.event(
                _SIGNAL_PREFIX + gate,
                SCHEMA_VERSION,
                outcome=outcome,
                duration_ms=duration_ms,
            )

    @staticmethod
    def _classify(exc: SystemExit | Exception) -> tuple[Outcome, Exception | None]:
        """Return the outcome of an exit and the exception to log, if unexpected."""
        if isinstance(exc, SystemExit):
            return _outcome_of(exc.code), None
        return "error", exc
