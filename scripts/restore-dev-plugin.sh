#!/usr/bin/env bash
set -euo pipefail

# `punt release` runs this after publishing, to undo release-plugin.sh.
# oo-ratchet's plugin has no dev/prod swap, so there is nothing to restore. If
# the plugin gains a -dev name or -dev commands this script fails, because a
# restore would then be needed and nothing here does one.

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
  echo "error: plugin name '${name}' ends in -dev; this script does no restore" >&2
  exit 1
fi

dev_commands="$(find "$COMMANDS_DIR" -name '*-dev.md' -print)"
if [[ -n "$dev_commands" ]]; then
  echo "error: -dev commands exist; this script restores none:" >&2
  echo "$dev_commands" >&2
  exit 1
fi

echo "oo-ratchet plugin has no dev/prod swap; nothing to restore"
