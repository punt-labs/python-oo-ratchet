"""Write a gate state file the way a repository holds one: in its directory."""

from __future__ import annotations

from pathlib import Path


def write_state(path: Path, data: str | bytes) -> None:
    """Write ``data`` to the state file ``path``, creating its directory first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data)
