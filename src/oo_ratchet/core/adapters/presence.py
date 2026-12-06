"""Whether a path exists, telling "not there" apart from "cannot tell".

Python 3.14's ``Path.exists``, ``is_file`` and ``is_dir`` answer ``False`` when
``stat`` fails for any reason, where 3.13 raised on a permission error. A gate
that asks them about its config or baseline would then read an unreadable file
as a missing one and pass on defaults. ``Presence`` answers the same questions
the 3.13 way on every version.
"""

from __future__ import annotations

import stat
from pathlib import Path
from typing import Self, final

from oo_ratchet.core.domain.errors import StateError


class PresenceError(StateError, OSError):
    """The file system would not say whether a path exists.

    It is a ``StateError``, so a gate reports it as unreadable state, and an
    ``OSError``, so a reader that catches the error 3.13's ``Path.exists``
    raised still catches this one.
    """


@final
class Presence:
    """Ask the file system about one path; only a missing path is absent.

    ``FileNotFoundError`` and ``NotADirectoryError`` mean the path is not
    there. Any other ``OSError`` (a permission error, a symlink loop, an I/O
    error) raises ``PresenceError``. Symlinks are followed, as by
    ``Path.exists``.
    """

    _path: Path
    __slots__ = ("_path",)

    def __new__(cls, path: Path) -> Self:
        """Bind to the path to inspect."""
        self = super().__new__(cls)
        self._path = path
        return self

    def exists(self) -> bool:
        """Return whether the path is there."""
        return Presence._mode(self._path) is not None

    def is_file(self) -> bool:
        """Return whether the path is a regular file."""
        mode = Presence._mode(self._path)
        return mode is not None and stat.S_ISREG(mode)

    def is_dir(self) -> bool:
        """Return whether the path is a directory."""
        mode = Presence._mode(self._path)
        return mode is not None and stat.S_ISDIR(mode)

    @staticmethod
    def _mode(path: Path) -> int | None:
        try:
            return path.stat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as exc:
            msg = f"cannot tell whether {path} exists: {exc.strerror or exc}"
            raise PresenceError(msg) from exc
