"""The checks ``oo-ratchet doctor`` makes of the machine and of one repository."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tomllib
from importlib.metadata import PackageNotFoundError, distribution, version
from pathlib import Path
from typing import cast
from urllib.parse import urlparse
from urllib.request import url2pathname

from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.statefiles import STATE_DIR, StateMigration
from oo_ratchet.core.domain.errors import IncompleteScanError, StateError
from oo_ratchet.core.domain.parsed import is_table
from oo_ratchet.setup.plugin import plugin_state
from oo_ratchet.setup.process import SystemShell

from .results import CheckResult, Status

PACKAGE = "punt-oo-ratchet"
_DIRECT_URL = "direct_url.json"
KEY_VARIABLE = "OPENAI_API_KEY"
MINIMUM_PYTHON = (3, 13)


def probe_results(root: Path) -> list[CheckResult]:
    """Look at the machine and the repository rooted at ``root``, one check at a time.

    Return every check, machine first, then the project, then the advisor.
    The machine checks run everywhere. The project checks run only where the
    root holds a ``pyproject.toml``, so ``doctor`` is as useful straight after an
    install as it is inside a repository. A check reads; it never writes or moves
    anything, and it never prints the value of a key.
    """
    found = [
        _python(),
        _package(),
        _install(),
        _git(),
        _optional("uv", "it installs and upgrades oo-ratchet"),
        _optional("claude", "the plugin's slash commands need it"),
    ]
    if (root / "pyproject.toml").is_file():
        found.extend(_project(root))
    found.append(_advisor())
    found.append(_plugin(root))
    return found


def _plugin(root: Path) -> CheckResult:
    root = _repository(root)
    outcome = plugin_state(SystemShell(cwd=root), root)
    status = Status.OK if outcome.plugin == "on" else Status.WARN
    if not outcome.ok:  # the check could not be made
        status = Status.FAIL
    return CheckResult("plugin", status, outcome.message)


def _repository(start: Path) -> Path:
    """Return the work tree holding ``start``, else ``start`` itself."""
    try:
        return GitRepo.stateless(start).root or start
    except (StateError, IncompleteScanError):
        return start


def _python() -> CheckResult:
    version = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info[:2] >= MINIMUM_PYTHON:
        return CheckResult("python", Status.OK, version)
    needed = ".".join(str(part) for part in MINIMUM_PYTHON)
    return CheckResult("python", Status.FAIL, f"{version}; needs {needed} or newer")


def _package() -> CheckResult:
    try:
        return CheckResult("oo-ratchet", Status.OK, version(PACKAGE))
    except PackageNotFoundError:
        detail = f"the {PACKAGE} package is not installed"
        return CheckResult("oo-ratchet", Status.WARN, detail)


def _install() -> CheckResult:
    """Say whether the package is an editable install, and of which checkout.

    pip records an install from a directory or a URL in ``direct_url.json``;
    a release from a package index has no such file. A dev command needs an
    editable install of its checkout, and a release on the PATH prints the
    same ``oo-ratchet goal guide``, so this is the check that tells them apart.
    """
    try:
        text = distribution(PACKAGE).read_text(_DIRECT_URL)
    except PackageNotFoundError:
        detail = f"the {PACKAGE} package is not installed"
        return CheckResult("install", Status.WARN, detail)
    if text is None:
        detail = "not editable: a release from a package index"
        return CheckResult("install", Status.OK, detail)
    try:
        return _described(json.loads(text))
    except ValueError as exc:  # bad JSON, or a URL urlparse refuses
        return _unreadable(str(exc))


def _described(parsed: object) -> CheckResult:
    if not isinstance(parsed, dict):
        return _unreadable("not a JSON object")
    fields = cast("dict[str, object]", parsed)
    url = fields.get("url")
    if not isinstance(url, str):
        return _unreadable("no url")
    info = fields.get("dir_info")
    if isinstance(info, dict) and cast("dict[str, object]", info).get("editable"):
        path = url2pathname(urlparse(url).path)
        return CheckResult("install", Status.OK, f"editable install of {path}")
    return CheckResult("install", Status.OK, f"not editable: installed from {url}")


def _unreadable(why: str) -> CheckResult:
    detail = f"{_DIRECT_URL} is unreadable: {why}"
    return CheckResult("install", Status.WARN, detail)


def _git() -> CheckResult:
    path = shutil.which("git")
    if path:
        return CheckResult("git", Status.OK, path)
    detail = "not found on PATH; the gates read the base commit with git"
    return CheckResult("git", Status.FAIL, detail)


def _optional(tool: str, why: str) -> CheckResult:
    path = shutil.which(tool)
    if path:
        return CheckResult(tool, Status.OK, path)
    return CheckResult(tool, Status.WARN, f"not found on PATH; {why}")


def _project(root: Path) -> list[CheckResult]:
    parsed, failure = _pyproject(root)
    if failure is not None:
        return [failure, _state_files(root)]
    return [
        CheckResult("pyproject", Status.OK, "pyproject.toml parsed"),
        _goal(parsed),
        _state_files(root),
    ]


def _pyproject(root: Path) -> tuple[dict[str, object], CheckResult | None]:
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
        return tomllib.loads(text), None
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return {}, CheckResult("pyproject", Status.FAIL, str(exc))


def _goal(data: dict[str, object]) -> CheckResult:
    node: object = data
    for key in ("tool", "oo-ratchet", "goal"):
        tables = node if is_table(node) else {}
        node = tables.get(key)
    goal = node if is_table(node) else {}
    checks = sorted(k for k, v in goal.items() if k != "llm" and isinstance(v, dict))
    if not checks:
        detail = "no goal tables; /oo-ratchet:setup creates them"
        return CheckResult("goal", Status.WARN, detail)
    noun = "check" if len(checks) == 1 else "checks"
    detail = f"{len(checks)} {noun}: {', '.join(checks)}"
    return CheckResult("goal", Status.OK, detail)


def _state_files(root: Path) -> CheckResult:
    legacy = StateMigration(root).legacy_files()
    if not legacy:
        detail = "none at the repository root"
        return CheckResult("state files", Status.OK, detail)
    names = ", ".join(f.legacy for f in legacy)
    detail = (
        f"legacy at the repository root: {names}; "
        f"the next gate run moves them into {STATE_DIR}/"
    )
    return CheckResult("state files", Status.WARN, detail)


def _advisor() -> CheckResult:
    if os.environ.get(KEY_VARIABLE):
        return CheckResult("advisor", Status.OK, f"{KEY_VARIABLE} is set")
    detail = (
        f"{KEY_VARIABLE} is not set; goal propose refuses, goal show does not need it"
    )
    return CheckResult("advisor", Status.WARN, detail)
