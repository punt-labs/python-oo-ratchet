"""Portable tool enablement and shared permission safeguards for this repository."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from tests.programs import program

ROOT = Path(__file__).resolve().parent.parent
# The enabled tools; CLAUDE.md imports each one's guide, in this order.
GUIDES = ("beadle", "biff", "ethos", "lux", "punt", "quarry", "vox", "z-spec")
NOTIFY = ROOT / ".github/workflows/biff-notify.yml"
RELAY_URL = "tls://biff-relay.punt-labs.com:4222"
RELAY_KEY_REF = "${{ secrets.BIFF_RELAY_TOKEN }}"
PUSH_ONLY = "github.event.workflow_run.event == 'push'"
NOTIFY_IF = f"github.event.workflow_run.conclusion == 'failure' && {PUSH_ONLY}"
# The send command's leading words, the release pin included.
SEND = (
    *("uvx", "--from", "punt-biff==1.26.0", "biff"),
    *("--user", "github-actions", "wall"),
)
# The canonical shared deny set from punt-kit/standards/permissions.md and
# the workspace's .bin/health/claude-permissions.py. No parent checkout is needed.
REQUIRED_DENY = {
    "Bash(*DESTROY_OK*)",
    "Bash(curl:*)",
    "Bash(dd:*)",
    "Bash(declare -*)",
    "Bash(declare)",
    "Bash(direnv allow:*)",
    "Bash(env:*)",
    "Bash(export -*)",
    "Bash(export)",
    "Bash(find / *)",
    "Bash(ftp:*)",
    "Bash(make --directory*)",
    "Bash(make --eval*)",
    "Bash(make --file*)",
    "Bash(make -C*)",
    "Bash(make -E*)",
    "Bash(make -f*)",
    "Bash(nc:*)",
    "Bash(ncat:*)",
    "Bash(netcat:*)",
    "Bash(printenv:*)",
    "Bash(rm -rf /:*)",
    "Bash(rm -rf ~:*)",
    "Bash(set)",
    "Bash(socat:*)",
    "Bash(ssh:*)",
    "Bash(su:*)",
    "Bash(sudo:*)",
    "Bash(telnet:*)",
    "Bash(tftp:*)",
    "Bash(typeset -*)",
    "Bash(typeset)",
    "Bash(wget:*)",
    "Edit(.env)",
}


def test_shared_settings_include_the_canonical_denies() -> None:
    data = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    permissions = cast("dict[str, list[str]]", data["permissions"])
    assert set(permissions["deny"]) >= REQUIRED_DENY
    for entries in permissions.values():
        assert len(entries) == len(set(entries)), "duplicate permission entry"


def _assert_guide_imports(text: str) -> None:
    imports = [f"@.punt-labs/{tool}/CLAUDE.md" for tool in GUIDES]
    actual = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith("@.punt-labs/")
    ]
    assert actual == imports
    assert "\n".join(imports) in text
    assert text.index(imports[-1]) < text.index("## OpenWiki")
    assert text.count("@AGENTS.md") == 1


def test_all_tool_guides_are_imported_once_in_one_alphabetical_block() -> None:
    _assert_guide_imports((ROOT / "CLAUDE.md").read_text(encoding="utf-8"))
    assert (ROOT / "AGENTS.md").is_file()


def test_the_import_guard_rejects_a_duplicate_with_trailing_whitespace() -> None:
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    with pytest.raises(AssertionError):
        _assert_guide_imports(text + "\n@.punt-labs/biff/CLAUDE.md \n")


def test_the_import_guard_rejects_an_import_after_the_block() -> None:
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    line = "@.punt-labs/z-spec/CLAUDE.md\n"
    with pytest.raises(AssertionError):
        _assert_guide_imports(text.replace(line, "") + line)


@pytest.mark.parametrize("tool", GUIDES)
def test_each_enabled_tool_has_its_guide_and_enablement_marker(tool: str) -> None:
    folder = ROOT / ".punt-labs" / tool
    assert (folder / "CLAUDE.md").is_file()
    assert (folder / "enabled").is_file()


def _assert_no_relay_credentials(config: str) -> None:
    assert not re.search(
        r"(?i)\b(?:auth|token|password|secret|credentials|nkeys_seed)[\"']?\s*:",
        config,
    )
    urls = re.findall(r"tls://[^\s\"'\]}]+", config)
    assert urls == [RELAY_URL]


@pytest.mark.parametrize(
    "config",
    [
        "relay: {auth: {token: DUMMY_NOT_A_SECRET}}",
        f"relay:\n  url: {RELAY_URL}?token=DUMMY",
        "relay:\n  url: tls://user:DUMMY@biff-relay.punt-labs.com:4222",
    ],
)
def test_the_relay_guard_rejects_embedded_credentials(config: str) -> None:
    with pytest.raises(AssertionError):
        _assert_no_relay_credentials(config)


def _assert_relay_config(config: str) -> None:
    data = cast("dict[str, Any]", yaml.safe_load(config))
    assert data["enabled"] is True
    relay = cast("dict[str, Any]", data["relay"])
    assert relay["url"] == RELAY_URL
    assert relay["tls_handshake_first"] is True
    assert relay["allow_env_override"] is True
    _assert_no_relay_credentials(config)


def test_biff_uses_the_workspace_relay_without_an_embedded_token() -> None:
    config = ROOT / ".punt-labs/biff/config.yaml"
    _assert_relay_config(config.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "config",
    [
        (
            f"enabled: false\nrelay:\n  url: {RELAY_URL}\n"
            "  tls_handshake_first: true\n  allow_env_override: true\n"
        ),
        (
            f"enabled: true\nrelay:\n  url: {RELAY_URL}\n"
            "  tls_handshake_first: true\n  # allow_env_override: true\n"
        ),
    ],
)
def test_the_relay_config_guard_rejects_disabled_or_commented_settings(
    config: str,
) -> None:
    with pytest.raises((AssertionError, KeyError)):
        _assert_relay_config(config)


def test_quarry_delete_prompts() -> None:
    data = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    assert "mcp__quarry__delete" in data["permissions"]["ask"]


def test_beadle_retains_unchecked_signature_guidance() -> None:
    text = (ROOT / ".punt-labs/beadle/CLAUDE.md").read_text(encoding="utf-8")
    assert "present-but-unchecked signature" in text
    assert "`verify_signature`" in text


Workflow = dict[Any, Any]


def _load_workflow(text: str) -> Workflow:
    data = yaml.safe_load(text)
    assert isinstance(data, dict)
    return data


def _trigger(workflow: Workflow) -> dict[str, Any]:
    # PyYAML reads a bare `on` key as the boolean True (YAML 1.1); a quoted
    # 'on' stays a string. GitHub Actions reads both as the trigger.
    on = workflow.get("on", workflow.get(True))
    assert isinstance(on, dict), "the workflow has no `on` trigger"
    return cast("dict[str, Any]", on["workflow_run"])


def _command(step: dict[str, Any]) -> list[str]:
    """Split a step's ``run`` as the shell does, dropping comments."""
    return shlex.split(str(step.get("run", "")), comments=True)


