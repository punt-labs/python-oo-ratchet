"""Portable tool enablement and shared permission safeguards for this repository."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import cast

import pytest

ROOT = Path(__file__).resolve().parent.parent
GUIDES = ("beadle", "biff", "ethos", "punt", "quarry", "vox", "z-spec")
REQUIRED_ALLOW = {
    "Bash(vox:*)",
    "Bash(lux:*)",
    "Bash(beadle-email:*)",
    "mcp__plugin_lux_lux__*",
    "mcp__plugin_beadle_email__*",
}
# The canonical shared deny set from punt-kit/standards/permissions.md and
# the workspace's .bin/health/claude-permissions.py. No parent checkout is needed.
REQUIRED_DENY = {
    "Bash(*DESTROY_OK*)",
    "Bash(curl:*)",
    "Bash(dd:*)",
    "Bash(declare -*)",
    "Bash(declare)",
    "Bash(direnv allow:*)",
    "Bash(env)",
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
    "Bash(printenv)",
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


def test_shared_settings_include_the_approved_allows_and_canonical_denies() -> None:
    data = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    permissions = cast("dict[str, list[str]]", data["permissions"])
    assert set(permissions["allow"]) >= REQUIRED_ALLOW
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


@pytest.mark.parametrize("tool", GUIDES)
def test_each_imported_tool_has_its_guide_and_enablement_marker(tool: str) -> None:
    folder = ROOT / ".punt-labs" / tool
    assert (folder / "CLAUDE.md").is_file()
    assert (folder / "enabled").is_file()


def _assert_no_relay_credentials(config: str) -> None:
    assert not re.search(
        r"(?i)\b(?:auth|token|password|secret|credentials|nkeys_seed)[\"']?\s*:",
        config,
    )
    urls = re.findall(r"tls://[^\s\"'\]}]+", config)
    assert urls == ["tls://biff-relay.punt-labs.com:4222"]


@pytest.mark.parametrize(
    "config",
    [
        "relay: {auth: {token: DUMMY_NOT_A_SECRET}}",
        "relay:\n  url: tls://biff-relay.punt-labs.com:4222?token=DUMMY",
        "relay:\n  url: tls://user:DUMMY@biff-relay.punt-labs.com:4222",
    ],
)
def test_the_relay_guard_rejects_embedded_credentials(config: str) -> None:
    with pytest.raises(AssertionError):
        _assert_no_relay_credentials(config)


def test_quarry_delete_prompts_for_both_server_names() -> None:
    data = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
    asked = data["permissions"]["ask"]
    assert "mcp__quarry__delete" in asked
    assert "mcp__plugin_quarry_quarry__delete" in asked


def test_the_repository_keeps_its_issue_first_policy() -> None:
    text = " ".join((ROOT / "CLAUDE.md").read_text(encoding="utf-8").split())
    assert "This repository requires a Linear issue even for T4 work" in text


def test_beadle_retains_unchecked_signature_guidance() -> None:
    text = (ROOT / ".punt-labs/beadle/CLAUDE.md").read_text(encoding="utf-8")
    assert "present-but-unchecked signature" in text
    assert "`verify_signature`" in text


def test_repository_review_policy_has_precedence_over_deposited_guides() -> None:
    text = " ".join((ROOT / "CLAUDE.md").read_text(encoding="utf-8").split())
    assert "docs/WORKFLOW.md controls local review" in text
    assert "including its small-diff exception and five-round limit" in text


@pytest.mark.parametrize(
    "path", [".punt-labs/vox/vox.md", ".claude/agents/reviewer.md"]
)
def test_shared_settings_and_generated_agents_remain_trackable(
    path: str, tmp_path: Path
) -> None:
    shutil.copyfile(ROOT / ".gitignore", tmp_path / ".gitignore")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    result = subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "check-ignore",
            "--no-index",
            path,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1


def _assert_notification_contract(workflow: str) -> None:
    assert re.search(
        r"(?m)^\s+BIFF_RELAY_TOKEN: \$\{\{ secrets\.BIFF_RELAY_TOKEN \}\}\s*$",
        workflow,
    )
    match = re.search(r"workflows:\s*(\[[^\n]*\])", workflow)
    assert match is not None
    watched: list[str] = json.loads(match[1])
    assert set(watched) == {"CI", "Release"}


@pytest.mark.parametrize("broken", ["token", "coverage"])
def test_notification_guard_rejects_removed_credentials_or_coverage(
    broken: str,
) -> None:
    workflow = (ROOT / ".github/workflows/biff-notify.yml").read_text("utf-8")
    if broken == "token":
        workflow = workflow.replace(
            "          BIFF_RELAY_TOKEN: ${{ secrets.BIFF_RELAY_TOKEN }}\n", ""
        )
    else:
        workflow = workflow.replace('workflows: ["CI", "Release"]', "workflows: []")
    with pytest.raises(AssertionError):
        _assert_notification_contract(workflow)


def test_biff_installs_a_pinned_release_in_the_token_step() -> None:
    workflow = (ROOT / ".github/workflows/biff-notify.yml").read_text("utf-8")
    assert "uvx --from punt-biff==1.26.0 biff" in workflow


def test_biff_ci_uses_the_workspace_network_relay_without_an_embedded_token() -> None:
    config = (ROOT / ".punt-labs/biff/config.yaml").read_text(encoding="utf-8")
    assert "url: tls://biff-relay.punt-labs.com:4222" in config
    assert "tls_handshake_first: true" in config
    assert "allow_env_override: true" in config
    _assert_no_relay_credentials(config)
    workflow = (ROOT / ".github/workflows/biff-notify.yml").read_text("utf-8")
    _assert_notification_contract(workflow)
    assert "ref: ${{ github.event.repository.default_branch }}" in workflow
    assert "github.event.workflow_run.event == 'push'" in workflow
    assert "github.event.workflow_run.event == 'workflow_dispatch'" in workflow
    assert (
        "github.event.workflow_run.head_repository.full_name == github.repository"
        in workflow
    )
    assert "persist-credentials: false" in workflow


def test_biff_only_watches_workflows_that_ship_in_this_repository() -> None:
    folder = ROOT / ".github/workflows"
    workflow = (folder / "biff-notify.yml").read_text(encoding="utf-8")
    match = re.search(r"workflows:\s*(\[[^\n]+\])", workflow)
    assert match is not None
    watched: list[str] = json.loads(match[1])
    names = {
        name
        for path in folder.glob("*.yml")
        for name in re.findall(r"^name:\s*(.+)$", path.read_text("utf-8"), re.MULTILINE)
    }
    assert set(watched) <= names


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
    shutil.copyfile(ROOT / ".gitignore", tmp_path / ".gitignore")
    biff = tmp_path / ".punt-labs/biff"
    biff.mkdir(parents=True)
    source = ROOT / ".punt-labs/biff/.gitignore"
    if source.is_file():
        shutil.copyfile(source, biff / ".gitignore")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    result = subprocess.run(
        ["git", "-C", str(tmp_path), "check-ignore", "--no-index", path],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"not ignored: {path}: {result.stderr}"
