"""The module names that count as IO, as a value a caller can widen."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IoLibraries:
    """Module names that do IO; each also covers every module inside it."""

    names: tuple[str, ...]

    def covers(self, name: str) -> bool:
        """Return whether the dotted module ``name`` is, or is inside, one."""
        return any(name == io or name.startswith(io + ".") for io in self.names)

    def extended(self, more: tuple[str, ...]) -> IoLibraries:
        """Return these names followed by the ones in ``more`` that are new."""
        return IoLibraries(tuple(dict.fromkeys((*self.names, *more))))


# What a domain module may not import: the layers gate's purity edges and the
# design check's domain-io rule. A longer list here adds gate failures.
DOMAIN_IO = IoLibraries(
    (
        "subprocess",
        "socket",
        "shutil",
        "json",
        "sqlite3",
        "httpx",
        "httpx2",
        "requests",
        "urllib.request",
        "typer",
        "rich",
        "mcp",
        "fastmcp",
        "logging.handlers",
        "os",
        "os.path",
        "pathlib",
        "io",
        "_io",
        "tempfile",
        "glob",
    )
)