def _notify_job_and_step(
    workflow: Workflow,
) -> tuple[dict[str, Any], int]:
    """Return the one job that runs the pinned ``biff wall``, and the step's index."""
    found = [
        (job, index)
        for job in cast("dict[str, dict[str, Any]]", workflow["jobs"]).values()
        for index, step in enumerate(cast("list[dict[str, Any]]", job["steps"]))
        if _command(step)[: len(SEND)] == list(SEND)
    ]
    assert len(found) == 1, "expected exactly one pinned biff wall step"
    return found[0]


def _assert_notification_contract(text: str) -> None:
    workflow = _load_workflow(text)
    trigger = _trigger(workflow)
    assert set(cast("list[str]", trigger["workflows"])) == {"CI", "Release"}
    job, send_at = _notify_job_and_step(workflow)
    steps = cast("list[dict[str, Any]]", job["steps"])
    # The whole condition, so no `||` branch can admit a non-push run.
    assert " ".join(str(job["if"]).split()) == NOTIFY_IF
    # The token reaches only the step that sends the notification.
    holders = [i for i, s in enumerate(steps) if "BIFF_RELAY_TOKEN" in s.get("env", {})]
    assert holders == [send_at]
    assert steps[send_at]["env"]["BIFF_RELAY_TOKEN"] == RELAY_KEY_REF
    assert "BIFF_RELAY_TOKEN" not in job.get("env", {})
    assert "BIFF_RELAY_TOKEN" not in workflow.get("env", {})
    # One checkout of this repository's default branch, before the send.
    checkouts = [
        i
        for i, s in enumerate(steps)
        if str(s.get("uses", "")).startswith("actions/checkout@")
    ]
    assert len(checkouts) == 1
    assert checkouts[0] < send_at
    settings = cast("dict[str, Any]", steps[checkouts[0]]["with"])
    assert "repository" not in settings
    assert settings["ref"] == "${{ github.event.repository.default_branch }}"
    assert settings["persist-credentials"] is False


