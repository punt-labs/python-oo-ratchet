"""Prove an installed ``oo-ratchet`` gates a sample project, not just that it starts.

The release job, the post-release job and pull requests run this against the
installed package. A file missing from the wheel fails here. Standard library
only, because it runs on a bare runner.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final

_SOUND: Final = '''"""A sample shop."""

from __future__ import annotations
'''
_WORSE: Final = '''"""A sample shop."""


class Cart:
    def __init__(self) -> None:
        self.items = []
'''
_GIT: Final = (
    "git",
    "-c",
    "user.name=smoke",
    "-c",
    "user.email=smoke@example.invalid",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "core.hooksPath=",
)
_CHECK: Final = ("oo", "check", "src/shop", "--base-ref", "HEAD")


class SmokeError(Exception):
    """The installed command did not do what a working one does."""


@dataclass(frozen=True, slots=True)
class SampleProject:
    """A throwaway repository, its own home, and the command under test."""

    command: str
    root: Path

    def run(self) -> None:
        """Record a baseline, pass a sound tree, refuse a worse one, print the guide.

        Raises:
            SmokeError: When a step exits or prints other than a working install.
        """
        package = self._repository / "src" / "shop" / "__init__.py"
        package.parent.mkdir(parents=True)
        (self.root / "home").mkdir()
        package.write_text(_SOUND, encoding="utf-8")
        self._git("init", "-q")
        self._expect(0, "oo", "update", "src/shop")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "baseline")
        self._expect(0, *_CHECK)
        package.write_text(_WORSE, encoding="utf-8")
        if "REGRESSED" not in self._expect(1, *_CHECK):
            raise SmokeError("the gate failed without naming a regression")
        # The guide is a data file in the wheel, read only by this verb.
        if "GOAL" not in self._expect(0, "goal", "guide"):
            raise SmokeError("goal guide printed no guide")

    @property
    def _repository(self) -> Path:
        return self.root / "repo"

    @property
    def _environment(self) -> dict[str, str]:
        kept = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("GIT_", "GITHUB_"))
        }
        return {**kept, "HOME": str(self.root / "home")}

    def _git(self, *args: str) -> None:
        subprocess.run(
            [*_GIT, *args], cwd=self._repository, env=self._environment, check=True
        )

    def _expect(self, status: int, *args: str) -> str:
        done = subprocess.run(
            [self.command, *args],
            cwd=self._repository,
            env=self._environment,
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode != status:
            raise SmokeError(
                f"oo-ratchet {' '.join(args)} exited {done.returncode}, "
                f"not {status}:\n{done.stdout}{done.stderr}"
            )
        return done.stdout


def main(argv: list[str] | None = None) -> int:
    """Run the sample project against the command named on the command line.

    Returns:
        0 when the installed command behaves, 1 when it does not.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", help="the installed oo-ratchet, a name or a path")
    name = parser.parse_args(argv).command
    found = shutil.which(name)
    if found is None:
        sys.stderr.write(f"smoke: {name} is not installed\n")
        return 1
    with tempfile.TemporaryDirectory(prefix="oo-ratchet-smoke-") as folder:
        try:
            SampleProject(str(Path(found).absolute()), Path(folder)).run()
        except SmokeError as failure:
            sys.stderr.write(f"smoke: {failure}\n")
            return 1
    sys.stdout.write("smoke: the installed oo-ratchet gates a sample project\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
