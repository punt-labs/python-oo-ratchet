"""What a person is told when a proposal ends without a plan."""

from __future__ import annotations

_FALLBACK = (
    "Its path is not shown. `oo-ratchet goal show --next 3` lists the ranked",
    "fixes without the advisor.",
)
_EXPLAIN = {
    "protected-path": (
        "A step named a file the gates protect, so the reply was refused whole.",
        *_FALLBACK,
    ),
    "outside-repo": (
        "A step named a path that is not a plain repo-relative file path:",
        "it is absolute, or has a `..`, a backslash, a trailing slash or an empty",
        "part. The reply was refused whole.",
        *_FALLBACK,
    ),
}


def advice(reason: str) -> list[str]:
    """Return the lines that explain ``reason`` and name what to run, if any."""
    return list(_EXPLAIN.get(reason, ()))