def test_biff_notifies_from_one_step_with_a_scoped_token_and_pinned_release() -> None:
    _assert_notification_contract(NOTIFY.read_text("utf-8"))


def test_the_workflow_guard_accepts_a_quoted_on_key() -> None:
    workflow = _load_workflow(NOTIFY.read_text("utf-8"))
    quoted = {("on" if key is True else key): value for key, value in workflow.items()}
    text = yaml.safe_dump(quoted, sort_keys=False)
    assert "'on':" in text
    _assert_notification_contract(text)


# Each weakener edits the parsed live workflow and returns it as YAML text, so
# reformatting the workflow file needs no change here. Where the weakness is a
# setting left only in a comment, the comment carries the removed setting.


def _dump(workflow: Workflow, comment: str = "") -> str:
    text = yaml.safe_dump(workflow, sort_keys=False)
    return f"# {comment}\n{text}" if comment else text


def _job(workflow: Workflow) -> dict[str, Any]:
    return cast("dict[str, Any]", workflow["jobs"]["notify"])


def _steps(workflow: Workflow) -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", _job(workflow)["steps"])


def _send(workflow: Workflow) -> dict[str, Any]:
    return next(s for s in _steps(workflow) if "run" in s)


def _checkout(workflow: Workflow) -> dict[str, Any]:
    return next(
        s
        for s in _steps(workflow)
        if str(s.get("uses", "")).startswith("actions/checkout@")
    )


def _removed_token(workflow: Workflow) -> str:
    del _send(workflow)["env"]["BIFF_RELAY_TOKEN"]
    return _dump(workflow)


def _commented_token(workflow: Workflow) -> str:
    del _send(workflow)["env"]["BIFF_RELAY_TOKEN"]
    return _dump(workflow, f"BIFF_RELAY_TOKEN: {RELAY_KEY_REF}")


def _moved_token(workflow: Workflow) -> str:
    del _send(workflow)["env"]["BIFF_RELAY_TOKEN"]
    _job(workflow)["env"] = {"BIFF_RELAY_TOKEN": RELAY_KEY_REF}
    return _dump(workflow)


def _copied_token(workflow: Workflow) -> str:
    _checkout(workflow)["env"] = {"BIFF_RELAY_TOKEN": RELAY_KEY_REF}
    return _dump(workflow)


def _no_coverage(workflow: Workflow) -> str:
    _trigger(workflow)["workflows"] = []
    return _dump(workflow)


def _commented_pin(workflow: Workflow) -> str:
    send = _send(workflow)
    send["run"] = str(send["run"]).replace("punt-biff==1.26.0", "punt-biff")
    return _dump(workflow, "uvx --from punt-biff==1.26.0 biff")


def _credentials_kept(workflow: Workflow) -> str:
    _checkout(workflow)["with"]["persist-credentials"] = True
    return _dump(workflow, "persist-credentials: false")


def _commented_push_filter(workflow: Workflow) -> str:
    _job(workflow)["if"] = "github.event.workflow_run.conclusion == 'failure'"
    return _dump(workflow, PUSH_ONLY)


def _widened_push_filter(workflow: Workflow) -> str:
    job = _job(workflow)
    job["if"] = f"github.event.workflow_run.event == 'pull_request' || {job['if']}"
    return _dump(workflow)


def _checkout_after_send(workflow: Workflow) -> str:
    steps = _steps(workflow)
    checkout = _checkout(workflow)
    steps.remove(checkout)
    steps.append(checkout)
    return _dump(workflow)


def _checkout_of_another_repository(workflow: Workflow) -> str:
    _checkout(workflow)["with"]["repository"] = "someone/else"
    return _dump(workflow)


def _wall_only_in_a_comment(workflow: Workflow) -> str:
    send = _send(workflow)
    send["run"] = str(send["run"]).replace(" wall ", " who ", 1) + " # wall"
    return _dump(workflow)


