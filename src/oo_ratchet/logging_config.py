"""Configure oo-ratchet diagnostics for its command-line entry point.

Library modules only declare ``logging.getLogger(__name__)``; the
``oo-ratchet`` entry point calls :func:`configure_diagnostic_log` before it
runs a gate, which routes every record to the private, redacted, rotated file
the shared ``punt-observe`` package owns at
``~/.punt-labs/oo-ratchet/logs/oo-ratchet.log``.
"""

from __future__ import annotations

from pathlib import Path

from punt_observe.logging import LoggingSetupError, configure_logging

__all__ = ["TOOL", "LoggingSetupError", "configure_diagnostic_log"]

TOOL = "oo-ratchet"


def configure_diagnostic_log(stderr_level: str = "WARNING") -> Path:
    """Configure the private durable sink and terminal diagnostics.

    The one place an oo-ratchet process configures its diagnostics. Records
    at ``stderr_level`` or above are echoed to stderr. stdout is never a log
    sink: gate reports and ``--json`` output stay clean for the callers that
    parse them.

    Returns:
        The path of the active log file.

    Raises:
        LoggingSetupError: The home directory cannot be found, or the
            private log directory or file cannot be secured.
    """
    try:
        return configure_logging(TOOL, "cli", stderr_level=stderr_level)
    except LoggingSetupError as exc:  # its message omits the file system's reason
        msg = f"{exc}: {exc.__cause__}"
        raise LoggingSetupError(msg) from exc
    except RuntimeError as exc:  # Path.home(): no HOME and no passwd entry
        msg = "cannot locate the home directory"
        raise LoggingSetupError(msg) from exc
