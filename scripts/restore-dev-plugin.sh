#!/usr/bin/env bash
set -euo pipefail

# `punt release` runs this after publishing, to undo release-plugin.sh.
# oo-ratchet's plugin has no dev/prod swap, so there is nothing to restore.
echo "oo-ratchet plugin has no dev/prod swap; nothing to restore"
