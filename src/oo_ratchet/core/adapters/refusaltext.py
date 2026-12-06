"""What a person is told when a proposal ends without a plan."""

from __future__ import annotations

PROTECTED_PATH = (
    "A step named a file the gates protect, so the reply was refused whole;",
    "its path is not shown. `oo-ratchet goal show --next 3` lists the ranked",
    "fixes without the advisor.",
)


def advice(reason: str) -> list[str]:
    """Return the lines that explain ``reason`` and name what to run, if any."""
    return list(PROTECTED_PATH) if reason == "protected-path" else []
