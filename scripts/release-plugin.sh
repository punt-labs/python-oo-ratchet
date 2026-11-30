#!/usr/bin/env bash
set -euo pipefail

# `punt release` runs this before tagging a project that has a plugin and a CLI.
# oo-ratchet's plugin ships under its production name (no -dev suffix) and has
# no -dev commands, so there is nothing to swap.
echo "oo-ratchet plugin has no dev/prod swap; nothing to do"