def _wall_as_an_argument(workflow: Workflow) -> str:
    send = _send(workflow)
    send["run"] = str(send["run"]).replace(" wall ", " write wall ", 1)
    return _dump(workflow)


@pytest.mark.parametrize(
    "weaken",
    [
        _removed_token,
        _commented_token,
        _moved_token,
        _copied_token,
        _no_coverage,
        _commented_pin,
        _credentials_kept,
        _commented_push_filter,
        _widened_push_filter,
        _checkout_after_send,
        _checkout_of_another_repository,
        _wall_only_in_a_comment,
        _wall_as_an_argument,
    ],
)
def test_the_workflow_guard_rejects_a_weakened_notify_step(
    weaken: Callable[[Workflow], str],
) -> None:
    live = _load_workflow(NOTIFY.read_text("utf-8"))
    weakened = weaken(_load_workflow(NOTIFY.read_text("utf-8")))
    assert _load_workflow(weakened) != live
    with pytest.raises((AssertionError, KeyError)):
        _assert_notification_contract(weakened)


def _workflow_names(folder: Path) -> set[str]:
    paths = [*folder.glob("*.yml"), *folder.glob("*.yaml")]
    names = {_load_workflow(p.read_text("utf-8")).get("name") for p in paths}
    return {name for name in names if isinstance(name, str)}


def test_workflow_names_include_yaml_files(tmp_path: Path) -> None:
    (tmp_path / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    (tmp_path / "release.yaml").write_text("name: Release\n", encoding="utf-8")
    assert _workflow_names(tmp_path) == {"CI", "Release"}


def test_biff_only_watches_workflows_that_ship_in_this_repository() -> None:
    trigger = cast("dict[str, Any]", _load_workflow(NOTIFY.read_text("utf-8"))[True])
    watched = cast("list[str]", trigger["workflow_run"]["workflows"])
    assert set(watched) <= _workflow_names(NOTIFY.parent)


def _git(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git with no system, global or user configuration of the caller."""
    home.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    return subprocess.run(
        [program("git"), "-c", "core.excludesFile=", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _check_ignore(tmp_path: Path, path: str) -> subprocess.CompletedProcess[str]:
    """Measure ``path`` against only this repository's checked-in ignore rules."""
    repo = tmp_path / "repo"
    biff = repo / ".punt-labs/biff"
    biff.mkdir(parents=True)
    shutil.copyfile(ROOT / ".gitignore", repo / ".gitignore")
    source = ROOT / ".punt-labs/biff/.gitignore"
    if source.is_file():
        shutil.copyfile(source, biff / ".gitignore")
    home = tmp_path / "home"
    init = _git(home, "init", "-q", "--template=", str(repo))
    assert init.returncode == 0, init.stderr
    return _git(home, "-C", str(repo), "check-ignore", "--no-index", path)


@pytest.mark.parametrize(
    "path", [".punt-labs/vox/vox.md", ".claude/agents/reviewer.md"]
)
def test_shared_settings_and_generated_agents_remain_trackable(
    path: str, tmp_path: Path
) -> None:
    result = _check_ignore(tmp_path, path)
    assert result.returncode == 1, f"ignored: {path}: {result.stdout}{result.stderr}"


@pytest.mark.parametrize(
    "path",
    [
        ".claude/settings.local.json",
        ".envrc.local",
        ".tmp/scratch.txt",
        ".punt-labs/local/ethos/trace/event.json",
        ".punt-labs/biff/config.local.yaml",
        ".punt-labs/quarry/captures/session.json",
    ],
)
def test_local_configuration_and_runtime_paths_are_ignored(
    path: str, tmp_path: Path
) -> None:
    result = _check_ignore(tmp_path, path)
    assert result.returncode == 0, f"not ignored: {path}: {result.stderr}"


def test_ignore_checks_disregard_the_callers_git_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    excludes = tmp_path / "global-ignore"
    excludes.write_text("*\n", encoding="utf-8")
    config = tmp_path / "global-config"
    config.write_text(f"[core]\n\texcludesFile = {excludes}\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "0")
    result = _check_ignore(tmp_path / "check", ".punt-labs/vox/vox.md")
    assert result.returncode == 1, result.stdout + result.stderr
