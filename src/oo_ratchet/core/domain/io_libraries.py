"""The module names that count as IO: the built-in list and a repository's own."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class IoLibraries:
    """Module names that do IO; each also covers every module inside it.

    ``own`` are the scanned modules. They are never IO, whatever they are
    called: they are judged by what they import.
    """

    names: tuple[str, ...]
    own: frozenset[str] = frozenset()

    def __contains__(self, name: object) -> bool:
        """Return whether ``name`` is a dotted module name this covers."""
        return isinstance(name, str) and self.covers(name)

    def covers(self, name: str) -> bool:
        """Return whether the dotted module ``name`` is, or is inside, one."""
        return any(self._within(name, io) for io in self.names) and not self._owns(name)

    def extended(self, more: tuple[str, ...]) -> IoLibraries:
        """Return these names followed by the ones in ``more`` that are new."""
        return replace(self, names=tuple(dict.fromkeys((*self.names, *more))))

    def outside(self, modules: Iterable[str]) -> IoLibraries:
        """Return the same names, counting nothing that is one of ``modules``.

        ``modules`` are the dotted names of the scanned modules. Whatever is
        inside one of them, or is a package holding one, is not counted either.
        """
        return IoLibraries(self.names, frozenset(modules))

    def counted(self) -> tuple[str, ...]:
        """Return the names that can match an import, in order.

        A name that only holds a scanned module stays: it also covers modules
        that were not scanned.
        """
        return tuple(
            name
            for name in self.names
            if not any(self._within(name, m) for m in self.own)
        )

    def beyond(self, other: IoLibraries) -> frozenset[str]:
        """Return the names counted here that ``other`` does not cover."""
        return frozenset(name for name in self.counted() if not other.covers(name))

    def _owns(self, name: str) -> bool:
        return any(self._within(name, m) or self._within(m, name) for m in self.own)

    @staticmethod
    def _within(name: str, module: str) -> bool:
        return name == module or name.startswith(module + ".")


# What a domain module may not import: the layers gate's purity edges, the design
# check's domain-io rule and the ring suggestion all count these. A longer list
# adds gate failures in repositories that pass today.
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
        "ssl",
        "signal",
        "select",
        "selectors",
        "socketserver",
        "multiprocessing",
        "mmap",
        "fcntl",
        "termios",
        "dbm",
        "shelve",
        "zipfile",
        "tarfile",
        "fileinput",
        "webbrowser",
        "http.client",
        "http.server",
        "xmlrpc",
        "ftplib",
        "smtplib",
        "poplib",
        "imaplib",
        "uvicorn",
        "websockets",
        "aiohttp",
        "aiofiles",
        "urllib3",
        "boto3",
        "botocore",
        "redis",
        "psycopg",
        "psycopg2",
        "psycopg_pool",
        "websocket",
        "serial_asyncio",
        "psutil",
        "serial",
        "sounddevice",
        "soundfile",
        "pyaudio",
        "pydub",
        "mutagen",
    )
)
