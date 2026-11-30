#!/usr/bin/env bash
set -euo pipefail

# `punt release` runs this before tagging a project that has a plugin and a CLI.
# oo-ratchet's plugin ships under its production name (no -dev suffix) and has
# no -dev commands, so there is nothing to swap. If that stops being true this
# script fails, because a swap would then be needed and nothing here does one.

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLUGIN_JSON="${REPO_ROOT}/plugin/.claude-plugin/plugin.json"
COMMANDS_DIR="${REPO_ROOT}/plugin/commands"

[[ -f "$PLUGIN_JSON" ]] || {
  echo "error: $PLUGIN_JSON missing" >&2
  exit 1
}
[[ -d "$COMMANDS_DIR" ]] || {
  echo "error: $COMMANDS_DIR missing" >&2
  exit 1
}

name="$(python3 -c "import json, sys; print(json.load(open(sys.argv[1]))['name'])" "$PLUGIN_JSON")"
if [[ "$name" == *-dev ]]; then
  echo "error: plugin name '${name}' ends in -dev; this script does no swap" >&2
  exit 1
fi

dev_commands="$(find "$COMMANDS_DIR" -name '*-dev.md' -print)"
if [[ -n "$dev_commands" ]]; then
  echo "error: -dev commands exist; this script removes none:" >&2
  echo "$dev_commands" >&2
  exit 1
fi

echo "oo-ratchet plugin has no dev/prod swap; nothing to do"
