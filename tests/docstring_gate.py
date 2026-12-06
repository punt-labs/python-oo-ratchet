"""The gate behind ``make check-docstrings``.

pydoclint's own exit status is not the gate, because the standard permits a
partial ``Args:`` section and an omitted return description. This runs
pydoclint with the ``[tool.pydoclint]`` settings and fails on the findings the
standard names: a parse error (DOC001, DOC002), a style mismatch (DOC003), a
surplus entry (DOC102), repeated argument types (DOC111), a constructor
documented on both the class and ``__init__`` (DOC304), and a DOC103 that names
an argument in the docstring that the signature lacks. DOC101 and a DOC103 that
only lists undocumented parameters do not fail.

Exit status: 0 clean, 1 a failing finding, 2 the tool failed, exited with an
unexpected status, or printed a line this gate does not recognize.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_ALWAYS = frozenset({"DOC001", "DOC002", "DOC003", "DOC102", "DOC111", "DOC304"})
_LINE = re.compile(r"^(?P<where>.+?):(?P<line>\d+): (?P<code>DOC\d{3}): (?P<text>.*)$")
_STALE = re.compile(
    r"Arguments in the docstring but not in the function signature: "
    r"\[(?P<names>[^\]]+)\]"
)
_TOOL = (
    sys.executable,
    "-m",
    "pydoclint.main",
    "--config",
    str(_ROOT / "pyproject.toml"),
    "--quiet",
    "--show-filenames-in-every-violation-message=true",
)


@dataclass(frozen=True)
class Violation:
    """One line of pydoclint output."""

    where: str
    line: int
    code: str
    text: str

    def fails(self) -> bool:
        """Return whether the standard makes this finding a failure."""
        if self.code in _ALWAYS:
            return True
        return self.code == "DOC103" and _STALE.search(self.text) is not None

    def render(self) -> str:
        """Return the ``path:line: CODE: message`` form."""
        return f"{self.where}:{self.line}: {self.code}: {self.text}"


class ToolFailureError(Exception):
    """pydoclint did not run, or its output is not understood."""


def violations(paths: Sequence[str], tool: Sequence[str] = _TOOL) -> list[Violation]:
    """Run ``tool`` on ``paths`` and return everything it reported.

    Raises:
        ToolFailureError: The tool cannot start, exits with a status other than 0
            or 1, prints a line that is not a finding, or exits 0 with
            findings or 1 with none.
    """
    try:
        done = subprocess.run(
            [*tool, *paths], capture_output=True, text=True, check=False
        )
    except OSError as error:
        raise ToolFailureError(f"cannot run {tool[0]}: {error}") from error
    if done.returncode not in (0, 1):
        raise ToolFailureError(
            f"pydoclint exited {done.returncode}: {(done.stdout + done.stderr).strip()}"
        )
    found: list[Violation] = []
    for text in (done.stdout + done.stderr).splitlines():
        if not text.strip():
            continue
        match = _LINE.match(text)
        if match is None:
            raise ToolFailureError(f"unrecognized pydoclint output: {text}")
        found.append(
            Violation(match["where"], int(match["line"]), match["code"], match["text"])
        )
    if bool(found) != (done.returncode == 1):
        raise ToolFailureError(
            f"pydoclint exited {done.returncode} with {len(found)} findings"
        )
    return found


def main(argv: list[str] | None = None) -> int:
    """Check the paths and return the exit status."""
    parser = argparse.ArgumentParser(prog="docstring_gate")
    parser.add_argument("paths", nargs="*", default=["src"])
    args = parser.parse_args(argv)
    try:
        found = violations(args.paths)
    except ToolFailureError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    failing = [v for v in found if v.fails()]
    for violation in failing:
        sys.stdout.write(violation.render() + "\n")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
