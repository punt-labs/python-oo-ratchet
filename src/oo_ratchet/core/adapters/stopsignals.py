"""End a run that is told to stop as Ctrl-C does: by unwinding, so it cleans up."""

from __future__ import annotations

import signal
import threading
from collections.abc import Generator
from contextlib import contextmanager
from types import FrameType
from typing import NoReturn

_STOPS = tuple(
    getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)
)


@contextmanager
def stop_signals() -> Generator[None]:
    """Turn SIGTERM and SIGHUP into an exit with 128 plus the signal's number.

    By default either one ends Python at once, and what the run was to remove or
    put back stays. A signal the caller ignores (``nohup``) or handles is left as
    it is, and so is every signal outside the main thread, where Python allows no
    handler.
    """
    main = threading.current_thread() is threading.main_thread()
    taken = [s for s in _STOPS if main and signal.getsignal(s) is signal.SIG_DFL]
    for number in taken:
        signal.signal(number, _stop)
    try:
        yield
    finally:
        for number in taken:
            signal.signal(number, signal.SIG_DFL)


def _stop(number: int, _frame: FrameType | None) -> NoReturn:
    """Leave by an exception; a second signal must not cut the cleanup short."""
    for each in _STOPS:
        signal.signal(each, signal.SIG_IGN)
    raise SystemExit(128 + number)
