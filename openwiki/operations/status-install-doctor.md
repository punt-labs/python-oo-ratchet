---
type: operations
title: status, install, uninstall, doctor and version
description: The oo-ratchet commands that are not gates — status reads each gate's baseline, last audit entry and the goal; install and uninstall register or remove the Claude Code plugin through `claude plugin`; doctor checks the machine; version prints the version; install.sh drives them.
tags: [status, install, plugin, doctor, operations]
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T21:56:10.703Z
sources:
  - id: openwiki-source-03ffc32a0ca502ab67c54b25
    resource: repo://install.sh
  - id: openwiki-source-3487167776443220762bb37a
    resource: repo://src/oo_ratchet/doctor/cli.py
  - id: openwiki-source-0a35193015edde948ce2df70
    resource: repo://src/oo_ratchet/doctor/probes.py
  - id: openwiki-source-7d9e6241ca19a90f230ea228
    resource: repo://src/oo_ratchet/setup/cli.py
  - id: openwiki-source-ca58f260a892f18eb8a72af1
    resource: repo://src/oo_ratchet/setup/plugin.py
  - id: openwiki-source-6d8fc462b01e7e9b93671367
    resource: repo://src/oo_ratchet/status/cli.py
  - id: openwiki-source-c70f608054ce5b4ad91ad9f8
    resource: repo://src/oo_ratchet/status/report.py
  - id: openwiki-source-9b175e8f59223bc83fb2c2fc
    resource: repo://tests/scripts/test_install.py
  - id: openwiki-source-e85006e99e996394cdfdf1eb
    resource: repo://tests/status/test_status_cli.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# status, install, uninstall, doctor and version

Next to the six gate nouns, `oo-ratchet` has five commands about the tool itself, listed under the `Installation` panel of `oo-ratchet -h`. Each is a single command with no verb. All take the global `--json`, `-v` and `-q` flags; `status`, `install`, `uninstall` and `doctor` record a usage event, `version` does not. See [The noun-verb command tree](../architecture/command-tree.md) for flags, output and exit codes.

## status

`oo-ratchet status [SRC ...]` (`status/cli.py`, `status/report.py`) prints, for each gate, its baseline size and its last audit entry, and how many goal checks are met. It writes nothing and never moves a file.

- Each gate's files are read under the root that gate uses: `oo`, `coupling` and `suppressions` take the repository of the working directory (else the working directory), `layers` the repository holding the source.
- Each file is decoded by the gate's own decoder (`BaselineFormat`, `AuditFormat`, `EdgeFormat`, `TallyFormat`, `LedgerFormat`), so `status` refuses what the gate refuses. The suppressions relax ledger is decoded too, though nothing of it is shown.
- Only a file that is not there reads as `none`. One that exists but cannot be opened or parsed is a `StateError`: `status` exits 2 with the error on stderr (`{"error": ...}` under `--json`), so a broken state file is never shown as missing.
- A state file an older version kept at the repository root is read where it is and named in the report; the layout checks a gate run makes before moving such files (`StateMigration.check`) apply.
- The goal line counts declared and met checks as `goal show` measures them; with no goal table it says none is declared.
- A missing source (`Not found: <src>`) or a source that is not a package directory exits 2.

## install and uninstall

`oo-ratchet install [--no-plugin]` registers the Claude Code plugin `oo-ratchet@punt-labs` at user scope; `oo-ratchet uninstall` removes it. Both live in `setup/`: `setup/cli.py` declares the commands, `setup/plugin.py` (the `PluginInstall` class and the `uninstall_plugin` function) runs every program through the `Shell` port, and `setup/process.py` (`SystemShell`) is the real implementation. A test scripts `claude` and `ssh` through a fake `Shell`.

**install** skips the plugin, and succeeds with `CLI installed; plugin skipped (<reason>)`, when `--no-plugin` is given, when `OO_RATCHET_NO_PLUGIN` is exactly `1` (any other value warns and installs), or when `claude` or `git` is not on `PATH`. Otherwise it:

1. Probes SSH to GitHub; when SSH does not authenticate, it adds an HTTPS rewrite for git as one more `GIT_CONFIG_KEY_n`/`GIT_CONFIG_VALUE_n` entry after the caller's own. A `GIT_CONFIG_COUNT` that is not an ASCII count, or one git could not extend, fails the install.
2. Reads `claude plugin list --json` before changing anything.
3. Registers the `punt-labs` marketplace from `punt-labs/claude-plugins`, or updates it. A marketplace of that name registered from another source is refused with the command that removes it.
4. Uninstalls the plugin when present, installs it, and verifies it in `claude plugin list --json`.

Any `claude plugin` command that fails, or prints output that is not the expected JSON list, fails the install (exit 1) with that command's own message. A failure is never read as a reason to skip.

**uninstall** removes the plugin when it is installed at user scope (absence is success), then retires the marketplace on every run: it is removed only when no punt-labs plugin of any scope is left, and a `punt-labs` marketplace from another source is left as it is. Without `claude` on `PATH` it reports that there is no plugin. A failed `claude` command exits 1.

Text output is one line on stdout; a failure goes to stderr as `oo-ratchet install: error: <message>`. Under `--json` stdout holds `{"ok": true, "plugin": "installed|skipped|uninstalled|absent", "message": ...}` or `{"error": ...}`.

## doctor

`oo-ratchet doctor` (`doctor/cli.py`) runs `probe_results` (`doctor/probes.py`) from the working directory and prints one line per check through `Diagnosis` (`doctor/results.py`): Python version, the installed package, whether the install is editable (from the package's `direct_url.json`), `git`, `uv`, `claude`, the repository's `pyproject.toml` and goal tables, state files left at the repository root (a warning: the next gate run moves them), and the advisor key. The machine checks run everywhere; the project checks run only where the working directory holds a `pyproject.toml`. A check reads and never writes, and it never prints the value of a key. It exits 1 only when a required check fails (Python too old, `git` missing, an unparseable `pyproject.toml`); warnings exit 0. `--json` prints the diagnosis as one object.

## version

`oo-ratchet version` prints `oo-ratchet <version>`; `--json` prints `{"name": "oo-ratchet", "version": "<version>"}`. There is no `--version` flag.

## install.sh

`install.sh` is the curl-pipe installer pinned by SHA in the README. It installs `punt-oo-ratchet==<VERSION>` with `uv tool install`, checks the binary is on `PATH`, then decides the plugin step once: `--no-plugin` (or `OO_RATCHET_NO_PLUGIN=1`), no `claude`, or no `git` runs `oo-ratchet install --no-plugin`; otherwise `oo-ratchet install`. It always runs `oo-ratchet doctor` afterwards, and exits 1 when the install step or doctor failed, naming which. `--help` prints its usage; an unknown option exits 2. `punt release` rewrites its `VERSION=` line.

## Tests

- `tests/status/test_status_cli.py`: each gate's line, `none` for absent files, exit 2 on a broken baseline, audit line or goal, legacy files named.
- `tests/setup/test_setup_cli.py`, `tests/setup/test_plugin_setup.py`: skip reasons, the marketplace and plugin steps through a scripted `Shell`, failure messages, the `GIT_CONFIG_COUNT` rewrite.
- `tests/doctor/test_cli.py`: doctor's lines and exit codes.
- `tests/scripts/test_install.py`: `install.sh` options, plugin decision and exit status.
