"""The collaborators every operation holds."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from .completion import RowCompletion
from .policy import GatePolicy
from .ports import (
    AuditSink,
    BaselineStore,
    CommittedState,
    History,
    SourceReader,
)


@dataclass(frozen=True, slots=True)
class Ports:
    """The five ports a gate's adapters fill."""

    history: History
    committed: CommittedState
    store: BaselineStore
    audit: AuditSink
    source: SourceReader


class Operation:
    """A gate operation: the gate's policy and the ports it works through."""

    _policy: GatePolicy
    _ports: Ports

    def __new__(cls, policy: GatePolicy, ports: Ports) -> Self:
        """Build an operation under ``policy`` that works through ``ports``."""
        self = super().__new__(cls)
        self._policy = policy
        self._ports = ports
        return self

    @property
    def _history(self) -> History:
        return self._ports.history

    @property
    def _committed(self) -> CommittedState:
        return self._ports.committed

    @property
    def _store(self) -> BaselineStore:
        return self._ports.store

    @property
    def _audit(self) -> AuditSink:
        return self._ports.audit

    @property
    def _source(self) -> SourceReader:
        return self._ports.source

    def _completion(self, ref: str | None) -> RowCompletion:
        """Return what completes rows with the base tree's scores at ``ref``."""
        return RowCompletion(self._source, ref)
