# Development workflow

Work in this repository runs as two nested loops. The backlog loop decides
what to do next. The PR loop turns one unit of that work into one merged pull
request.

```text
Backlog loop   one iteration = one batch of Linear issues
  PR loop      one iteration = one merged pull request
```

Scope only moves outward: a PR that uncovers a new line of work files a Linear
issue. Defects move inward: anything found while a PR is open is fixed in that
PR, never filed for later.

## Roles

- **The operator** (Jim) owns direction and rules on genuine design forks. A
  question goes to the operator only at such a fork, always with a
  recommendation first; with no answer in two minutes, proceed with the
  recommendation and say so.
- **Claude** runs everything else: the backlog, the code, the tests, the
  local review, the PR, the merge and the close-out. Claude may write code
  directly or hand a bounded task to a sub-agent (`Agent`). A sub-agent task
  carries a time box and "first commit within 30 minutes", never creates
  branches, never pushes, and never touches review threads.
- **Review is done by agents**: the local review agents, and the review bot on
  the PR. There is no human review gate.

## Running unattended

The operator never has to type a command for work to continue.

- Every repeated step is a make target (`CLAUDE.md`, "Workflow commands"). A
  command is run plainly: no `env` or `export` wrapper, no chain of commands.
- The operator works on this machine. Heavy commands run niced, and the test
  suite never fans out across the cores (no `pytest -n`).
- Delegated or background work gets a 25-minute fallback timer when it starts.
  A worker that has not reported when the timer fires is read, then finished
  directly.

## The tools

- **Linear** is the single funnel. Issues for this repo live in the
  **Punt Labs** team as `PL-*` and carry the label `repo:python-oo-ratchet`,
  which every list and every new issue names.
- **beadle** (the `email` MCP server) sends the recap emails to
  `jim@punt-labs.com`. See `.punt-labs/beadle/CLAUDE.md`.
- **vox** (the `mic` MCP server) speaks to the operator. Use it for the two
  moments the operator should hear without watching the terminal: a ruling is
  needed, and a PR merged. One sentence each, also written in the
  conversation. See `.punt-labs/vox/CLAUDE.md`.
- **lux** (the `lux` MCP server) shows tables in a window the operator can
  see. Use `scene_table` for the batch at selection (issue, title, priority,
  status) and for gate results when a ratchet run reports more than a few
  files (file, metric, base, current, verdict). Keep the same `scene_id` per
  purpose so a refresh replaces the old table.

## Backlog loop

```text
function backlog_loop():
    # 1. INTAKE — every signal becomes a Linear issue or is closed with a reason
    for signal in [github_issues, dependabot_alerts, biff_messages,
                   operator_requests, new_scope_found_while_working]:
        if duplicate(signal):  link to the existing issue and close it
        elif invalid(signal):  close it with the reason
        else:                  create a Linear issue linking the source

    # 2. VALIDATE — an issue must still be true before it is worked
    for issue in the candidates for this batch:
        reproduce it, or re-check its premise, against current main
        confirm nothing merged since has superseded it
        confirm it reverts as one unit (split or merge it if not)

    # 3. ORDER — automatic; ask only at a genuine fork
    sort by: security severity
           > a gate that passes something it should fail, or fails an
             adopter repo (vox, quarry, lux, z-spec) wrongly
           > the epic already in progress
           > debt that makes the next changes cheaper
           > features

    # 4. EXECUTE
    show the batch with lux scene_table
    for unit in the batch: pr_loop(unit)

    # 5. CLOSE OUT
    send the batch recap with beadle: intake dispositions, issues closed at
        validation, order changes, PRs merged
```

A gate that wrongly passes is the worst defect this repository can ship: every
adopter trusts it. It outranks every feature.

## PR loop

