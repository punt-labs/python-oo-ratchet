.PHONY: help format lint type test check build check-wheel depot clean check-oo update-oo check-coupling update-coupling check-suppressions update-suppressions check-layers update-layers check-design check-goal

SRC := src/oo_ratchet/
OO_BASE ?=
COUPLING_BASE ?=
SUPPRESSION_BASE ?=
LAYERS_BASE ?=
LAYERS_UPDATE ?=
DESIGN_BASE ?= --base-ref origin/main
GOAL_BASE ?=
PYTEST_ARGS ?=
EVAL_VARIANTS := $(wildcard evals/design/*/bad evals/design/*/good)
EVAL_TYPE_TARGETS := $(addprefix type-,$(EVAL_VARIANTS))

.PHONY: $(EVAL_TYPE_TARGETS)

# The repeated pull request and release steps. Each is one plain command, so no
# caller composes shell, sets variables around a command or wraps it in `env`.
BASE ?= $(shell git merge-base origin/main HEAD)
# Scratch space outside every repository. `scratch` empties SCRATCH only, never a
# GATE_TMP named by the caller.
SCRATCH := $(HOME)/.cache/punt-oo-ratchet/tmp
GATE_TMP ?= $(SCRATCH)
CLONE ?= $(abspath $(CURDIR)/../python-oo-ratchet-release-$(VERSION))
RELEASE = TMPDIR="$(GATE_TMP)" nice punt release run $(VERSION) --path "$(CLONE)"
# The 5-minute load average under which the suite fits the release tool's 30 minutes.
MAX_LOAD ?= 24
need = $(if $($(1)),,$(error $(1) is required))
BRANCH ?= $(shell git rev-parse --abbrev-ref HEAD)
# CI waives the OO gate's must-improve rule on these branches only.
WAIVER = $(if $(filter release/% post-release/%,$(BRANCH)), --allow-no-improvement)
# The gates compared with the merge base, as CI compares a pull request.
GATE_FLAGS = OO_BASE="--base-ref $(BASE) --require-base$(WAIVER)" COUPLING_BASE="--base-ref $(BASE) --require-base" SUPPRESSION_BASE="--base-ref $(BASE) --require-base" LAYERS_BASE="--base-ref $(BASE) --require-base" DESIGN_BASE="--base-ref $(BASE)" GOAL_BASE="--base-ref $(BASE)"
GATES := check-oo check-coupling check-suppressions check-layers check-design check-goal
SIBLINGS := claude-plugins public-website .github
define pull-sibling
test "$$(git -C ../$(1) branch --show-current)" = main
git -C ../$(1) pull --ff-only origin main

endef

.PHONY: check-comments check-docstrings fetch-main scratch check-branch check-gates update-branch review wait-quiet pr-wait release-clone release-dry release release-resume

fetch-main:
	git fetch -q origin main

# The entry of SCRATCH that holds a GATE_TMP chosen inside it; the sweep spares it.
CHOSEN = $(firstword $(subst /, ,$(GATE_TMP:$(SCRATCH)/%=%)))

scratch: ## make the scratch folder and delete what is over a day old in it
	mkdir -p "$(SCRATCH)"
	find "$(SCRATCH)" -mindepth 1 -maxdepth 1 -mtime +0 ! -name "$(CHOSEN)" -exec rm -rf {} +
	mkdir -p "$(GATE_TMP)"

check-branch: fetch-main scratch ## every gate as CI runs a pull request, against the merge base, niced
	$(call need,BASE)
	TMPDIR="$(GATE_TMP)" nice $(MAKE) check $(GATE_FLAGS)

check-gates: fetch-main scratch ## lint, types and every gate against the merge base; no test suite
	$(call need,BASE)
	TMPDIR="$(GATE_TMP)" nice $(MAKE) lint type $(GATES) $(GATE_FLAGS)

update-branch: fetch-main scratch ## rewrite the OO and coupling baselines against the merge base
	$(call need,BASE)
	TMPDIR="$(GATE_TMP)" nice $(MAKE) update-oo update-coupling OO_BASE="--base-ref $(BASE) --require-base" COUPLING_BASE="--base-ref $(BASE) --require-base"

review: fetch-main ## qodo review of this branch against the merge base
	$(call need,BASE)
	uv run qodo review --base $(BASE)

wait-quiet: ## wait until the machine's load is under MAX_LOAD
	uv run python tests/waits.py quiet $(MAX_LOAD)

pr-wait: ## wait for a pull request's checks: PR=N
	$(call need,PR)
	uv run python tests/waits.py checks $(PR)

release-clone: ## update the sibling checkouts and make or update the release clone: VERSION=X.Y.Z
	$(call need,VERSION)
	$(foreach sibling,$(SIBLINGS),$(call pull-sibling,$(sibling)))
	test -e "$(CLONE)/.git" || git clone -q "$$(git remote get-url origin)" "$(CLONE)"
	test "$$(git -C "$(CLONE)" branch --show-current)" = main
	git -C "$(CLONE)" pull --ff-only origin main

release-dry: release-clone scratch ## show what a release would do: VERSION=X.Y.Z
	$(RELEASE) --dry-run

release: release-clone scratch ## release: VERSION=X.Y.Z
	$(RELEASE)

release-resume: scratch ## resume a stopped release: VERSION=X.Y.Z FROM=phase
	$(call need,VERSION)
	$(call need,FROM)
	$(RELEASE) --resume-from $(FROM)

help: ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

format: ## ruff format (rewrites files)
	uv run ruff format src tests evals tools

lint: check-comments check-docstrings ## ruff check + format check + docstring rules on src + comment and docstring gates
	uv run ruff check src tests evals tools
	uv run ruff format --check src tests evals tools
	uv run ruff check src --select D,D401 --ignore D105,D107,D417

