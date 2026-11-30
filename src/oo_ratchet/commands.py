"""Every command the ``oo-ratchet`` executable runs: the gates, and ``doctor``."""

from __future__ import annotations

from collections.abc import Callable

from oo_ratchet.doctor.cli import main as doctor_main
from oo_ratchet.gates import GATES

COMMANDS: dict[str, Callable[..., int]] = {**GATES, "doctor": doctor_main}
