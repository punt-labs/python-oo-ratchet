"""The two waits end: on success, on a broken check, and at their time limit."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "waits.py"


def _wait(*args: str, path: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if path is not None:
        env["PATH"] = f"{path}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        env=env,
    )


def _gh(directory: Path, body: str) -> Path:
    """Install a stand-in ``gh`` whose behaviour is ``body``."""
    stub = directory / "gh"
    stub.write_text(f"#!{sys.executable}\nimport sys, time\n{body}\n")
    stub.chmod(0o755)
    return directory


def test_quiet_returns_once_the_load_is_under_the_limit() -> None:
    run = _wait("quiet", "1000000")
    assert run.returncode == 0, run.stderr
    assert "load" in run.stdout


def test_quiet_gives_up_at_its_time_limit() -> None:
    run = _wait("quiet", "0", "--minutes", "0", "--poll", "0")
    assert run.returncode == 1
    assert "still at or over 0" in run.stderr


def test_quiet_refuses_a_limit_that_is_not_a_number() -> None:
    run = _wait("quiet", "abc")
    assert run.returncode == 2


def test_checks_reports_the_verdict_of_gh(tmp_path: Path) -> None:
    run = _wait("checks", "7", path=_gh(tmp_path, "print(sys.argv[1:]); sys.exit(8)"))
    assert run.returncode == 8
    assert "'checks', '7', '--watch'" in run.stdout


def test_checks_waits_for_checks_to_be_registered(tmp_path: Path) -> None:
    flag = tmp_path / "asked"
    body = (
        f"import pathlib\nflag = pathlib.Path({str(flag)!r})\n"
        "if not flag.exists():\n"
        "    flag.touch()\n"
        "    sys.exit('no checks reported on the branch')\n"
        "print('check pass')"
    )
    run = _wait("checks", "7", "--poll", "0", path=_gh(tmp_path, body))
    assert run.returncode == 0, run.stderr
    assert "check pass" in run.stdout


def test_checks_gives_up_at_its_time_limit(tmp_path: Path) -> None:
    stub = _gh(tmp_path, "time.sleep(30)")
    run = _wait("checks", "7", "--minutes", "0.02", path=stub)
    assert run.returncode == 1
    assert "gave up" in run.stderr