type: $(EVAL_TYPE_TARGETS) ## mypy (strict) + pyright, including isolated eval packages
	uv run mypy src tests tools
	uv run pyright src tests evals tools

$(EVAL_TYPE_TARGETS): type-%:
	uv run mypy $*/loans $(dir $*)behavior.py

test: ## full suite, including the real-git slow tier
	uv run pytest -m "" $(PYTEST_ARGS)

check: lint type test check-oo check-coupling check-suppressions check-layers check-design check-goal ## all gates

check-oo: ## OO must-improve ratchet (dogfooded on this package)
	uv run oo-ratchet oo check $(SRC) $(OO_BASE)

update-oo: ## rewrite the OO baseline (OO_BASE)
	uv run oo-ratchet oo update $(SRC) $(OO_BASE)

check-coupling: ## coupling/cohesion regression gate
	uv run oo-ratchet coupling check $(SRC) $(COUPLING_BASE)

update-coupling: ## rewrite the coupling baseline (COUPLING_BASE)
	uv run oo-ratchet coupling update $(SRC) $(COUPLING_BASE)

check-suppressions: ## suppression-count regression gate
	uv run oo-ratchet suppressions check $(SRC) $(SUPPRESSION_BASE)

update-suppressions: ## rewrite the suppression baseline
	uv run oo-ratchet suppressions update $(SRC)

check-layers: ## layer-import ratchet (the four-ring table in pyproject.toml)
	uv run oo-ratchet layers check $(SRC) $(LAYERS_BASE)

update-layers: ## drop retired layer edges from the baseline (extra flags: LAYERS_UPDATE)
	uv run oo-ratchet layers update $(SRC) $(LAYERS_UPDATE)

check-design: ## design gate: no added layer-import/unlayered/thick-entry/size-cap/stateless finding (DESIGN_BASE)
	uv run oo-ratchet design check $(SRC) $(DESIGN_BASE)

check-goal: ## goal target in pyproject.toml: every check within its allowance (enforce targets exit 1); GOAL_BASE="--base-ref REF" warns when the target loosened
	uv run oo-ratchet goal show $(SRC) $(GOAL_BASE)

check-comments: ## no tracker reference (issue key, tracker URL, issue or PR number) in a comment or docstring of src
	uv run python tests/comment_gate.py src

check-docstrings: ## pydoclint argument gate over src, with the standard's rules
	uv run python tests/docstring_gate.py src

build: ## wheel + sdist from a clean dist/, then twine check
	rm -rf dist/
	uv build
	uvx --no-build --from twine==7.0.0 twine check dist/*

# What a user installs: the wheel alone, with the locked dependencies, outside
# the source tree's environment.
WHEEL_VENV := .tmp/wheel-venv

check-wheel: build ## install the built wheel into a new environment and gate a sample project
	uv venv -q --clear $(WHEEL_VENV)
	uv export -q --frozen --no-dev --no-emit-project --format requirements-txt --output-file $(WHEEL_VENV)/requirements.txt
	uv pip install -q --python $(WHEEL_VENV) --no-build --require-hashes -r $(WHEEL_VENV)/requirements.txt
	uv pip install -q --python $(WHEEL_VENV) --no-deps --no-build dist/*.whl
	uv pip check --python $(WHEEL_VENV)
	$(WHEEL_VENV)/bin/python -I tests/smoke_installed.py $(WHEEL_VENV)/bin/oo-ratchet "$$(uv version --short)"

# The depot is .depot in the workspace, the directory holding the main
# checkout. MAIN_CHECKOUT is that checkout. Outside a linked worktree (git dir
# equals common dir) it is the top level, also when the git dir is elsewhere
# (`git clone --separate-git-dir`, where `git worktree list` names the git dir
# instead). In a linked worktree it is the first entry of `git worktree list`.
# Outside a checkout, or in a linked worktree of a --separate-git-dir clone
# (where git records no path to the main checkout, only its metadata store),
# it is empty and `make depot` stops before building unless DEPOT is given.
# git 2.30 has no --path-format, so the shell makes the git dir and common dir
# absolute and canonical itself (cd, then pwd -P; CDPATH cleared so cd prints
# nothing). sed drops the last path component, so a checkout at /repo gives
# /.depot. No make word function touches a path, so a space in it survives.
ifneq ($(filter depot,$(MAKECMDGOALS)),)
ifneq ($(origin DEPOT),command line)
MAIN_CHECKOUT := $(shell { common=$$(CDPATH= cd -- "$$(git rev-parse --git-common-dir)" && pwd -P) || exit 0; gitdir=$$(CDPATH= cd -- "$$(git rev-parse --git-dir)" && pwd -P) || exit 0; if [ "$$gitdir" = "$$common" ]; then git rev-parse --show-toplevel; else main=$$(git worktree list --porcelain | sed -n '1s/^worktree //p'); [ -n "$$main" ] || exit 0; [ "$$(CDPATH= cd -- "$$main" && pwd -P)" = "$$common" ] || printf '%s\n' "$$main"; fi; } 2>/dev/null)
ifeq ($(MAIN_CHECKOUT),)
$(error depot: not inside a git checkout whose main checkout git can name; pass DEPOT=DIR)
endif
DEPOT := $(shell printf '%s\n' '$(subst ','\'',$(MAIN_CHECKOUT))' | sed 's,/[^/]*$$,,')/.depot
endif
endif

depot: build ## build, then copy the wheel to the workspace's .depot/ for cross-project testing
	mkdir -p "$(DEPOT)"
	cp dist/*.whl "$(DEPOT)/"

clean: ## remove build and tool caches
	rm -rf dist .pytest_cache .mypy_cache .ruff_cache