```text
function pr_loop(unit):
    # A. BUILD
    branch from main (in a worktree)
    first commit: the smallest change a user would notice, with its test;
        a bug fix starts with a test that fails on the unfixed code, and the
        failing and passing output go in the commit message or the PR
    further commits, each passing make lint type test
    make update-branch when scores moved; commit the baseline and audit files
        with the source
    make check-branch before the PR; when the machine is loaded, make
        check-gates and the tests the change touches, and CI runs the suite

    # B. LOCAL REVIEW — until a round leaves nothing to fix
    local_review(full diff)

    # C. DEMO — the real entry point, before the PR opens
    demo(unit)

    # D. SHIP
    push; open the PR; the description says what changed, how it was proven,
        and pastes the demo command and output
    make pr-wait PR=N, in the background: it covers CI only and gives up
        after 30 minutes; start a 25-minute fallback timer for the review bot

    # E. WHEN THE CHECKS, THE REVIEW BOT OR THE TIMER REPORTS
    if CI failed: fix it, local_review(fix diff), push, wait again
    for each review thread or finding: fix it now or answer it with the
        exact finding, the reason, and file:line; resolve the thread
    if merge_gate(): squash-merge with --delete-branch; close_out()

function local_review(diff):
    if the diff is documentation only:
        one round: `make review` and markdownlint; a change to CLAUDE.md or
        this file also takes the invariant-completeness-reviewer agent
        return
    # An agent installed only under a plugin prefix (pr-review-toolkit) counts.
    for round in 1..5:
        if first full diff or diff >= 20 lines:
            run code-reviewer, silent-failure-hunter, and `make review`
        else:
            run `make review`
        after round 1, scope each review to regressions and Highs inside
            this diff only
        if round == 5 and a finding needs a fix: ask the operator; stop
        fix every finding, or dismiss it with the reason and file:line
        if nothing was fixed: return clean
        commit; diff = this round's fix diff

function demo(unit):
    write down the expected output first
    run the changed gate through the oo-ratchet CLI:
        - on this repo: uv run oo-ratchet <gate> <verb> src/oo_ratchet/ ...
        - for a change an adopter would see, from the adopter's root:
          uvx --from <this checkout> oo-ratchet <gate> check <its src>
          (design's `check` requires `--base-ref origin/main`; goal has no
          `check` and takes `show`)
    include one input the gate must refuse (a regression, a bad option, a
        missing base) and confirm it fails with a clear message
    paste the commands and output into the PR as "demo confirmed: <sha>"
    a demo that does not match expectation is a finding, fixed in this PR

function merge_gate() -> bool:
    return CI green on the PR head
       and the review bot has reported, or 30 minutes passed since the PR opened
       and every finding is fixed on the head or answered with a reason
       and zero unresolved review threads
       and a "demo confirmed" comment names the head, or every commit after
           it touches only docs/, tests/, *.md or ratchet state files
    # When true: merge now, explicitly. Never --auto, never --admin.

function close_out():
    set the Linear issue(s) Done
    delete the branch; update main
    speak one sentence with vox: what merged
    send the merge recap with beadle to jim@punt-labs.com: what changed,
        why, how it was proven (test names, demo output), review findings and
        their answers, ratchet deltas, follow-up issues filed
    start the next unit
```

### PR size

Size a PR for throughput: several small issues together, or one coherent slice
of a large one. The one structural rule is that a PR reverts as a unit. A docs
fix, a ratchet paydown or an adjacent bug fix riding along is welcome.

### Releases

A release runs through `punt release`, never by hand, started with
`make release VERSION=X.Y.Z`. It is its own PR on a
`release/vX.Y.Z` branch that bumps `version` in `pyproject.toml`,
`src/oo_ratchet/__init__.py`, `plugin/.claude-plugin/plugin.json`, `install.sh`
and `uv.lock`, and moves the `CHANGELOG.md` entries under the new version. After
the merge it tags `vX.Y.Z`, waits for the Release workflow, opens the
post-release PR that restores the dev plugin, and pins the release in the
marketplace, the org installer and the website (`CLAUDE.md`, "Release", has the
details). CI lets `release/*` and `post-release/*` branches pass the OO gate
without a metric improvement. A review finding on a `-dev` twin is fixed in the
production command on `main`, because the twin test requires a twin to be its
production command plus the dev rule. The release recap names the adopter repos
that pin `punt-oo-ratchet` and the version each pins.

## The workflow standard

