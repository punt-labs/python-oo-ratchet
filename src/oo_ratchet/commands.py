"""Every command that records a usage event: the gates and the tool commands."""

from __future__ import annotations

from oo_ratchet.gates import GATES

COMMANDS: tuple[str, ...] = (
    *GATES,
    "status",
    "enable",
    "disable",
    "install",
    "uninstall",
    "doctor",
)
