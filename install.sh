#!/bin/sh
# Install oo-ratchet — quality ratchets for Python packages, and its Claude Code plugin.
# Usage: curl -fsSL https://raw.githubusercontent.com/punt-labs/python-oo-ratchet/<SHA>/install.sh | sh
#        ... | sh -s -- --no-plugin      (CLI only; also OO_RATCHET_NO_PLUGIN=1)
set -eu

usage() {
  printf 'Usage: install.sh [--no-plugin] [-h|--help]\n'
  printf '  --no-plugin  install only the oo-ratchet CLI, not the Claude Code plugin\n'
  printf '  OO_RATCHET_NO_PLUGIN=1 does the same.\n'
}

NO_PLUGIN=0
if [ "${OO_RATCHET_NO_PLUGIN:-}" = "1" ]; then
  NO_PLUGIN=1
fi
while [ "$#" -gt 0 ]; do
  case "$1" in
    --no-plugin) NO_PLUGIN=1 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'install.sh: unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

# --- Colors (disabled when not a terminal) ---
if [ -t 1 ]; then
  BOLD='\033[1m' GREEN='\033[32m' YELLOW='\033[33m' NC='\033[0m'
else
  BOLD='' GREEN='' YELLOW='' NC=''
fi

info() { printf '%b▶%b %s\n' "$BOLD" "$NC" "$1"; }
ok()   { printf '  %b✓%b %s\n' "$GREEN" "$NC" "$1"; }
warn() { printf '  %b!%b %s\n' "$YELLOW" "$NC" "$1"; }
fail() { printf '  %b✗%b %s\n' "$YELLOW" "$NC" "$1"; exit 1; }

PACKAGE="punt-oo-ratchet"
VERSION="0.18.0"
BINARY="oo-ratchet"

# --- Step 1: uv ---

info "Checking uv..."

if command -v uv >/dev/null 2>&1; then
  ok "uv already installed"
else
  info "Installing uv..."
  curl --proto '=https' --tlsv1.2 -LsSf https://astral.sh/uv/install.sh | sh
  if [ -f "$HOME/.local/bin/env" ]; then
    # shellcheck source=/dev/null
    . "$HOME/.local/bin/env"
  elif [ -f "$HOME/.cargo/env" ]; then
    # shellcheck source=/dev/null
    . "$HOME/.cargo/env"
  fi
  export PATH="$HOME/.local/bin:$PATH"
  if ! command -v uv >/dev/null 2>&1; then
    fail "uv install succeeded but 'uv' not found on PATH. Restart your shell and re-run."
  fi
  ok "uv installed"
fi

# --- Step 2: Python 3.13+ ---

info "Checking Python..."

PYTHON_FLAG=""
HAVE_PYTHON=0
# macOS ships a python3 stub that exits non-zero until the Command Line Tools
# are installed; under set -e a bare substitution would kill the run silently.
if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys' 2>/dev/null; then
  PY_MAJOR=$(python3 -c 'import sys; print(sys.version_info.major)')
  PY_MINOR=$(python3 -c 'import sys; print(sys.version_info.minor)')
  if [ "$PY_MAJOR" -gt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -ge 13 ]; }; then
    ok "Python ${PY_MAJOR}.${PY_MINOR}"
    HAVE_PYTHON=1
  fi
fi

if [ "$HAVE_PYTHON" = "0" ]; then
  info "Installing Python 3.13 via uv..."
  uv python install 3.13 || fail "Failed to install Python 3.13"
  ok "Python 3.13 (uv-managed)"
  PYTHON_FLAG="--python 3.13"
fi

# --- Step 3: oo-ratchet ---

info "Installing $PACKAGE..."

# shellcheck disable=SC2086
uv tool install --force --no-build $PYTHON_FLAG "$PACKAGE==$VERSION" || fail "Failed to install $PACKAGE==$VERSION"
ok "$PACKAGE==$VERSION installed"

# The binary this run installed must be the one verified and run, not an
# older copy earlier on PATH. uv alone knows where it put it (UV_TOOL_BIN_DIR,
# XDG_BIN_HOME, and XDG_DATA_HOME all move it), so ask uv rather than assume.
UV_BIN_DIR=$(uv tool dir --bin) || fail "'uv tool dir --bin' failed; cannot locate the installed '$BINARY'; upgrade uv (uv self update)"
# An empty answer would put the current directory first on PATH.
[ -n "$UV_BIN_DIR" ] || fail "'uv tool dir --bin' printed nothing; cannot locate the installed '$BINARY'"
export PATH="$UV_BIN_DIR:$PATH"
if ! command -v "$BINARY" >/dev/null 2>&1; then
  fail "$PACKAGE installed but '$BINARY' not found on PATH"
fi

ok "$BINARY $(command -v "$BINARY")"

# --- Step 4: Claude Code plugin (optional) ---

# One decision, made here: skip the plugin on --no-plugin, on
# OO_RATCHET_NO_PLUGIN exactly 1, or when claude or git is not installed.
SKIP_PLUGIN=0
SKIP_REASON=""
if [ "$NO_PLUGIN" = "1" ]; then
  SKIP_PLUGIN=1
  SKIP_REASON="CLI only was asked for"
elif ! command -v claude >/dev/null 2>&1; then
  SKIP_PLUGIN=1
  SKIP_REASON="Claude Code ('claude') not found"
elif ! command -v git >/dev/null 2>&1; then
  SKIP_PLUGIN=1
  SKIP_REASON="'git' not found"
fi

# Either install command failing fails the run, after doctor has reported.
PLUGIN_RC=0
CLI_RC=0
if [ "$SKIP_PLUGIN" = "1" ]; then
  "$BINARY" install --no-plugin || CLI_RC=$?
else
  info "Setting up Claude Code plugin..."
  "$BINARY" install || PLUGIN_RC=$?
fi

# --- Step 5: Verify ---

info "Verifying installation..."
printf '\n'
doctor_rc=0
"$BINARY" doctor || doctor_rc=$?
printf '\n'

# --- Done ---

FAILED=""
if [ "$CLI_RC" -ne 0 ]; then
  FAILED="'$BINARY install --no-plugin' failed (see above)"
fi
if [ "$PLUGIN_RC" -ne 0 ]; then
  FAILED="the Claude Code plugin did not install (see above); retry with: $BINARY install"
fi
if [ "$doctor_rc" -ne 0 ]; then
  warn "$BINARY installed but doctor reported issues (see above)"
  printf '  Fix the issues above, then run: %s doctor\n\n' "$BINARY"
  FAILED="${FAILED:+$FAILED; }$BINARY doctor reported issues"
fi

if [ -n "$FAILED" ]; then
  printf 'install.sh: failed: %s\n' "$FAILED" >&2
  exit 1
fi

if [ "$SKIP_PLUGIN" = "1" ]; then
  printf '%b%b%s CLI installed and working; plugin skipped (%s).%b\n' "$GREEN" "$BOLD" "$BINARY" "$SKIP_REASON" "$NC"
  printf '  Add the Claude Code plugin later with: %s install\n\n' "$BINARY"
else
  printf '%b%b%s is ready!%b\n\n' "$GREEN" "$BOLD" "$PACKAGE" "$NC"
fi