This file instantiates punt-kit's
[workflow standard](https://github.com/punt-labs/punt-kit/blob/main/standards/workflow.md),
which holds the frame these loops share. What is specific to this repository:

### Verification

The merge gate's verification is `make check-branch`: lint, types, the full
test suite and every gate against the merge base, as CI runs a pull request.
On a loaded machine `make check-gates` and the tests the change touches stand
in, and CI runs the suite. A change an adopter would see is also demonstrated
through the CLI (`demo` in the PR loop above).

CI's Python 3.14 leg also prints a test coverage report. It has no minimum and
blocks nothing.

CI also scans the history of the commit under test for passwords and keys with the gitleaks version
in `.gitleaks-version`. A reviewed false positive goes in `.gitleaksignore` with
a comment saying why it is safe.

### Worker and evaluator

| Task type | Worker | Evaluator |
|-----------|--------|-----------|
| Gate rules and scoring (`oo/`, `coupling/`, `suppression/`, `layers/`, `goal/`, `core/domain/`) | `rmh` | `gvr` |
| Gate runs, git and state files (`core/application/`, `core/adapters/`, `gate_*.py`) | `rmh` | `gvr` |
| Source selection (`sources.py`, `source_*.py`) | `rmh` | `gvr` |
| Tool commands (`status/`, `setup/`, `doctor/`) | `mdm` | `rmh` |
| Command tree and CLI output (`__main__.py`, `cli_*.py`, `*/cli.py`) | `mdm` | `rmh` |
| Design scanner rules and evals (`design/`, `evals/design/`) | `gvr` | `rmh` |
| Plugin commands and `install.sh` | `mdm` | `rop` |
| Documentation (`README.md`, `docs/`) | `mdm` | `rop` |

### Formal classes

The formal model is `docs/ratchet.tex`, a Z specification. A change to one of
these classes is checked against it, and the model updated, before the code
changes:

- The fail-closed base resolution shared by the baseline gates, in its git
  environment: an unresolvable base, a base without a baseline, a corrupt
  base baseline, and the `--require-base` and `--tripwire` cases of an empty
  or absent baseline (first adoption).
- The CI-write guard: a write under `GITHUB_ACTIONS` without
  `--allow-ci-write` is refused.
- The metric ordering, ceiling metrics included, and each gate's verdict:
  `oo` must-improve, `coupling` regression-only, `suppressions` count,
  `layers` edges that only shrink except through a reviewed policy change.
- The audited waiver and the never-loosen update.
- Incomplete scans and paths outside the repository.

### Standing worker contract

Every implementation mission carries this contract verbatim:

> **Goal.** Good design, stated as responsibilities: which unit (type,
> module, or package) owns what, who depends on what. The language
> standard (`standards/<lang>.md`) says what good design means in that
> language. The ratchet numbers are *signals* of that design, never
> targets. A change that moves a number without improving responsibilities
> — a grab-bag unit, a bundle of collaborators handed out for callers to
> reach through, a second facade forwarding to the first — is rejected even
> when the gate goes green.
>
> **Forbidden.** Writing the ratchet baseline or audit files by any means
> other than the repo's update targets (`make update-branch`,
> `make update-suppressions`, `make update-layers`). Blessing a
> baseline (`oo-ratchet <gate> rebaseline`, `oo-ratchet <gate> relax`) at
> all; it is the leader's act alone. Restoring any file from git
> (`git show REV:path > path`, `checkout --`, `restore`, `reset`, `stash`),
> `rm`, `clean`, or switching branches. Pushing, or touching a PR. Piping a
> gate through `head`, `tail`, or `grep`.
>
> **On any ratchet regression: stop.** Do not extract a class to move the
> number, do not bless, do not commit. Report the design and the numbers to
> the leader, who decides.
>
> **Evidence, not claims.** Run `make check-branch` with output saved to a file
> under `.tmp/`; cite the file and its final summary line. Commit only after
> that file shows exit 0. The evaluator and the leader re-run it; a report
> that disagrees with their run rejects the work.

## Invariants

1. Linear is the single funnel; every piece of work is an issue first.
2. A satisfied merge gate means merge now.
3. A finding is fixed in this PR or answered with a reason when it arrives;
   never deferred to an issue.
4. A push restarts CI, not review.
5. Close-out (Linear, branch, vox, recap) is part of the loop.
6. No migration, compatibility shim or version-bridge code. When a change
   supersedes old behavior, the old path is deleted in the same change. The
   one exception is the baseline and audit file formats, which adopter repos
   read: change them only with a release note naming each adopter.
