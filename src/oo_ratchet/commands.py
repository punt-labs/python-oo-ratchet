"""Every command that records a usage event: the gates, and ``doctor``."""

from __future__ import annotations

from oo_ratchet.gates import GATES

COMMANDS: tuple[str, ...] = (*GATES, "doctor")
