# Changelog

## [Unreleased]

### Added

- Declared layers: a prefix such as `"=plugins"` claims that one module and
  nothing under it, so a folder's `__init__.py` can have its own import rule.
  Releases before this one read the `=` as part of the name.

### Fixed

- `goal show --base-ref` follows a project folder that git sees as renamed, so a
  goal loosened in the same change is reported.
- Plugin commands: `check` says that a first run moves a legacy state file.
  `goal` refuses an allowance below 0 before editing. `setup` adds the goal
  tables a repository lacks. `summary` deepens a shallow clone.
- The fetch that `check`, `update`, `summary` and `goal summary` suggest now
  creates `origin/<base>` in a single-branch clone.

## [0.20.0] - 2027-01-01

### Added

- `goal show --base-ref REF --fail-on-loosened` exits 1 when the change loosened a
  goal target, for example by raising an `allow`. Without the flag it still only
  warns.

### Changed

- The diagnostic log now begins each run with
  `Configured cli diagnostics (pid=<n>)`. Only that line carries the process
  id. With `-v` that line also prints on stderr. oo-ratchet now
  requires `punt-observe` 0.2.0. A project that pins both packages must move
  its `punt-observe` pin to 0.2.0 in the same change, or resolution fails.
- When several runs start at once, a run can wait up to 8 seconds to set up the
  local telemetry store instead of turning telemetry off.
- Turning oo-ratchet on or off no longer asks for permission, for you or for a
  coding agent. `enable` stops adding the four prompt rules for `oo-ratchet
  enable`, `oo-ratchet disable` and their slash commands. To clear the ones it
  added earlier, run `oo-ratchet enable` once, at each scope you enabled. A rule
  you added yourself stays. If the scope's `granted.json` is lost, delete the
  four rules from the Claude Code settings file by hand. Install and uninstall
  still ask.

### Fixed

- `cannot open diagnostic log` now gives the reason, for example the
  error and name of a symlinked directory.
- A run stopped while git is still creating its temporary checkout removes that
  checkout. In 0.19.0 it could stay until the next run in that repository.

## [0.19.0] - 2026-12-30

### Changed

- **A repository that passed can fail after this upgrade.** `layers check` and the
  design check's `domain-io` rule count the same IO libraries as
  `layers suggest`. A `domain` module that imports `sounddevice`, `uvicorn`,
  `ssl`, `signal`, `http.client`, `boto3` or another library on the longer list
  now fails, and so does one you name with `io = [...]` under
  `[tool.oo-ratchet.suggest]`. Before, both checks passed it. Only repositories
  with the fixed `entry` / `adapters` / `application` / `domain` layers are
  affected. To upgrade, move the IO behind a port, or accept the edges once with
  `oo-ratchet layers update SRC --allow-config-change --source <ref>`, commit the
  baseline, and pass `--allow-config-change` to `layers check` in that one change
  ([Adopting Domain Purity Edges](docs/LAYERS.md#adopting-domain-purity-edges)).
- Dropping a name from that `io` list is a wider layer policy: `layers check`
  reports it and needs `--allow-config-change`. So does replacing the fixed four
  layers by declared ones, which refuse no IO library.
- A bad `io` entry or a misspelled key in `[tool.oo-ratchet.suggest]` now fails
  `layers check` too, and the message names the file.
- In a scan of a namespace, a library that shares the namespace but is not
  scanned counts as IO when it is on the list. Before, it never did.

### Fixed

- A run stopped by SIGTERM or SIGHUP (`timeout`, a CI runner, an agent harness, a
  closed terminal) removes its temporary checkout and its `git worktree` entry, as
  Ctrl-C did, and exits 143 or 129. Before, `design check --base-ref` left a full
  copy of the repository each time.
- What a run ended by SIGKILL leaves behind is removed by the next run in that
  repository that checks a base commit out. A run still going is never touched.

## [0.18.0] - 2026-12-29

### Added

- `oo-ratchet enable` gives coding agents a short guide to the tool: it writes
  the guide and a marker, and imports the guide into the file Claude Code reads.
  By default this is for your checkout only and nothing is committed; with
  `--scope project` it is committed and applies to everyone.
  `oo-ratchet disable` removes the import and the marker of the same scope.
  A local run warns when git would commit one of your own files. After an
  upgrade, `enable --refresh` rewrites an older guide. Neither command
  writes your `CLAUDE.md`, settings or its own files through a symbolic link that
  leads outside the repository.
  `disable --scope project --opt-out` commits that the project stays off, and
  `enable --scope project --clear-opt-out` lifts it.
  `enable` also adds the permission rules for `oo-ratchet` and turns the Claude
  Code plugin on in the same scope; `disable` removes the rules it added and
  turns the plugin off.
  `/oo-ratchet:enable` and `/oo-ratchet:disable` run the two from Claude Code.
  `status` and `doctor` say whether oo-ratchet is on, at which scope, and
  whether the project opted out; `doctor` also checks the plugin.

### Changed

- The release job verifies the TestPyPI wheel with `tools/verify_testpypi.py`,
  which has tests, instead of a script inside the workflow. It retries a response
  cut short or a connection reset, stops retrying after 20 minutes, and fetches
  only over HTTPS.
- `/oo-ratchet:setup` also runs `oo-ratchet enable --scope project`, so a
  repository it sets up has the agent guide. Its report now says that the gates
  do not run in CI until the Makefile targets and CI steps are added, and links
  the two sections of the configuring guide.
- No class has a method and a constant whose names differ only by case. The
  constants were renamed; no command, option or output changed.
- `oo-ratchet install` registers a new plugin marketplace by the HTTPS URL
  `https://github.com/punt-labs/claude-plugins.git`, so no SSH key is needed.
  An existing registration keeps its source and is only updated: the `claude`
  CLI offers no way to switch it without removing the plugins. The install no
  longer probes SSH, rewrites git URLs for `claude`, or sets
  `GIT_TERMINAL_PROMPT`.

### Fixed

- In a sparse checkout, every gate measures the committed source files that are
  not checked out, reading them from the index. Before, they dropped out of the
  current scan: `suppressions check` passed when as many new suppressions were
  added elsewhere, `oo check`, `layers check` and `design check` passed
  regressions committed in those files, and `oo update` and `coupling update`
  removed their baseline rows.
- `oo-ratchet goal summary` shows each commit with the allowance that commit
  had. It printed the current allowance on every earlier commit, so a session
  that lowered `allow` made its start look over the limit. Each commit's other
  goal settings are read from that commit too, and the summary says when a
  change to them, not to the code, moved a count. A commit with no goal table
  for a check says so, and one whose table is invalid now fails with exit 2.
- `oo-ratchet layers suggest` no longer reports "reaches no IO" for a module
  that imports a network, process, hardware or file library such as
  `uvicorn`, `signal` or `sounddevice`. The header lists what was counted, and
  `io = [...]` under `[tool.oo-ratchet.suggest]` adds your own libraries. The
  `layers` gate and the design check count the same libraries as before.
- The improve guide (`oo-ratchet goal guide`, the `/oo-ratchet:improve` loop)
  runs `oo-ratchet design check SOURCE_DIR --base-ref START` every round and
  keeps a change only when it exits 0. A round that swapped one finding for
  another of the same rule passed a check against the last commit, and the
  branch then failed CI, which compares the whole branch.
- A gate run from a `pre-commit` hook in a linked worktree finds the worktree's
  root when it is given a package directory. Git sets `GIT_DIR` there, and the
  gate took the package directory for the root: `layers check` failed with "the
  base has a layers baseline but the tree has none".
  A repository nested in the package is still refused there.
- `oo-ratchet design check` and `design diff` follow git renames. Renaming or
  moving a module no longer lists its findings as added and removed, so it no
  longer fails the check. That includes a `layer-import` finding that names the
  renamed module, and renaming the scanned source directory itself. A finding
  the change really adds still fails.
- `oo-ratchet design diff` on one source directory compares a renamed file's OO
  metrics with its old file, not as a new file.
- `oo-ratchet suppressions update` records any total that `suppressions check`
  accepts. It compared with the committed baseline file, so it refused a count
  that `check` passed when that file was behind the base. It now scans the base
  commit, as `check` does, and takes `--base-ref` and `--require-base`. With a
  baseline file present, it refuses when the base cannot be resolved, and
  refuses a higher total when there is no base source to compare with.
- `suppressions` counts per-file ignores from the ruff configs that can govern
  the scanned source, not only the root `pyproject.toml`: a `pyproject.toml`,
  `ruff.toml` or `.ruff.toml` in a directory above a scanned source root or
  anywhere inside one, and the files these reach through `extend`. It also
  counts `extend-per-file-ignores` and the deprecated tables above `lint` such
  as `[tool.ruff.per-file-ignores]`, which ruff still honours. A config in a
  sibling directory of the source does not count. An ignore outside the root
  `pyproject.toml` is named `config:pattern`, also in the goal's `accept` table.
  The total rises for a repository with such ignores above or inside its source.
  `suppressions check` still compares like with like, because it reads the base
  commit by the same rule. The goal's suppressions count uses the same rule.
- `suppressions` fails when a ruff config has an `extend` that leads to no file
  git lists, since the base commit could not be read the same way. It also
  fails on a config that does not parse and holds `per-file-ignores` or
  `extend`, since ruff may still read it. Without those words, a config below the
  root that does not parse counts 0 with a warning.
- The coupling cohesion exemption and the design rules
  `concrete-cross-package-import`, `stateless-single-method`,
  `stateless-function-bag`, `near-copy` and `hollow-class` see a store on the
  instance whatever it is called: a local of `__new__` or of a factory
  (`error._x = x`), or a receiver not named `self`. A class that was wrongly
  exempt is now scored. Only a store on the instance counts, so a class can also
  become exempt. An instance reached in another way is not followed: for example
  one taken with `self = args.pop(0)`, or the parameter of a
  `cached_property(lambda self: ...)`.
- `hollow-class` reads the same instance: a class whose factory or `__new__`
  stores, passes or yields what it built is no longer reported as short-lived.
- The cohesion score reads the same instance: a field reached through a
  receiver not named `self`, or stored by a classmethod factory, counts, and
  one read only on a nested function's own `self` does not. A score can fall:
  an enum whose `__new__` stores fields on `obj` now shares them with the
  methods that read them. A score can rise: a method that only builds a
  nested class no longer counts as using the outer class's field of the same
  name, and a class that was exempt by mistake is now scored. The one file
  known to pass the 0.8 limit this way is lux's `src/punt_lux/terminal/ffi.py`
  (1.0, because the metric does not follow inherited methods); a cap of
  `{ max_lcom = 1.0, avg_lcom = 1.0 }` for that file settles it.

### Security

- Writing a state file no longer opens the process's umask to read it. For that
  moment a file created by another thread got everyone's permissions; it now
  gets none.
- `install.sh` fetches the uv installer over HTTPS only, redirects included, and
  installs `punt-oo-ratchet` from wheels without running a build script.
- CI and the release workflow install exactly what `uv.lock` records, by hash
  in the release's install test, and run no dependency's build script. Every
  action is referenced by commit.

## [0.17.1] - 2026-12-28

### Fixed

- `oo-ratchet design check -h` names all twelve rules that can fail the check.
  It listed five. The list is now built from the rule set, so it cannot fall
  behind again.
- The plugin README lists `--shortlist` among the arguments of
  `/oo-ratchet:advise`.

## [0.17.0] - 2026-12-28

### Added

- `design` reports `loop-pipeline`: a `for` loop whose whole body builds one
  list, set, dictionary or number that started empty, which a comprehension,
  `sum` or a generator can build. It is advisory: `design check` never fails on
  it.
- `design` reports `insider-trading`: two classes that each use a private field
  of the other, or two modules that each import a private name of the other. It
  is advisory.
- `design` reports `mutable-data`: a function that removes or overwrites an
  entry of a collection it was given, under a name that does not say so. Advisory:
  `design check` never fails on it, and no baseline changes.
- `design list` reports `shotgun-surgery`: three or more files that most
  commits change together (at least 4 shared commits), read from git history.
  A module and its own test file count as one, and a file that two branches
  account for differently is left out. It is advisory, and `design
  diff`, `design check` and `goal show` do not report it. It says nothing
  outside a repository, in a shallow clone or with fewer than 20 commits.
  `design list` now fails when git fails or refuses the repository.
- `design list` adds to a `misplaced-class` finding how often the class's file
  and its user's file changed together. The verdict does not change.
- `goal propose` asks the model about three code smells that need a reader:
  Mysterious Name, Comments and Alternative Classes with Different Interfaces.
  A scan shortlists at most 15, 10 and 5 places, and only those are sent. Two
  classes are shortlisted only where the same callers use them in the same
  position. The output names the smell, the symbol, the reason and one change. With no
  `--cause` this is one more request. `--shortlist` lists the places without a
  key or a model. A place recorded under its smell's name in the
  `design-advisory` `reviewed` list is left out, and the next one moves up.
  `design list` and every gate are unchanged. Short names a reader knows by
  convention, such as `i`, `x`, `fd` or a type variable, lambda parameters and
  a function's unused `_` names are not
  shortlisted.

### Fixed

- A module too deeply nested for Python to build its syntax tree is treated by
  every command as a module with a syntax error, naming the file where a
  syntax error does, instead of `failed unexpectedly`.
- `design` no longer crashes on a function too deeply nested for a symbol
  table. It says nothing of where that function belongs, and warns.
- `design` scans thousands of nested unary or conditional expressions, and
  follows a long attribute chain once instead of once for each of its links.
- `coupling check` no longer passes a worse file because the base baseline has
  no row for it. This happened when the row was missing, when the baseline was
  `{}`, or when the key was spelled `./pkg/a.py`. Such a file is now compared
  with its scores at the base commit. `oo check` makes the same comparison,
  where it used to judge such a file by the targets. `update`, `reconcile`,
  `relax` and `rebaseline --file` compare it the same way.
- A file is compared with the base tree only when a valid scan of the source
  selection at the base commit scores it. Otherwise it is new: for example a
  module moved in from outside the source, or a path that was a symlink there,
  or code too deeply nested to parse, which used to stop the run. When the base
  selection is not valid, a warning on stderr names the commit and the reason.
  When git cannot read the base, the run fails and names the file and commit.
- `oo rebaseline --file` follows a rename: the renamed file is judged by the row
  of its old path, which is dropped.
- `oo update`, `oo reconcile` and `coupling update` no longer refuse a new file
  against an uncommitted row that an earlier run wrote for it. A file is new when
  neither the base commit, the tip of `origin/main` (also with `--base-ref`) nor
  a commit being merged has it, and no baseline committed there or at HEAD has a
  row for it. It is written with its current scores, and `check` judges it. Any
  other file is refused when worse. Those baselines are read only when a file
  would otherwise be refused; an unreadable one then stops the run.
  One limit: once the row of a new file is committed on the branch, `update`
  compares with it again.
- `coupling update` and `oo reconcile` no longer record a worse row for a file
  that was deleted and added again; they compare it with the base row.
- A base baseline that is not valid UTF-8 is reported with its commit and path.
- `design` no longer reports `misplaced-function` when the move would make an
  import circle through the function's own module: the function reads a name
  that module defines, such as a constant or a helper beside it, and the module
  loads the module of the class.
- `oo` and `coupling` no longer report a metric as regressed, or refuse to
  `update` it, because the baseline was written by an older version that did not
  score it. The metric is compared with the file as it was at the base commit,
  so an upgrade needs no baseline reset. A renamed file is compared under its
  old name. A file the base commit does not have is judged by the target and
  reported as `not in the base tree`; `relax` and `rebaseline --file` with no
  base commit refuse, naming that cause.
- A base checkout that fails says what git said.
- `design check` or `design diff` run from a `pre-commit` hook no longer writes
  the base commit over the index being committed. In a linked worktree the
  commit succeeded empty, and in a main checkout the hook failed with "cannot
  check out". 0.16.1 has the defect. The scratch checkout now ignores
  `GIT_INDEX_FILE`, `GIT_WORK_TREE` and `GIT_PREFIX`.
- `/oo-ratchet:check` now runs `goal show` after the gates, as CI does, and
  reports it apart from them. It could report a pass on a change CI would fail
  for an enforced goal over its allowance.
- A file name that is not UTF-8 is printed escaped. Text output no longer
  exits 2 with `UnicodeEncodeError` on one.
- `coupling` no longer fails with exit 2 on a quoted annotation nested too deep
  for Python to parse. It reads such text, and a quoted annotation over 500
  characters, as naming no class.

## [0.16.1] - 2026-12-27

### Changed

- `misplaced-class` is not reported when moving the class would fill its
  user's module past 90% of the module size target (360 of 400 code lines).
  The rule asked for merges that left about 20 lines of room, which the next
  change to the module undid. Design findings can only drop: no baseline
  changes.

### Fixed

- `coupling show`: a row of the table shows one file's value beside that
  file's own limit. It printed the largest value beside the ordinary limit, so
  a `__main__.py` with 13 imports read `13.00 <= 10 PASS`. When a file fails,
  the row is the failing file with the largest value.

## [0.16.0] - 2026-12-27

### Changed

Five default targets changed, after a measurement of seven codebases (4,006
files). Baselines of an adopter repository (vox, lux, biff, quarry, z-spec,
punt-kit) change with them. In the commit that upgrades the ratchet, and with
no source change, run `oo-ratchet oo rebaseline SRC --reason TEXT`: an old row
has no `max_params`, and until it does a touched file with a signature of more
than 5 parameters is reported as regressed. Coupling scores did not change,
only their limits, so the coupling baseline needs no rewrite.

- `oo`: `complexity_excess` is counted for each 100 code lines of the module
  (the sum times 100, divided by `module_size`). A module of 100 lines or
  fewer scores as before. The target stays 5, so a module of 400 lines is
  allowed four functions at the complexity limit where it was allowed one.
  The fixed allowance failed half the modules over 300 lines, which the size
  target allows. Baseline rows of modules over 100 lines get lower values.
- `oo`: `max_params`, the longest signature of a module, replaces
  `avg_params` as a target. The limit is 5 parameters. The average hid a
  function of 16 parameters behind short ones. `max_params` is a new baseline
  field and `avg_params` is no longer one. A file with a function over 5
  parameters no longer meets every target.
- `coupling`: the `avg_lcom` target is 0.8, the target of `max_lcom`. At 0.5
  it failed a file's only class at a score the class limit allows.
- `coupling`: a module in the `entry` ring of the layers table may import 20
  modules of its package, and so may `__main__.py` (15 before).
- `coupling`: a package `__init__.py` that only imports names and sets
  `__all__` may list 100 names and import 100 modules.

## [0.15.0] - 2026-12-26

### Fixed

- The design rules judged a class's state wrongly from nested scopes. A write
  now counts in any nested function, lambda or class body, under any statement
  and at any depth, unless a function or lambda around it binds the receiver's
  name itself: as a parameter that does not default to the receiver, or by
  assigning it. The same holds for writes through the class parameter and to
  the object a `__new__` builds. Design findings that depend on whether a class
  has state can change, and so can what `goal show` counts from them (PL-2507).
- `misplaced-function` no longer says to move a function into a module that
  is, or would then be, over the `module_size` or `complexity_excess` target.
  The size added is the function's own code lines; import lines it takes along
  are not counted (PL-2575).
- A `reviewed` record whose `detail` holds the printed text after `;` now
  matches its finding (PL-2575).

### Changed

- `design` no longer reports `stateless-function-bag`, in any layer, for a
  class the tree passes as an argument or default, stores in a field or in a
  module-level or class-level container, returns, or names in the annotation
  of a parameter, field or return. A class only called as
  `Name.method(...)` or `Name().method(...)` is reported, in `adapters` and
  `entry` too, where `Name().method(...)` used to exempt it (PL-2574).
- `coupling` scores cohesion for classes it used to skip or misread, so
  `max_lcom` and `avg_lcom` can rise in an adopter repository:
  - Under `stateless-values = "any"`, a private field stored through a named
    base class (`Base.__setattr__(self, "_x", v)`) is private state, and the
    class is scored.
  - A class whose only writes go through a bundle (`self._b._x = 1`, or
    `b._x = 1` where `b = self._b`) stores that state, so a mutable dataclass,
    or any class under `"any"`, is no longer skipped. The bundle field's name
    says whether the state is private.
  - A bundle stored from a parameter annotated with its class, or made by a
    function of the module annotated to return it, is read as its fields. So is
    a conditional of two bundles, a bundle in a sequence assignment, an
    unannotated class-body value, and a field declared on a base class along
    single inheritance within the module.
  - Reading a bundle through a local alias (`b = self._f`, then `b.x`) uses the
    one field, not the whole bundle (PL-2508, PL-2483).
- A `misplaced-class` finding says how long the class's module and its user's
  module are together, in code lines (no blank lines, comments or docstrings),
  and the limit (PL-2575).

## [0.14.0] - 2026-12-26

### Added

- A repository can record a design finding it reviewed and left on purpose.
  `[[tool.oo-ratchet.goal.design-advisory.reviewed]]` takes `rule`, `path`
  (the file, relative to the folder of `pyproject.toml`), `symbol` and
  `reason`, and `detail` when several findings share those. `goal show`
  neither counts nor ranks a recorded finding, prints how many are recorded,
  and gives the number as `reviewed` on each target under `--json`. A record
  of a scanned file that matches no finding, or several, exits 2, as does one
  of a Tier 0 rule or of a rule the target does not count. `goal show
  --base-ref` warns when the list gained a record. `goal show` and `goal guide` tell the reader to
  record a finding they leave (PL-2561).
- `design` reports `global-state`: a module-level name that a function or
  method rebinds under `global` or changes in place (an item stored or
  deleted, or a call of `append`, `add`, `update`, `pop`, `clear`,
  `setdefault`, `extend`, `remove`, `discard` or `insert`). One finding per
  name, naming the functions. Names changed only while the module is imported,
  `__all__`, loggers, type variables and compiled patterns are not reported,
  nor is a lazy value or cache that one function alone changes, tests and
  returns.
  Give the name to one class that owns it. Advisory: `design check` never
  fails on it.
- `design` reports `temporary-field`: a field that construction leaves unset
  (or `None`), that exactly one method sets and one or two others read, in a
  class of at least four methods, when nothing else in the tree uses an
  attribute of that name. Pass the value as an argument, or move the field and
  those methods into their own class. Lazy values, cached properties and
  fields named as a cache are not reported, nor is a field that a property
  reads, that a method sets back to `None`, or that a dunder method, an
  opener (`setUp`, `asyncSetUp`) or a plain setter sets. Advisory: `design
  check` never fails on it.
- `design` reports a new advisory rule, `message-chain`: a function reaches
  through one object into those behind it (`order.customer.address.city`). A
  chain starts at a parameter or a field of `self` typed as a class of the
  scanned tree, and is reported when it takes a step on at least two other
  classes of the tree. The finding names the chain and those classes; give the
  first object's class a method that returns the answer. A fluent chain on one
  class, a chain inside the function's own class, and a step whose class the
  tree does not say are left alone. `design check` never fails on it.
- `design` reports a new rule, `split-class`: one class cut into several. Two
  or more direct subclasses of one base each have one public method, every use
  of each builds it and calls that method once, and nothing uses the base as a
  type. Each subclass is reported with its siblings named; merge them into one
  class with a method each. `design check` exits 1 on a change that adds one.
- `design` reports `empty-subclass`: a subclass of a class of the scanned tree
  whose body is only a docstring, `pass` or `...`. Use the base class and delete
  it. An exception, an enum, a `Protocol`, a `TypedDict`, a `NamedTuple` and an
  abstract class may have empty subclasses, and so may a class the tree tells
  apart by name (`isinstance`, `except`, `match`, a comparison, a dictionary
  key) or that a package offers. `design check` exits 1 on a change that adds
  one.
- `design` reports `thin-wrapper`: a class of one field and no behaviour that
  one other class holds, when the tree names it nowhere else. Keep the value in
  the holder and delete the class. A class that checks its value, has a method,
  or is named in a signature, an annotation or a check is a type of its own and
  is not reported. `design check` exits 1 on a change that adds one.
- `design` reports `lone-implementation`: an abstract class or `Protocol` that
  exactly one class of the scanned tree names as a base, when both are in the
  same package and layer and no module outside it names the interface. Merge
  the interface into that class. A port in an inner layer with its adapter
  further out, an interface a package offers or an `__all__` lists, an
  interface named by a module its implementation imports, and a
  `Protocol` that no class names as a base are not reported. Advisory:
  `design check` does not fail on one.

- `design` reports a new advisory rule, `refused-bequest`: a subclass of a
  class of the scanned tree that rejects what it inherits. Either it overrides
  a working public method of its base with a body that only raises, passes or
  returns nothing (`overrides <method> to refuse it`), or it has two methods
  of its own, the base has two working public methods, and neither the class
  nor the tree uses anything of the base (`uses nothing of <Base>`). Hold an
  object of the base instead of inheriting from it. Exceptions, enums,
  abstract classes and `Protocol`s, classes of several bases and bases from
  outside the tree are left alone, and so are `@overload` stubs and classes
  under `if TYPE_CHECKING:`. `__call__`, `__iter__`, `__len__`, `__getitem__`,
  `__contains__` and `__enter__` count as public methods. `design check` does
  not fail on it.

### Changed

- `design list` prints, under the heading of each rule that has findings,
  the code smell the rule reports and when a finding of it should be left
  alone. A gate-capable rule adds that `design check` fails a new one. A smell does not
  always mark a problem (PL-2550).
- `goal show` no longer says to fix every allowed gap. Allowed findings of the
  `design-advisory` check are to be reviewed, each one fixed or left; allowed
  gaps of every other check, and a `domain-io` finding, are still to be
  fixed. The ordered fix list lets such a finding be left. `goal guide` says the same
  (PL-2550).
- `design` gives less wrong advice in two advisory rules, from a review of
  what it reported on vox (PL-2550):
  - `primitive-params` reports a signature that needs three primitive values,
    not two. It counts only parameters with no default, and not a keyword-only
    `bool`. A name with its fallback, a flag and `*args` are no longer
    reported.
  - `data-clump` no longer reports the one class that holds exactly the shared
    names, as its fields or as the parameters of its constructor: that class
    is the fix. The other owners' findings end `; <Class> holds them`. A
    clump's cause id in `goal` is unchanged by that ending.

  A repository's counts of these two rules can only go down.
- `oo rebaseline`, `coupling rebaseline` and `oo reconcile` write the rows of
  the source they are given and keep every other row. Before, a baseline that
  holds several packages could not be reset: each run refused with `N file(s)
  the baseline records are on disk but outside this source`, naming the other
  package's files, so the reset that the 0.12.0 notes ask for after an upgrade
  could not run (lux, with `punt_lux` and `punt_service` in one baseline). Run
  the reset once for each package; the report ends with `N row(s) outside this
  source kept`. A row outside the source stays even when its file is gone
  from disk, so a file renamed in another package keeps its history until
  that package's own run carries it to the new name; a row inside the source
  is dropped when its file is gone, as before. `oo rebaseline` on a narrower
  source (a sub-package, one file) resets only its own rows. `coupling
  rebaseline` on part of a package is refused (exit 2, `this source is part
  of a package`): an import count and an import circle are scores of a module
  in its whole package. The baseline and audit file formats are unchanged
  (PL-2517).
- A `rebaseline --file` that refuses a score over its target names the verbs
  that record it: `relax --file PATH --justify TEXT` for a score worse than
  the recorded one, and `rebaseline --reason TEXT` without `--file` for a
  metric the recorded row lacks. The 0.12.0 note on import circles named
  `coupling rebaseline --file` for a file that joins a circle; that call
  refuses, and the note now names `coupling relax --file` (PL-2517).

### Fixed

- `coupling` no longer gives an enum the worst cohesion score. An enum whose
  methods look values up by the member itself (`_LABEL[self]`) names no field,
  so every pair of its methods counted as sharing nothing and `max_lcom` read
  1.0. An enum whose body names no attribute of `self` is now left out of the
  score. An enum that reads or writes any `self.x` is scored as before
  (PL-2550).
- `hollow-class` no longer reports a class whose instance is bound to a name
  at module level, in a class body, or declared `global` or `nonlocal`
  (`conf = Conf(1)` then `conf.value`). Other code can reach that object, so
  it is not built for one call. Only a binding to a local of a function counts
  as built and called on the spot.
- `module_size` numbers lines as the parser does. A form feed anywhere, or
  another character `str.splitlines` breaks at (`\x0b`, `\x1c` to `\x1e`,
  `\x85`, `\u2028`, `\u2029`) in a comment or a string, shifted the count.
  A file with `\r\n` or `\r` line ends is counted the same as one with `\n`.
  A file that holds one of those characters may score a different
  `module_size` than before.
- `suppressions` counts a line once when the file does not tokenize. Its
  fallback scan split lines with `str.splitlines`, so one line holding two
  markers either side of a form feed or one of the characters above counted
  twice.
- `design` no longer reports `middle-man` for a class whose methods call a
  field that is no collaborator: a field declared as a `str`, a list or
  another builtin value, or as a class from outside the scanned tree. Calling
  the methods of its own data is the class's work. A field declared as a class
  of the tree, and a field with no declared type, are reported as before.

## [0.13.0] - 2026-12-24

### Added

- `design` records which modules and packages use each class, and reports three
  new rules from it. `near-copy`: three or more small classes of one package
  that differ only in their data. `misplaced-class`: a class alone in its module
  that one other module uses, when the layers and the module limits allow the
  move. `too-visible`: a public class that only its own module uses.
  `design check` exits 1 on a change that adds a class breaking one of the
  first two. An existing class that becomes misplaced does not fail a change;
  `too-visible` is advice, because the scan cannot see users outside the tree
  (PL-2499).

### Changed

- `goal show` reports all the small-class findings of one package as one
  problem, and their sizes add up. Before, each module was a problem of its own,
  so 200 tiny classes in 200 modules were 200 problems at the end of the list.
  The problem names the worst classes first and says what to do with each;
  `goal show --cause` lists them all (PL-2499).
- `design` reports a class by at most one of the small-class rules, the most
  serious one (PL-2499).

## [0.12.0] - 2026-12-24

### Added

- `design` reports two new rules for classes that do not carry their weight,
  and `design check` exits 1 on a change that adds either. `hollow-class`: a
  class with a constructor and one other method that is one function. It
  reports when every use of the class in the scanned tree builds it and calls
  the method once (`Name(...).method(...)`, or a local built and called once),
  when the method takes no argument and only forwards one call to a field, or
  when the method hands its work to at least two functions of its own module.
  `private-bundle`: a private fields-only class of at most three fields that
  one class of the same module keeps as a field. Both count toward the
  `design` goal, so a repository that has such classes sees `goal show` print
  NOT MET for `design` until they are folded or its allowance is set
  (PL-2446).
- `hollow-class` also reports a function and its helpers: a class with one
  public method and private helper methods, holding at most one field that no
  method changes, where every use builds it and calls the public method once.
  A class whose methods change a field, or that holds two or more fields, is
  not reported (PL-2450).
- `primitive-params` reads the constructor of a class that `hollow-class`
  reports. Such a class is a function, so two or more primitive parameters on
  its constructor are reported as they would be on the function. Other
  constructors are still not read (PL-2485).

### Changed

- `goal show` lists fixes by priority, largest first, enforced checks before
  advisory ones. Priority is a problem's size times the weight of its tier (4,
  2 and 1 for tiers 0, 1 and 2). Size is how far over its limit it is, as a
  share of the limit: a module holding 18 against a complexity limit of 5 is
  2.6. A problem with no limit is 1. Before, a tier always came first and every
  problem counted as 1, so on one repository the fifth largest problem was
  listed 41st; it is now 9th. Each fix prints its size and priority, and
  `--json` carries both on every cause (PL-2493).
- The working rules `goal show` ends with are a short list in place of one
  paragraph (PL-2493).
- The commands `goal show` prints name no source when `[tool.oo-ratchet]`
  already selects it, and otherwise name it relative to the working directory
  (PL-2493).
- `goal show` says what is wrong and what to do about it. A file-metric
  problem prints the value and the limit, a complexity problem names the three
  functions with the most branches and their lines, and a design finding names
  the symbols found. Every metric and every design rule has fixed advice that
  names the move to make and, where one is tempting, the move that does not
  help. The line "Run ... and fix what it reports" is gone; the command that
  shows the problem follows the advice (PL-2493).
- Two first-run errors say what to do. `goal show` in a repository with no
  goal table names the table to add and lists the checks. Passing two
  packages to one command says to use `--namespace` for one package in
  several directories and to run once for each separate package. The setup
  guide has a new section, "A Repository with Several Packages" (PL-2493).
- `coupling`: `public_names` is a ceiling. A module at or under its limit (15,
  100 for `__main__.py`, or its cap) may expose one more public name without a
  regression, and exposing fewer is not an improvement; over the limit, any
  rise regresses and any fall improves. Before, any rise was refused, so a new
  public function could only go into a new module. Baselines do not change
  (PL-2493).

- The `oo` gate scores a module's complexity as `complexity_excess`, the sum
  over its functions of cyclomatic complexity above 5, with a target of at
  most 5. It replaces `avg_complexity`, the mean, which fell when a trivial
  function was added: of 26 modules the mean flagged in this repository, vox,
  lux and quarry, 25 cleared by adding one function of complexity 1, while 108
  modules holding a function at 9 or 10, or three over 5, passed. The baseline
  rows of `oo-baseline.json` carry `complexity_excess` in place of
  `avg_complexity`. Adopters (vox, quarry, lux, z-spec): after the upgrade,
  run `oo-ratchet oo rebaseline <src> --reason TEXT` once and commit the
  baseline by itself, with no source change. Until then `oo check` reports a
  touched module that holds more than 5 as regressed, and `oo update` refuses
  it, because the committed baseline has no `complexity_excess` to compare
  with. The new score finds more modules over target than the mean did (24
  against 7 in this repository, 8 against 3 in vox, 8 against 6 in lux, 14
  against 10 in quarry), so the `oo` count of `goal show` rises, and `oo show`
  prints the worst module's value for the package and exits 1 when that is
  over 5 (PL-2488).

- `misplaced-function` no longer reports two moves the other gates refuse. A
  move that takes the class's module over the coupling gate's limit on
  imports of the package's modules (10, or the file's cap in
  `[tool.oo-ratchet.coupling.caps]`) is not reported. The import-circle and
  layer checks now follow every import the function needs, not only the
  modules of the classes it names: a function that calls a plain function of a
  module importing the class's module was reported before. No finding changes
  in vox, lux, punt-kit, quarry or this repository (PL-2478).
- `coupling` no longer counts a bare absolute import as the package's own
  module of the same name. `import collections` in a package that has its own
  `collections/` was counted in `efferent_coupling` and fed the import-circle
  check, though Python reads it as the standard library. In a package (a root
  `__init__.py`, or a declared namespace) only relative imports and absolute
  imports that start with the package's name count. A flat folder of scripts
  with neither reads a bare `import sibling` as the sibling, as before, and
  now reads `import sub.c` as `sub/c.py`; that import was left out, so a
  circle through a subfolder passed, and such a folder's count can rise. A
  package with no `__init__.py` is read as such a folder until its namespace
  is declared (`--namespace`, or `namespace` in `[tool.oo-ratchet]`). A
  count falls where a bare import was miscounted. It rises where a package
  holds a module of its own name (`pkg/pkg.py`), which took the place of
  every `import pkg.x`. A relative import is the module its dots reach:
  `from . import types` in `pkg/sub` is no longer counted as the root
  `pkg/types.py`. Run `coupling update` once to record the scores (PL-2480).
- The cohesion scores (`max_lcom`, `avg_lcom`) read a field that holds a
  private fields-only class of the same module as that class's fields:
  `self._settings.path` is a use of `path`, not of `_settings`. Packing two
  unrelated fields into one private class used to lower the score without
  moving any behaviour, and unpacking them, which the `private-bundle` design
  rule asks for, was refused by the coupling gate. The score is now the same
  packed or unpacked. A score can rise for a file that holds such a class.
  Measured: two files in lux (`display/replica/popup_ledger.py` 0.164 to
  0.209 average, `display/window_settings.py` 0.0 to 0.205), both under the
  limits, one in this repository, none in vox, quarry, z-spec or punt-kit
  (PL-2469).
- `coupling` reports an import circle that runs through a sub-package's
  `__init__.py`. `import pkg.sub.c` runs `pkg/sub/__init__.py` first, and when
  that file imports the importing module back Python can fail with "partially
  initialized module"; the gate passed it. For `circular_imports` an import
  now also reaches the initializers above the imported module, except the
  packages the importing module is itself in, so a re-exporting `__init__.py`
  is no circle. `efferent_coupling` and every other score are unchanged. A
  file that joins a circle fails `coupling check` until the circle is broken
  or waived with `coupling relax --file PATH --justify TEXT`. Measured:
  14 files in quarry, where `import quarry.extractors` fails in a fresh
  interpreter, 6 in lux, none in vox, punt-kit, z-spec or this repository
  (PL-2481).
- `coupling` reads three more import forms as Python does. Each hid a circle
  that fails with "partially initialized module". `from . import NAME` and
  `from pkg import NAME`, where `NAME` is not a module, import the package's
  `__init__.py`, which defines the name. `from .sub import mod` imports
  `sub/mod.py` as well as `sub`, as `from pkg.sub import mod` already did.
  These count in `efferent_coupling` too. Measured: the count rises by one in
  two files each of vox, punt-kit, z-spec and this repository, none over the
  limit of 10, and no file joins a circle (PL-2481).
- `avg_complexity` leaves out a `__new__` or `__init__` of complexity 1: one
  with no branch, such as a constructor that only stores its arguments.
  Counting it gave a class a lower average than the same logic written as a
  function (4.5 against 8.0 for one method of complexity 8), so the `oo` gate
  called it a regression when a class the `hollow-class` rule reports was
  turned into a function that scored over 5. Scores rise, except that a file
  whose only functions are such constructors goes to 0. Across vox, lux,
  punt-kit, quarry and this repository 34 files go over the limit of 5. A file
  whose new average is over 5 and higher than its recorded one reads as
  regressed the next time it is touched; run `oo-ratchet oo rebaseline
  --reason "avg_complexity leaves out constructors without a branch"` once
  per repository (vox, quarry, lux, z-spec) after upgrading. `goal show`
  counts a file over 5 as an `oo` gap whatever the recorded score, so
  re-recording does not clear it: vox gains 3 `oo` gaps against an enforced
  allowance of 0, punt-kit 9 and z-spec 2, both advisory (PL-2472).
- `hollow-class` judges a class that is built and called once by the rewrite
  it asks for. The public method as a function takes its own parameters and
  the constructor's; each private method takes its own and one for each field
  it reads. The class is reported when none of those functions would take
  more than 4 parameters, the `avg_params` target, and, for a class with
  helpers, no method changes a field. A class beside the module functions
  that do its work is judged by the same rewrite.
  Before, a class with one method was reported at any size, so the rule could
  order a rewrite that the `oo` gate then refused, and a class with a private
  helper and two fields was never reported, so pulling one helper out of a
  method hid the finding. Across vox, lux, punt-kit, quarry and this
  repository the change removes 14 findings, each a rewrite into a function
  of 5 to 11 parameters, and adds 27. `design check` fails only on a finding
  a change adds, so existing classes do not fail it; `goal show` counts the
  added ones as `design` gaps (PL-2476).
- The cohesion score (`max_lcom`, `avg_lcom`) follows calls inside a class. A
  method now uses the fields of every method of its own class that it reaches
  through `self.X`, so a public method that works only through private helpers
  is no longer counted as sharing no data with them. Scores can only fall.
  Measured on vox: files over the average limit of 0.5 go from 69 to 17.
  Adopters (vox, quarry, lux, z-spec): after upgrading, run
  `oo-ratchet coupling rebaseline <src> --reason "cohesion score follows
  calls" --source PL-2467` and commit the baseline and audit files.
  `coupling update` does not record a limit metric that moves under its limit
  and rewrites only touched files, so it would leave the old, higher values
  as the recorded caps (PL-2467).

- `misplaced-function` no longer reports a function whose move onto the class
  of its first parameter, or of its return annotation, would make an import
  circle: the function uses, at run time, a project class of another module,
  and importing that module loads the module of that class. Before,
  `hollow-class` and `misplaced-function` gave opposite orders for such code
  and no form of it satisfied both. Measured on vox, lux, biff, punt-kit and
  quarry: no finding changes (PL-2470).
- `misplaced-function` does not report a function when the layer table
  forbids the move: the function names a project class of a module that the
  layer of the class's module may not import, or imports such a module in its
  own body. A function that builds an adapter's device class cannot move onto
  a domain class. Both forms of the layer table count.
  A module in no layer forbids nothing. Measured on vox, lux, punt-kit, quarry
  and this repository: three findings go away, one in vox
  (`sounddevice_output_stream`) and two in punt-kit (`tap_owned_paths`,
  `tap_sibling`); nothing is added (PL-2474).

- The OO gate's `max_complexity` (target 10) is a ceiling, as `module_size`,
  `avg_params` and `avg_complexity` already are. A file whose most complex
  function moves at or under 10 has neither regressed nor improved: a method
  moved onto the class that owns its data may take a file from 1 to 2. A rise
  across 10, or any rise over it, still fails `oo check`, and a fall over 10
  still improves. `oo rebaseline --file` on such a file records no waiver,
  because none is needed. The baseline and audit file formats are unchanged
  (PL-2454).
- The coupling gate's cohesion scores, `max_lcom` (target 0.8) and `avg_lcom`
  (target 0.5), are ceilings, as `efferent_coupling` already is. A score that
  moves at or under its limit is neither a regression nor an improvement: a
  cohesive class may gain a method, and splitting a class that already meets
  the target earns nothing. A rise across the limit, or any rise over it,
  still fails `coupling check`, and a fall over the limit still improves. The
  limit is the default target or the file's `caps` value, held to what the
  comparison base grants. A scoped `coupling rebaseline --file` records such a
  move under `within_limit` in the audit line. The baseline and audit file
  formats are unchanged.
- `coupling update` no longer counts a file as improved when its only change
  is a ceiling metric (`efferent_coupling`, `max_lcom`, `avg_lcom`) moving at
  or under its limit. The summary line and the audit `files_improved` count new
  rows and rows with a strictly better metric. The move is still in `deltas`.
- `design`: `misplaced-function` no longer reports a function that only passes its first parameter on, or whose first parameter is an interface (a `Protocol`, an `ABC`, or a class with an `@abstractmethod`). It reported the function that `hollow-class` told the reader to write (PL-2453).
- The fixed advice of `goal show` names the fix that leaves less code first.
  A forbidden import: pass in what the importer needs or move the code, and
  add a Protocol only when it must call out. An IO edge: do the IO in an
  adapter and pass the result in. A module over a size limit: delete what
  nothing uses, then split. A thick entry function: move the branching into
  an existing class or a module function, where it said "into a class".
- The guide `goal guide` prints has two new rules: prefer deleting, inlining
  or merging before adding a class, a Protocol or a module; and do not clear
  a gap with a class that has no state of its own or only carries another
  class's fields (PL-2448).

### Fixed

- The `oo` gate no longer counts an `__init__` as a violation on a class
  decorated `@dataclasses.dataclass(...)`, the dotted and called form. The
  other three spellings were already recognised (PL-2488).

- `hollow-class` no longer reports a class one of whose methods stores,
  passes or returns its own instance (`LOG.append(self)`, `use(self)`, a
  method that returns `self`). The instance can outlive the call that built
  it, and a function has no instance to hand on, so the rewrite the rule
  ordered could not be written. Reading a field, asking the type
  (`type(self)`, `isinstance`) and `return self` in `__new__` hand nothing
  out. No class in this repository, vox, lux or quarry changes (PL-2487).

- `oo log`, `coupling log` and `suppressions log` print the audit history
  oldest first by timestamp. They printed the file's order, and a merge puts
  one branch's rows after the other's whatever their times. The audit file
  itself is not rewritten. `status` names the same newest entry as each
  gate's last audit; it named the file's last line (PL-2486).

- `hollow-class` reports a class whose one instance sits in a field of
  another hollow class. It reported a class only when every use built it and
  called its method on the spot, so a class that a hollow class built in its
  constructor and called once was never reported; rewriting the keeper as a
  function then turned the kept class into a new finding, and `design check`
  refused the fix the rule had ordered. A kept instance now counts as a use on
  the spot when the keeper stores the field once, calls it once outside any
  loop, and is itself only built and called on the spot; a chain of such
  classes reports each one. Measured: vox 53 to 55 `hollow-class` findings,
  lux 33 to 34, quarry and punt-kit unchanged (PL-2484).

## [0.11.1] - 2026-12-08

### Fixed

- `hollow-class` reports a class that reads its own name in its own body.
  `Price.LIMIT` or `Price._helper(...)` inside `Price` counted as a use that
  keeps an instance, so the class was never reported. Three mentions of a
  class's own name in its body no longer count: the return annotation of its
  constructor, the name as the owner of an attribute that is not a method
  decorated with anything but `@staticmethod`, and the name inside `isinstance` or `issubclass`. Any other
  mention still keeps the class: a method annotated `-> Price`, the class
  stored, returned or passed on, a class method called through the name. It
  adds 14 findings across vox (8), punt-kit (1), quarry (1) and this
  repository (4), and removes none (PL-2479).
- An audit log line whose `deltas` give a file a value that is not a list,
  such as a hand-written `"reply_delivery.py": {"new": true}`, no longer
  fails every gate that reads the log. 0.11.0 refused the whole log with
  `'deltas' values must be lists of numbers`, so vox's OO check failed on any
  change to `src/` (PL-1961). The value waives nothing and is dropped, as
  0.10 and earlier dropped it; the line's well-formed metrics are kept. A
  list holding a non-number (`[1, "bad"]`, `[true]`) still fails closed.
  The record keeps the line's `deltas` as written, so a dropped value neither
  makes a later clean waiver look like history nor disappears when the log is
  rewritten.
- A usage error no longer crashes with `AttributeError: module 'typer' has
  no attribute 'TyperException'` (exit 1) when typer is older than 0.28: the
  dependency floor is now `typer>=0.28`, the first release with
  `TyperException`, and the error exits 2 as documented (PL-1963). A project
  that locks an older typer, as quarry did at 0.21.1, moves to 0.28 or later
  with this release.

## [0.11.0] - 2026-12-08

### Added

- `oo-ratchet status [SRC]` prints each gate's baseline size and last audit
  entry, and how many goal checks are met. It writes nothing. It reads each
  gate's files under the root that gate uses (the working directory's
  repository for `oo`, `coupling` and `suppressions`, the source's for
  `layers`). It decodes each state file, the suppressions relax ledger
  included, with its gate's own decoder and reads a legacy root file in
  place, naming it (a legacy relax ledger too). Only a path with no directory
  entry is `none`. It exits 2 on a missing or file source; on a state path
  that is a dangling link, a FIFO, a directory or a device, checked before any
  open so a FIFO never blocks it; on a state file that is present but cannot
  be opened or decoded; on a state layout the gates refuse (a linked state
  directory, a file in two places); and on a goal `goal show` refuses, an
  empty `[tool.oo-ratchet.goal]` table included.
- `oo-ratchet install [--no-plugin]` registers the Claude Code plugin
  `oo-ratchet@punt-labs` at user scope; a failed `claude` command exits 1. It
  reads and checks `claude plugin list --json` before it changes anything,
  then `claude plugin marketplace list --json`: only the user-scope entry is
  the plugin, and a `punt-labs` marketplace from another source exits 1
  naming both sources. Output that is not UTF-8 is read with replacement
  characters, so it ends in the same exit 1 and `{"error": ...}`. git never
  prompts under it (`GIT_TERMINAL_PROMPT=0`), and the HTTPS fallback, said on
  stderr, follows the caller's own `GIT_CONFIG_COUNT` entries; a count that is
  not ASCII decimal digits exits 1. It is skipped
  under `--no-plugin`, `OO_RATCHET_NO_PLUGIN=1`, or without `claude` or
  `git`; any other non-empty `OO_RATCHET_NO_PLUGIN` installs the plugin and
  names the variable and its value in a warning on stderr, which `install.sh`
  users see too. `oo-ratchet uninstall` removes the user-scope plugin, then
  the `punt-labs` marketplace when no `@punt-labs` plugin is left in any
  scope and it comes from `punt-labs/claude-plugins`; a failed listing or
  removal exits 1. A failure
  under `--json` is also written to stderr.
- `install.sh` takes `--no-plugin` (or `OO_RATCHET_NO_PLUGIN=1`) to install
  only the CLI, `-h`, and refuses an unknown option with exit 2. It skips the
  plugin itself when `claude` or `git` is missing and then says how to add it
  later. Its plugin step runs `oo-ratchet install`, and it no longer writes
  the HTTPS rewrite into the global git configuration. It exits 1, naming the
  step on its last line, when `oo-ratchet install` (with or without
  `--no-plugin`) or `doctor` fails, and never prints a success line after a
  failure.
- `oo-ratchet version` prints `oo-ratchet <version>`, and `oo-ratchet version
  --json` prints `{"name": "oo-ratchet", "version": "<version>"}`, as the
  Punt Labs CLI standard asks (CLI-1). `version -h` prints its usage and
  exits 0. Any other argument exits 2; under `--json` it also prints one
  `{"error": ...}` object.
- The README's Quick Start leads with the pinned `curl … | sh` one-liner,
  with a manual install, a verify-before-running path and the development
  dependency path below it. `docs/REFERENCE.md` states what exit 0 proves
  for every command.

### Fixed

- A baseline, audit log or relax ledger holding an integer of more than 4300
  digits is refused as an unreadable state file, with the file named, by
  every gate, its `log` verb and `status`, instead of crashing with a
  `ValueError`: a gate `check` fails (exit 1) and `status` exits 2.
- A malformed line in the oo or coupling audit log is reported with the
  audit file's path (or, for the base commit's copy, the commit), where the
  message used to name only the line. `install` and `uninstall` fail with
  exit 1 and the listing named on a `claude` listing or a `GIT_CONFIG_COUNT`
  too long for Python to read, instead of exiting 2.
- The coupling gate's LCOM counts a call through a field, `self._run(...)`
  where `_run` holds an injected callable, as a use of the field `_run`. It
  used to drop every `self.X(...)` call target, so a class whose `__new__`
  stores callables and whose methods call them scored LCOM 1.0 though every
  method used the same fields. Only an attribute the class stores (assigned
  on `self`, annotated or assigned in the class body, or in `__slots__`) counts
  when called through; a call to a method, defined on the class or inherited,
  is still left out as dispatch (PL-1951). A class-body alias of a method,
  or a `staticmethod`/`classmethod`/`property`/`cached_property`/
  `partialmethod` binding, is a method, not data. `coupling update` records
  only touched files, so after upgrading record the lower values of the
  files that fell with `coupling rebaseline SRC --file PATH --reason TEXT`
  (repeat `--file`), an audited write; until then the committed baseline
  keeps the old, higher values, which the new scores still pass. The change can only lower an adopter's LCOM values, never raise
  them; this package's own per-file LCOM values did not move.
- `check` on `oo`, `coupling`, `suppressions` and `layers`, and `update` on
  `oo` and `coupling`, given a `--base-ref REF` that does not resolve, name
  that ref: `FAIL: cannot resolve --base-ref REF with an in-tree baseline
  present`. They used to blame an unfetched origin/main and advise passing
  `--base-ref`, which the run had already done (PL-1945). Without
  `--base-ref` the message is unchanged. The exit code stays 1 and nothing is
  written. A ref holding a newline or another non-printable character is shown
  escaped, so the failure stays one line.
- The same verbs given `--require-base` and a `--base-ref REF` that does not
  resolve name that ref too: `FAIL: cannot resolve --base-ref REF and
  --require-base is set`, in the text report and in the `--json` report
  lines. They used to print `FAIL: base ref unresolvable and --require-base is
  set`, which names no ref; that text stays for `--require-base` without
  `--base-ref` (PL-1958). The diagnostic log line names the new kind:
  `Operation refused: base-ref-unresolvable` where it read
  `base-unresolvable`. `coupling rebaseline` (with or without `--file`) and
  `coupling relax` given a `--base-ref` that does not resolve show the ref
  escaped on one line; the whole-tree rebaseline used to print the ref a
  second time below the failure. An empty or blank ref is shown quoted
  (`--base-ref ''`). The exit code stays 1 and nothing is written.
- `oo`, `coupling` and `suppressions` given a `--base-ref` outside any git
  repository fail with `FAIL: --base-ref REF needs a git repository; PATH is
  not inside one`. With `--require-base` they used to blame the ref; without
  it they passed as a first adoption, though no named commit can exist there.
- `coupling update` refused for an unresolvable base advises `coupling
  rebaseline --reason TEXT`; it used to advise `coupling rebaseline` alone,
  which refuses without a reason once a baseline exists.

### Changed

- The CLI is a noun-verb command tree, `oo-ratchet <noun> <verb> [SRC ...]
  [options]`, built with Typer. Each action that was a flag is now a verb:
  - `oo`: `show` (`--per-file`), `check`, `update`, `reconcile`, `audit`,
    `rebaseline` (`--reason` required; a repeatable `--file` resets only those
    files), `relax` (`--file`, `--justify`), `log`.
  - `coupling`: `show`, `check`, `update`, `rebaseline`, `relax`, `log`.
  - `suppressions`: `show`, `check`, `update`, `rebaseline`, `relax`, `log`.
  - `layers`: `show`, `check`, `update`, `suggest`.
  - `design`: `list` (no base), `diff --base-ref REF`, and `check --base-ref
    REF`, which exits 1 when the change adds a finding of a gate-capable rule.
  - `goal`: `show`, `summary`, `propose`, `guide`. `doctor` and `version` stay
    top-level commands.
- `--json`, `-v`/`--verbose` and `-q`/`--quiet` are accepted before the noun or
  after the verb, not between them. `-v` echoes diagnostic logging to stderr;
  `-q` echoes only errors. Giving both is a usage error.
- Under `--json` stdout holds exactly one JSON value. A run that reached a
  verdict, passing or failing, prints its report (`command`, `exit`,
  `report`); a run that reached no verdict (a usage error, a refused input,
  unreadable state) prints `{"error": "<message>"}`.
- A missing source directory is an input error: `oo-ratchet <noun> <verb>:
  error: Not found: <src>` on stderr, exit 2. It used to print `Not found:
  <src>` on stdout and exit 1.
- A blank `--reason` on any `rebaseline` is refused before anything runs, with
  exit 2 and one stderr line. The first baseline no longer accepts a blank
  reason; `update` creates the first baseline.
- A global flag given between the noun and the verb names where it goes:
  `--json goes before the noun or after the verb.`
- `goal` reports an unreadable source as `incomplete scan`, as every other gate
  does, and an unexpected failure as one `oo-ratchet goal <verb>: error:
  failed unexpectedly: ...` line; the traceback stays in the diagnostic log.
- The usage event of a refused run (`Finished <gate> gate: invalid`) is logged
  at INFO, so stderr holds only the error line unless `-v` is given.
- `-h` and `--help` answer at every path: `oo-ratchet -h`, `oo-ratchet oo -h`
  and `oo-ratchet oo check -h`.
- A noun without a verb (`oo-ratchet oo`) exits 2 and names the noun's verbs.
- A usage error prints `oo-ratchet: error: <message>` and `Run oo-ratchet -h,
  or the command with -h, for its usage.` on stderr and exits 2. An input
  refusal prints `oo-ratchet <noun> <verb>: error: <message>` and exits 2.
  Ctrl-C exits 130.
- A bare `oo-ratchet` prints the help to stdout and exits 0, as `--help` does.
  It used to exit 2.
- An unknown first word is reported as `No such command '<word>'.`, not
  `unknown gate`, because `doctor` and `version` are commands too. It still
  exits 2.
- A crash in any command (an exception the gate did not expect, or a working
  directory that no longer exists) exits 2 with
  `oo-ratchet <noun> <verb>: error: failed unexpectedly: <Type>: <message>` on
  stderr, after the `Finished <noun> gate: error` log line, and with
  `{"error": ...}` under `--json`. The traceback goes to the diagnostic log
  (and to stderr under `-v`), and the usage event records `error`.
- `coupling rebaseline` without `--file` fails closed on its base: a
  `--base-ref` that does not resolve, or `--require-base` with no base, writes
  nothing and exits 1. It used to ignore `--require-base`.
- `coupling relax` fails closed on a `--base-ref` that does not resolve:
  it writes nothing and exits 1. It used to judge the waiver against the
  working tree's caps alone and write it.
- `--reason`, `--justify` and `--source` refuse an option as their text:
  any `--` word, or a `-` followed only by letters such as `-v` or `-hv`
  (`--reason --allow-ci-write` from an empty `$REASON`), exit 2, before
  anything is written. The audit used to record the flag as the reason or
  the source, and the run lost it.
- The plugin commands tell the person to run `uv tool upgrade punt-oo-ratchet`
  when the installed CLI predates the noun-verb commands.
- `suppressions log` names the file and its counts on a relax row
  (`src/pkg/x.py 1 -> 3: <reason>`) and leaves the Total column empty. It used
  to show the one file's count as the total.

### Removed

- `oo-ratchet --version`. Use `oo-ratchet version`, the one spelling the CLI
  standard allows. `--version` now exits 2 as an unknown option.
- The per-gate action flags, with no aliases; each old spelling is now a usage
  error that exits 2:
  - `--check` → `check`; `--update` → `update`; `--reconcile` → `reconcile`.
  - `--audit-completeness` → `audit`; `--log` → `log`.
  - `--rebaseline` → `rebaseline --reason TEXT`.
  - `--rebaseline-files a,b` → `rebaseline --file a --file b --reason TEXT`.
  - `--relax FILE` → `relax --file FILE --justify TEXT`.
  - `--threshold` → `show --per-file`; a gate with no action flag → `show`.
  - `layers --suggest` → `layers suggest`.
  - `design` without a base → `design list`; `design --base-ref REF` →
    `design diff --base-ref REF`; `design --base-ref REF --enforce` →
    `design check --base-ref REF`.

## [0.10.0] - 2026-12-07

### Added

- `[tool.oo-ratchet.goal.suppressions.accept]` names per-file ignores a
  repository keeps on purpose, as `pattern = [rules]`, for example `"tests/*" =
  ["S101"]`. Each pair stops counting as a gap in the goal and in the advisor's
  fixes. The gate, its baseline and its audit format are unchanged, and
  `goal show --base-ref` warns when `accept` gains a pair. Without the table
  nothing changes.

### Fixed

- `goal propose` no longer throws away a plan because a step names
  `pyproject.toml`, `Makefile`, a baseline, `.github` or `.git`. The top cause
  of this package, twelve per-file ignores in `pyproject.toml`, could not be
  planned, because every reply that named that file was refused whole. A plan
  may name any file inside the repository. The one refusal left is a path that
  is not a plain path inside it (absolute, `..`, a backslash, a trailing slash
  or an empty part), and its message now says so and names the fallback,
  `oo-ratchet goal show --next 3`. The reply shape tells the model a step names
  one file, never a directory.

### Removed

- The `protected` setting of `[tool.oo-ratchet.goal.llm]` and the protected-path
  list behind it. A config that sets `protected` now exits 2 as an unknown key.
  No adopter of vox, quarry, lux or z-spec sets it.
- The telemetry outcome `rejected-protected` of `oo-ratchet.goal.proposal` is
  now `rejected-path`.

### Changed

- An audit log line whose `files_scored`, `files_improved` or `files_regressed`
  is not a whole number, whose `reason`, `source`, `commit` or `ts` is not a
  string or null, or whose `removed` is not a list of paths now stops the gate
  with a `StateError` naming the line. A non-list `removed` used to crash with
  a `TypeError`, and a string `removed` was read as single characters. The
  audit logs of vox, quarry, lux, z-spec and biff hold no such line.

## [0.9.6] - 2026-12-06

### Fixed

- `oo --check` and `coupling --check` fail on a baseline row keyed outside the
  repository, which they used to pass without judging. `--update --base-ref REF`
  drops such rows. No baseline of vox, quarry, lux or z-spec holds one.
- On a file system that ignores letter case, a source directory typed in other
  letters than on disk (`src/PKG` for `src/pkg`) passed `--check` with nothing
  judged, and `--update` recorded rows no check reads. Every ratchet action now
  refuses it with exit 2. When the repository directory itself is respelled,
  the refusal now says why.

## [0.9.5] - 2026-12-06

### Changed

- An allowance is debt to pay down. With every target met, `goal show` lists the
  gaps the allowances cover as the next fixes, and the `goal guide` session
  works them and lowers each `allow` to the count reached. It never raises one.
- This package's coupling allowance is down from 30 gaps to 15.

## [0.9.4] - 2026-12-05

### Fixed

- The improve loop records each round's new scores with the audited `--update`
  before the repository's checks. Without it, a round that only improved the
  code failed `oo --check` as `baseline out of date` and was reverted (PL-1912).
- The plugin's `summary` command leaves the starting commit to the CLI unless
  one is named; `check` and `update` compare with another base branch given
  `--base BRANCH`; `goal` can edit the `design-advisory` allowance (PL-1911).

## [0.9.3] - 2026-12-05

### Added

- A reviewed layer-policy change can tighten the policy on a repository that
  already has baseline rows. With `--allow-config-change`, `layers --check` and
  `layers --update` accept a baseline row the base lacked when the import is in
  the code at the base commit, the base policy allowed it and the current policy
  condemns it. Every other new row still fails as `baseline grown`, except that
  a domain module's IO-import edges are still accepted without these conditions,
  as before. The base commit is checked out and scanned only when such a row is
  present and the policy changed. When the base cannot be scanned, no row is
  accepted and the report says why, naming the base commit; code at the base
  that does not parse fails with one line. A scratch worktree that cannot be
  removed is reported. The audit entry records `config_change: true`, the base
  commit as `base`, and the rows under `added`. The post-merge `--tripwire` run
  applies the same rule against its own base commit, the one before the merge,
  while `--update` uses the merge base of `origin/main` (PL-1902).

### Fixed

- The plugin's `check` command runs the `layers` gate when there is no ring
  table, and reports the failure CI would report, instead of skipping the gate.
- The plugin's `check` command no longer says a gate passes whenever its
  baseline is missing at the comparison commit. It reports a gate as not
  checked only when the gate prints `first-adoption bootstrap pass`.
- The plugin's `setup`, `goal` and `update` commands read and edit the
  `pyproject.toml` the CLI reads, the nearest one above the source, instead of
  the repository root's. In a nested project the root file was ignored. Inside
  a git submodule the search goes on into the containing project, as the CLI's
  does.
- The plugin commands leave the source directory out when
  `[tool.oo-ratchet]` declares `roots` and `namespace`; passing one root made
  the CLI ignore `roots` and read another `pyproject.toml`.
- The plugin's `setup` command creates a missing `pyproject.toml` at the root
  of the checkout that holds the source, which for a nested repository is not
  the outer root: the CLI never read the outer file.
- Every plugin command states one working directory for its `oo-ratchet` and
  `git` calls: the root of the checkout holding the source, or the directory of
  the `pyproject.toml` declaring `roots`. Running from an outer repository's
  root read and wrote the outer state, and a check there could pass untested.
- The plugin manifest's description no longer names `/oo-ratchet:improve`,
  which does not exist under the development plugin name.
- `oo`, `coupling` and `suppressions` refuse a source or a named file outside
  the repository (exit 2, nothing written). They recorded absolute and
  `../` rows in the working directory's baseline, and `--check` then passed
  over them. A path counts as outside when it leads there after symbolic links
  are followed, so `oo`, `coupling`, `suppressions` and `layers` now also
  refuse a package holding a module linked to a file outside the repository.
  A nested repository, submodule or linked worktree inside the repository is
  outside it too; run the gate from inside it. A named or source path the
  file system cannot answer for stops the run (exit 2) and names it.
  The refusal covers `--check`, `--update`, `--reconcile`, `--rebaseline`,
  `--rebaseline-files`, `--relax` and `--audit-completeness`; the read-only
  views are unchanged. A baseline that already holds an outside row is
  repaired by `--update --base-ref REF` or `--rebaseline --reason TEXT` on a
  source inside the repository. Baseline formats are unchanged. Adopters
  affected only if they gate such paths: vox, quarry, lux and z-spec
  (PL-1903).

## [0.9.2] - 2026-12-05

### Changed

- `coupling` treats `efferent_coupling` as a ceiling: a file's count of
  internal imports may rise up to its limit (10, 15 for `__main__.py`, or its
  configured cap) without a regression, so a layering fix no longer needs
  `--rebaseline-files`. Over the limit any rise still regresses, and
  `--check` and `--rebaseline` no longer count a fall that stays under it as an
  improvement (`--update` still counts every row it changes). The other
  coupling metrics are compared as before. `--check`, `--update`, `--relax` and
  the `--rebaseline` counts now judge `__main__.py` and capped files by their
  own limits. A cap raised or deleted by a change does not loosen that
  change's comparisons; record the rise with `--rebaseline-files --reason`. A
  `--rebaseline-files` audit row lists rises and falls under the limit, and
  within-limit metrics the row lacked, in a new `within_limit` key. Baseline formats are unchanged. Adopters that run
  `coupling`: vox, quarry, lux and z-spec (PL-1900).

### Fixed

- `coupling` rejects a cap that is not a finite number, gives the relaxed
  entry-point limits only to files named exactly `__main__.py` (it gave them to
  any name ending that way), and judges a metric missing from a baseline row by
  the file's target instead of skipping it.
- Every gate, and `goal show`, `goal summary` and `goal propose`, now runs
  without a source directory: with no positional source, no `--namespace`, and
  neither `roots` nor `namespace` configured, it uses the package under `src/`
  named like the `[project]` name, or the only code under `src/` when that is a
  package, and names it on stderr. It used to exit 2 with "the following
  arguments are required: src". It still exits 2, saying what to pass, when the
  choice is ambiguous. A named source or configuration still wins (PL-1890).
  `goal summary` without `--since` starts where the branch forked from `main`
  on its first-parent history (the merge base when `main` was never merged
  in), and exits 2 naming the missing
  `origin/main` when there is none.
- The plugin commands no longer ask for what they can work out.
  `/oo-ratchet:improve`, and the guide that `oo-ratchet goal guide` prints,
  default to one round when `--rounds` is missing or invalid. A command with no `SRC` and no configured
  source directory uses the package under `src/` named like the `[project]` name,
  or the only code under `src/` when that is a package, and says which. `check`, `summary` and `update` run
  `git fetch origin main` (with a permission prompt) when `origin/main` is
  missing, instead of telling you to. `check` on a detached HEAD runs the
  stricter gate without the release waiver instead of asking for the branch.
  Every argument still works and overrides the default.

## [0.9.1] - 2026-12-03

### Changed

- `punt-oo-ratchet` requires `openai>=3.62,<4` (it required `>=2,<3`), so it
  installs beside vox, which locks openai 3.x, without downgrading it. An
  adopter locked below 3.62 (vox locks 3.59.0) moves its openai to 3.62 in the
  same change that bumps oo-ratchet. openai 3
  replaces `httpx` with `httpx2`; the advisor's HTTP client and its quieted
  loggers (`httpx2`, `httpcore2`) follow. On 0.9.0 with openai 3 installed,
  every `oo-ratchet` command failed at import with `No module named 'httpx'`.
  `httpx2` and `anyio`, which the advisor imports, are declared dependencies
  with openai's own ranges.
- The advisor reports a transport error that openai 3 leaves unwrapped
  (`httpx2.HTTPError`, `InvalidURL`, `CookieConflict`, anyio's
  `BrokenResourceError` and `ClosedResourceError`) as a model failure, not a
  traceback.

### Fixed

- `design`'s `domain-io` rule reports a domain import of `httpx2`, as it does
  `httpx`.

## [0.9.0] - 2026-12-02

### Added

- `oo-ratchet doctor` has an `install` line: `editable install of <checkout>` for
  an editable install, and `not editable: ...` for a release or any other
  install. The dev commands run it before their work, because `oo-ratchet goal
  guide` prints the same guide for a release.

### Changed

- `oo --rebaseline`, `coupling --rebaseline` and `suppressions --rebaseline`
  require a non-blank `--reason TEXT` once a baseline exists, and exit 2
  without one. The first baseline needs none, so the adoption step in
  punt-kit's `python-oo-adoption.md` runs as before. Adopters vox, quarry, lux,
  z-spec and punt-kit: a script or Makefile target that resets an existing
  baseline without `--reason` now stops with a usage error; add the reason.
  `suppressions --rebaseline` without a reason exited 1 before.
- `oo --rebaseline-files` and `coupling --rebaseline-files` without a
  non-blank `--reason`, or with an empty path list (`,`), exit 2, not 1, like
  every other usage error.
- The `oo --rebaseline` audit line records the reason and every changed metric
  as `deltas` (`{file: {metric: [before, after]}}`), the shape coupling's
  `--rebaseline` already wrote. It wrote `deltas: {}` and no reason before. No
  key is added to the audit format. A metric the scorer no longer emits is
  recorded as `[before, 0.0]`, for oo and coupling.

### Fixed

- On Python 3.14 the gates fail on an unreadable `pyproject.toml`, baseline,
  audit log or relax ledger instead of reading it as missing. Python 3.14's
  `Path.exists`, `is_file` and `is_dir` return `False` on a permission error,
  where 3.13 raised, so `oo-ratchet suppressions` passed on default settings
  when its config sat behind a permission error. Every gate now asks the file
  system directly: only a missing path is absent, and any other error fails the
  run with `Gate state unreadable`. An unreadable telemetry setting still turns
  capture off and never fails a gate. CI tests Python 3.13 and 3.14. Adopters
  vox, quarry, lux, z-spec and punt-kit running on Python 3.14 get the
  fail-closed behavior on upgrade; no baseline or audit format changed.
- An independent git repository nested inside another project no longer reads
  that project's policy. The search for the nearest `pyproject.toml` (the
  `layers` table used by `layers` and `design`, the goal, telemetry and
  source-selection settings) stops at the first checkout root: a `.git`
  directory, or a `.git` file of any checkout git does not place in a
  superproject (`git rev-parse --show-superproject-working-tree` prints
  nothing), such as a linked worktree or a `--separate-git-dir` repository. A
  `.git` entry that cannot be classified (a missing, unreadable, empty or
  non-directory gitdir, a dangling `.git` symlink, a fifo) fails the run with
  an error naming it, exit 2. Before,
  the `layers` and `design` search crossed it: a repository with no
  `pyproject.toml` of its own, checked out inside a configured project, took
  that project's layer table (`layers` failed and `design` reported every
  module as `unlayered-module`). The same leak reached the base-commit scan of
  `design --base-ref`, whose checkout is a linked worktree under `TMPDIR`. A
  `--namespace` source inside a nested repository is no longer claimed by the
  `pyproject.toml` of the directory the command runs from. A submodule, as git
  identifies it, still reads the project above it when it has no
  `pyproject.toml`; the telemetry and source-selection search, which used to
  stop at every `.git` file, now reads it too. This reverses the PL-1712 rule
  that a config above a `.git` file is not adopted. For the adopters vox, quarry,
  lux, z-spec and punt-kit, a `pyproject.toml` inside their own repository is
  read as before.
- `oo --rebaseline`, `coupling --rebaseline` and `oo --reconcile` given a source
  that covers only part of the baseline (one file, or a subpackage) no longer
  rewrite the baseline with that part alone, which turned the gate off for
  every other file. They refuse with exit 2 and write nothing, naming the
  recorded files the source leaves out and pointing to `--rebaseline-files
  PATH --reason TEXT`. A row whose file was deleted from disk is still dropped.
- `oo --rebaseline` and `coupling --rebaseline` no longer drop the row of a
  recorded file that fails to parse, which stopped gating that file. The
  reset stops with exit 2 (`incomplete scan: <file> could not be parsed`) and
  writes nothing, as every ratchet action does.
- Every write that drops a row for a deleted file (`--update`, `--reconcile`,
  `--rebaseline`, oo and coupling) now treats a file as deleted only when its
  exact name is missing from its directory. A directory the file system will
  not answer for fails the gate as unreadable state (`Gate state unreadable`),
  writing nothing, rather than dropping its rows; a file renamed only in case
  (`a.py` to `A.py`) on macOS no longer makes every reset refuse.
- A baseline or ledger never changes without its audit line, for oo,
  coupling and suppressions (`--update`, `--reconcile`, `--rebaseline`,
  `--rebaseline-files`, `--relax`). The file is replaced whole, keeping its
  mode, so a failed save leaves it byte-identical. When the audit line cannot
  be written, the audit log is cut back to its previous length (no torn line
  breaks a later `--check`) and the previous file is restored, or a first one
  removed. A read-only state directory fails the gate with `cannot write
  <file>`, exit 1, instead of a traceback.
- `--rebaseline` over a baseline that still records a metric the scorer no
  longer emits no longer crashes; the audit line records the metric as
  `[before, 0.0]`.
- A gate that cannot see all of its input now stops with exit 2 and names the
  cause, instead of passing over the part it read (PL-1822). Adopters vox,
  quarry, lux, z-spec and punt-kit see this when their tree has one of these:
  - `oo-ratchet coupling SRC` (with or without `--threshold` or `--json`) exited 0
    when a module did not parse, printing an empty row for it. It now exits 2
    and prints `ERROR: <file> could not be parsed: <cause>`. The `oo` views,
    which exited 1 with the same empty row, also exit 2 with that line.
  - A subdirectory the scan cannot list (no read permission) was skipped, so
    every gate could pass without measuring it. Every gate now exits 2 with
    `incomplete scan: cannot read <dir>: <reason>`.
  - A checkout git refuses to open (for example "detected dubious ownership")
    was read as "not in a repository", and the gates fell back to the cwd for
    their configuration and cap keys. Only git's "not a git repository" answer
    is read that way now; any other refusal exits 2 with git's message.
  - A module anywhere in the scan that does not parse stops every ratchet
    action (`--check`, `--update`, `--reconcile`, `--rebaseline`, `--relax`,
    `--rebaseline-files`, `oo --audit-completeness`) with exit 2, whether or
    not the diff touches it.
    `--check` used to pass ("No Python files touched -- trivial pass") when
    the unparseable module was outside the diff, and `--update` refused only
    the touched one and wrote the rest. Nothing is written now.
  - A module the scan cannot read (permissions, not UTF-8, a package
    `__init__.py` coupling reads) exits 2 with `cannot read <file>: <reason>`,
    no longer `FAIL: touched file(s) failed to parse` or an error row. This
    holds in every gate: `suppressions` and `layers` exited 1 with a plain
    `FAIL`, and `design` exited 0 listing the module as skipped.
  - `layers` exits 2 on a module that does not parse (`incomplete scan: <file>
    could not be parsed`); it exited 1 with `FAIL: cannot read or parse`.
    `design` without `--base-ref` still lists such a module as skipped and
    exits 0.
  - `oo --audit-completeness` printed `PASS: baseline complete` while a module
    absent from the baseline did not parse. It now exits 2 naming the module.
  - `oo-ratchet oo FILE` on a single file that does not parse exited 1 with
    `FAIL: cannot score FILE`, for views and actions alike. It now exits 2 with
    `ERROR: FILE could not be parsed: <cause>` (views) or `incomplete scan:
    FILE could not be parsed` (actions), as for a directory.
  - On Python 3.14 a source under a directory the user cannot search read as
    missing: `oo`, `coupling`, `suppressions`, `layers` and `goal` printed
    `Not found: <src>` and exited 1. They now exit 2 with `cannot tell whether
    <src> exists: <reason>`.
  - Under a translated git (for example `LC_ALL=de_DE.UTF-8`), `git show`
    reported a missing baseline in German, and `oo --check` on a repository
    with no committed baseline exited 1 instead of passing as a first
    adoption. Every git call now runs in the C locale.
  - A configured root glob (`roots = ["parts/*/ns"]`) silently dropped a
    directory it could not list, so `oo --check` and `coupling --check` passed
    a regression inside it. It now exits 2 with `cannot read <dir>`.
  - A git command that fails (a ref that points at a missing object, a merge
    base git cannot compute, a missing git binary) exits 2 with git's message.
    Only a ref that does not exist is "unresolved"; before, every git failure
    was, and without `--require-base` or a baseline it passed as a first
    adoption. git runs in the C locale, so its messages are read the same in
    every language. A single-file source finds its repository from the
    file's directory.
  - `oo-ratchet coupling .` run inside the package named the package `""`, so
    no absolute import resolved and a real import cycle reported 0. The package
    name now comes from the absolute path, and the result matches a run from
    the parent directory.
- `/oo-ratchet:setup` no longer puts an unclassified module into `domain` because
  it reaches no IO: the suggester leaves a module with no declared or named intent
  unclassified, and setup now does the same. When modules stay unassigned, setup
  leaves the `layers` allowance at 0 and says that setup is not complete, rather
  than reporting the goal as met.
- `/oo-ratchet:check` adds `--allow-no-improvement` to the `oo` gate on
  `release/*` and `post-release/*` branches, as CI does, so it no longer reports a
  failure CI would not.
- `/oo-ratchet:improve` takes a `SRC` argument, or finds the package directory the
  way the other commands do, and uses it for `SOURCE_DIR` in the guide.
- The `-dev` twins name `/oo-ratchet-dev:NAME-dev` as their follow-up commands,
  not the production commands.
- `layers --check` with a base no longer lets a relabel of declared layers drop a
  baselined edge without `--allow-config-change` (PL-1388). With declared layers,
  a module present at the base that moves to a layer permitting an import its old
  layer did not, or that a layer may now import when it could not import the
  old layer, fails the check as `layer membership changed`; a move that narrows
  both directions passes, and so a layer split needs the flag. A declared layer
  new to the table that may import any layer besides itself fails the check
  too, unless it is a split that imports no more than its source layers. In either layer
  form, a baselined edge the base config still condemns in the current code, but
  the current config does not, fails the check, so moving the imported module
  into the importer's layer is caught too (in the fixed four-ring form this is
  the one case where a move toward `domain` fails). Four-ring outward moves are
  now reported as `layer membership changed` instead of `layer policy widened`.
  `--update --allow-config-change` records the moved modules under a new
  optional `moved` key of the audit entry, measured before anything is written,
  and refuses when the merge base of `origin/main` and `HEAD` cannot be
  resolved. This is a gate that now fails where it passed: adopters
  vox, quarry, lux, z-spec and punt-kit may see `layers --check` fail on a layer
  relabel they landed without the flag.

## [0.8.0] - 2026-11-30

### Added

- The Claude Code plugin has eight slash commands: `/oo-ratchet:setup` (a
  repository's first run: the layer table, the first baselines, the goal tables),
  `check` (the gates exactly as CI runs them), `status` (`goal show`), `summary`
  (`goal summary`), `update` (refresh baselines; it only tightens), `goal` (show
  or tighten a goal target; it never raises an allowance), `advise` (`goal
  propose`) and `improve`. Typing a command is the consent to run it. No command
  carries `--relax`, `--rebaseline` or `--rebaseline-files`.
- `/oo-ratchet:improve` asks the advisor each round: the loop runs `goal propose`,
  takes the first step of its plan, and says so; if the advisor has no key or no
  usable plan it takes the first fix of the ranking (`goal show`) and says that
  instead. The advisor only plans; a step that would edit a goal table, a
  baseline or add a suppression is skipped.
- `oo-ratchet doctor [--json]` checks the installation: Python, git, `uv`, Claude
  Code, this repository's configuration and goal tables, legacy state files in the
  repository root, and whether the advisor key is set. It exits 1 when a required
  check fails.
- The plugin follows the Punt Labs hybrid layout: the working tree is
  `oo-ratchet-dev` with a `-dev` twin of every command, `scripts/release-plugin.sh`
  and `scripts/restore-dev-plugin.sh` are punt-kit's, and `install.sh` installs the
  CLI, registers the plugin and runs `doctor`.
- The advisor's plan summary now ends with "Predicted impact on the score:", the
  model's guess at which problems the steps clear and how the tier counts should
  move. It is a prediction, not a measurement: nothing checks it, and the agent
  does not try to prove it before coding. It appears in the one-cause plan and in
  the next-step plan.
- `oo-ratchet goal propose SRC` with no `--cause` now asks the model what to do
  next from every finding, including those within an allowance, the allowance and
  ring of each check and module, and the source of the files involved. It returns
  the next step or the next few, from the large structure down to the details, not
  a plan for the whole codebase. `--cause ID` keeps the one-cause plan. A reply
  that names a cause that was not offered, or has unknown keys, is refused.
- `oo-ratchet goal propose SRC [--cause ID] [--json] [--dry-run-prompt]` asks a
  language model for a step-by-step plan to fix the first cause (or `--cause`)
  and prints it as a numbered list. It writes no file. It needs two consents: the
  key variable (`OPENAI_API_KEY` by default) and the verb; `goal show` and
  `goal summary` never open a socket. `--dry-run-prompt` prints the request and
  sends nothing. A refused request exits 2 before any network use; no usable plan
  exits 1. Settings are in `[tool.oo-ratchet.goal.llm]`: `enabled`, `model`,
  `effort`, `api-key-env`, `timeout-seconds`, `max-prompt-bytes`,
  `max-reply-bytes`, `max-steps`, `attempts`, `exclude`, `protected`. Telemetry
  adds the `oo-ratchet.goal.proposal` event (outcome, provider, duration, step
  count). See `docs/CONFIGURING.md`.
- `Proposals`, the advisor's plan loop (internal; the `--propose` flag arrives with
  its wiring). It asks for a plan, retries only an unparseable reply (`attempts`),
  and refuses with a fixed reason a reply with extra or missing keys, no steps,
  more than `max-steps`, a blank step, the same change to the same file twice, a path outside the repository
  or a protected path (`pyproject.toml`, `.oo-*`, `.suppression-*`, `Makefile`, `.git/**`,
  `.github/**`). It writes no file and never commits.
- `oo-ratchet goal show SRC --base-ref REF` prints
  `WARNING: target changed since <sha>: <what changed>` when the goal tables
  loosened since the merge base of REF and HEAD (an `allow` rose, a target was
  removed, `enforce` became `advise`, a `design` target stopped counting a rule,
  or `trade-cap` rose), and
  `goal show --json` gains `target_changed` (always) plus `target_base` and
  `target_changes` (when true). A loosened target never fails the build; a base that cannot be read exits 2.
  `make check-goal` takes `GOAL_BASE`, and CI passes it. Without the flag
  `goal show` prints exactly what it did, apart from `"target_changed": false`
  in `--json`.
- Goal mode adds the `goal` gate (`goal show`, `goal summary --since SHA`,
  `goal guide`) and the `/oo-ratchet:improve` plugin command. No existing gate,
  flag or exit code changes. Adopters, by the `punt-oo-ratchet` version each
  declares today: vox 0.4.0, quarry 0.4.0, z-spec 0.4.0, punt-kit 0.4.0 (its
  `pyproject.toml` pins `==0.4.0`), lux 0.6.0. None calls `goal`, so none
  needs a change to take this version; each may add a `[tool.oo-ratchet.goal]`
  table and `goal show --base-ref` when it wants one.
  (Read from each repository's `pyproject.toml` and `uv.lock` in the local
  checkouts, not from PyPI.)
- A Claude Code plugin in `plugin/` ships `/oo-ratchet:improve --rounds N`. The
  command runs `oo-ratchet goal guide` and follows it, so the instructions track
  the installed version. Layout: `docs/architecture/oo-ratchet-plugin.md`.

- `mode = "advise"` or `"enforce"` under `[tool.oo-ratchet.oo]`,
  `[tool.oo-ratchet.coupling]`, `[tool.oo-ratchet.suppressions]` and
  `[tool.oo-ratchet.layers]`. In advise mode `--check` prints its report and
  exits 0 when the failure is measured (a regression, no improvement, a
  suppression increase, a new or stale layer violation, a stale baseline
  row). An unresolvable base, a corrupt baseline, a parse error and every
  write still fail. A malformed or unreadable `pyproject.toml` makes
  `oo --check` exit 2 naming the file; the other three gates report it with
  their own message and exit 1. The stricter of the working tree's and the base commit's
  mode binds, so a change cannot switch its own gate off. The default is
  `enforce`, today's behavior, so no exit code moves until a repository sets
  `advise`. Any other value, an unknown key in the `oo` or `suppressions`
  table, or a `mode` directly under `[tool.oo-ratchet]` exits 2 before the
  gate runs.
  `design` is unchanged: it advises unless run with `--enforce`.
- `telemetry = false` under `[tool.oo-ratchet]` turns usage capture off for a
  project. Retention stays the machine-wide 90-day default; the store is shared
  by every repository, so no project setting changes it. The environment switches `PUNT_TELEMETRY=off` and
  `OO_RATCHET_TELEMETRY=off` still work, and any off switch wins.
- The diagnostic log now records every refusal (`Operation refused: <kind>`),
  unreadable state (`Gate state unreadable`) and unexpected exception (an
  ERROR with its redacted traceback). Before, these left only
  `Finished <gate> gate: fail` or `error`.

### Changed

- BREAKING: the gates keep their baselines and audit logs in
  `.punt-labs/oo-ratchet/`, as the Punt Labs repository layout standard (PLD-1)
  requires, and leave the project root empty. The names inside the directory
  drop the dot-prefix: `.oo-baseline.json` is `oo-baseline.json`,
  `.oo-audit.jsonl` is `oo-audit.jsonl`, `.oo-coupling-*` is `coupling-*`,
  `.oo-layers-*` is `layers-*`, and `.suppression-baseline.json`,
  `.suppression-audit.jsonl` and `.suppression-relax.json` keep their names
  without the dot. A run moves any legacy root file into the directory by itself
  (a plain rename, no new command), logs a warning to commit the moved file, and
  refuses, naming both paths and moving nothing, when a file exists in both
  places. A check also reads a base commit that still holds the legacy files, so
  the pull request that moves a repository's files passes. The advisor now
  protects `.punt-labs/oo-ratchet/**` as well. The formats are unchanged.
  vox, quarry, lux, z-spec and punt-kit move their files by running any gate once
  on the new version and committing the result; each also changes the paths its
  Makefile, CI, docs and hooks name (punt-kit's `python-oo-adoption.md` and
  `python.md` name the old files).
- The `oo` gate no longer fails "no metric improved on any touched file" when
  every touched, already-baselined file meets all eight targets and nothing
  regressed: the only metric left that can still improve there is
  `max_complexity` under its ceiling, so a correct change was refused.
  It now passes and prints `PASS: all touched files at target, no
  regressions`. A regression still fails, and one touched file off target on
  any metric still needs an improvement somewhere. `--allow-no-improvement`
  is unchanged. vox, quarry, lux, z-spec and punt-kit adopt this when they
  bump to this version and can drop `--allow-no-improvement` where it only
  covered this case.
- `design --shadow-check REF` is now `design --base-ref REF`, the spelling the
  other gates use. It compares findings at the merge base of REF and HEAD with
  the working tree, and with `--enforce` only an added finding fails.
  `--shadow-check` is removed: it exits 2 as an unrecognized argument.
  `--enforce` needs `--base-ref`, and the text report heading reads
  `(base-ref; advisory)`. punt-kit, vox, quarry, lux and z-spec call the old
  flag in their Makefiles, tools and CI; each changes `DESIGN_BASE` (or the
  flag) when it bumps to this version.

- Documentation restructure. `README.md` is now a short overview that follows
  the Punt Labs README standard. The detailed specification moved to
  `docs/REFERENCE.md`, `docs/LAYERS.md` and `docs/DESIGN.md`. The setup
  steps, the `[tool.oo-ratchet.*]` settings and the guide "Adopting Clean
  Architecture with oo-ratchet" moved to `docs/CONFIGURING.md`. The
  "Develop" section moved to `CONTRIBUTING.md`. No behavior changes.

### Fixed

- `concrete-cross-package-import` no longer reports an `adapters` module
  importing a concrete class of another top-level package in the `adapters`
  ring: adapters compose each other, and the importers construct or call the
  class, so a Protocol would add a factory without removing the coupling.
  Same-ring imports in `application`, outward and unlayered imports, the
  declared-layers form and every run without the four-ring table report as
  before. Adopters see these findings removed under `--base-ref` and
  `--enforce`; the rule is advisory and not gate-capable, so nothing newly
  blocks. On this repository, 19 findings became 0.
- `concrete-cross-package-import` no longer reports a domain module importing
  a concrete class of another top-level package in the `domain` ring (domain
  entities refer to each other). With the fixed four-ring table, same-ring
  imports in `adapters` or `application`, outward imports, unlayered targets
  and importers, the declared-layers form and every run without the table
  report as before. Adopters see the
  domain-to-domain findings removed under `--base-ref` and `--enforce`;
  the rule is advisory and not gate-capable, so nothing newly blocks. On this
  repository, 56 of 76 findings were domain-to-domain.
- `feature-envy` no longer reports a function whose envied parameter is typed
  as a `typing.Protocol` class, or an `abc.ABC` class declaring
  `abstractmethod`, `abstractproperty`, `abstractclassmethod` or
  `abstractstaticmethod`, defined in the project: behavior cannot move onto an
  interface. Bases and decorators are resolved through imports (aliases and a
  Protocol imported in a `try`/`except ImportError` or `sys.version_info`
  fallback included), so a `Protocol` from
  `asyncio` or Twisted, an ABC with no abstract method and a look-alike
  decorator are still reported, like every concrete class. Also still
  reported: a `metaclass=ABCMeta` class, a class abstract only through a
  project base, and a Protocol re-exported through a relative import. The rule stays advisory (not gate-capable). Output formats
  are unchanged, but `design --base-ref` and `--enforce` compare findings
  against the merge base, so adopters will see these findings as removed. On
  this repository, 4 `feature-envy` findings (`BlessBase.load`,
  `EdgeCheck._review`, `EdgeUpdate.run`, `EdgeUpdate._refusal`) became 0. The
  `middle-man` rule shares the Protocol import resolution, so it now also
  treats a Protocol imported in such a fallback as a Protocol: a forwarding
  class declared that way is no longer reported.
- The design check is more precise in two rules. With the fixed four-ring
  `[tool.oo-ratchet.layers]` table, `concrete-cross-package-import` no longer
  reports a concrete class imported from a strictly inner ring (adapters or
  application importing a domain class): the Dependency Rule allows that.
  Same-ring, outward and unlayered imports, and every run without the
  four-ring table, report as before. The `domain-io` rule and the layers `io`
  edges from static imports now treat `io` by usage: `io.StringIO`,
  `io.BytesIO` and an unused `import io` are no longer reported; any other use
  of `io` (`io.open`, `io.FileIO`, `getattr(io, ...)`) and any `from io import`
  of a name that is not an in-memory member (`*`, `open`, `_io`) still is;
  `import _io` is an IO import too. The abstract bases `io.IOBase`,
  `io.RawIOBase`, `io.BufferedIOBase` and `io.TextIOBase` are not in-memory
  members, so even an annotation-only or `isinstance` use is reported, as is a
  dunder read on an `io` expression (`io.StringIO.__mro__`; not a member's
  `__init__` or `__new__`) and an `import io` in a module that calls
  `globals()`, or `locals()` or `vars()` with no argument at module level or in
  a function that imports `io`. `vars(obj)` is not reflection on `io`. A literal `importlib.import_module("io")` still is an edge. Output formats and the Tier 0 and Tier 1
  keys are unchanged, but `design --base-ref` and `--enforce` compare
  findings against the merge base, so adopters will see these findings as
  removed (and a layers baseline holding an `-> io` edge from in-memory use
  now needs `layers --update`; `--check` reports the stale entry). On this
  repository, 90 `concrete-cross-package-import` findings became 75 and 19
  `domain-io` findings became 17.
- The domain-purity check (layers `io` edges and the design `domain-io`
  rule) now counts file IO done through `Path` methods (`read_text`,
  `write_text`, `open`, `iterdir`, `glob`, `exists`, `mkdir`, `unlink` and
  similar), keyed `pathlib`. Before, a domain module with a `TYPE_CHECKING`-only
  `Path` import and a `path.read_text()` call passed. A receiver must be
  evidenced as a `Path` in the module (an annotation, `Path(...)`, a path
  expression); a `read_text` on any other object is not an edge. Adopters
  whose domain modules do this will see new `io` edges in `layers --check`;
  fix them or accept them once with `layers --update --allow-config-change`.
  On this repo the new detection found two real cases, both fixed rather than
  baselined: `core/domain/modules.py` (`ModuleIndex` read each source file
  through `Path.read_text`; it now calls `ModuleSource.read_source`) and
  `core/domain/layer_table.py` (`LayerTable.read` and `nearest` read and
  searched the file system; they moved to the adapter `LayerTableFile`).
  The layers baseline did not change.

## [0.7.0] - 2026-11-27

This release breaks things, so read it before you bump a pin. Adopters pinned
at the time of writing: vox `punt-oo-ratchet==0.4.0`, quarry `==0.4.0`, z-spec
`==0.4.0` and lux `==0.6.0`. None has moved to 0.7.0.

- **The Python modules are not a public API.** The package is a command line
  tool; only the `oo-ratchet` command, its flags, its output and the baseline
  and audit file formats are supported. Between 0.6.0 and 0.7.0 the code moved
  onto a shared core (`oo_ratchet.core`: domain types, ports, operations and
  adapters), and 43 module paths under `src/oo_ratchet` no longer exist, among
  them the per-gate `audit`, `baseline`, `gitio`, `ratchet`, `writer`, `bless`
  and `compare` modules of `oo`, `coupling` and `layers`,
  `suppression.baseline`, `suppression.gitio`, `design.findings`,
  `design.shadow_snapshot`, `source_options` and `source_rescan`. Anything that imported `oo_ratchet.*` directly (rather than
  running the command) will break; there is no shim.
- **Gate behavior adopters will see.** The `layers` gate now baselines domain
  purity (an IO import from a `domain` module is an edge, so an adopter with the
  fixed four-layer table gets new edges on its first run; the adoption path is
  `layers --update --allow-config-change`, written up in the new README guide).
  The OO gate stopped gating `method_ratio`, `class_to_func_ratio` and
  `classes_per_module`, and `module_size`, `avg_params` and `avg_complexity` are
  ceilings. That cuts both ways: the gate passes some changes 0.6.0 refused (a
  ceiling metric growing but staying under its target), and it refuses some
  that 0.6.0 passed (a touched file whose only movement is under a ceiling's
  target now has no improvement, so must-improve fails:
  `FAIL: no metric improved on any touched file`). Replaying each adopter's last
  15 main commits with `oo --base-ref HEAD~1 --require-base`, that is 0 commits
  for vox, 1 for quarry, 4 for z-spec and 2 for lux (lux's replay covers its
  main source set only, and 5 of its 15 commits fail to resolve a source root
  in both versions, so it is 2 of 10). quarry and lux's main source set run
  main without `--allow-no-improvement`, so those commits would turn their main
  CI red; vox, z-spec and lux's service source set pass the flag there.
  Baselines load unchanged
  ([`docs/architecture/b7-adopter-dry-runs.md` at `de695e5`](https://github.com/punt-labs/python-oo-ratchet/blob/de695e5e020e2acd43bad032cfa43b0c51b33101/docs/architecture/b7-adopter-dry-runs.md)). `coupling --update` drops the
  rows of deleted files.
- **New commands and flags.** `layers --suggest` (new in this release, so it
  has no 0.6.0 behavior to change: the ring-guessing form was never released,
  and the shipped form takes a ring only from a declaration, a package name or
  entry evidence, and prints conflicts), `layers --json` ring keys,
  `design --shadow-check REF --enforce`, and `make check-layers` and
  `make check-design` in this repository's own CI.

### Added

- README guide "Adopting Clean Architecture with oo-ratchet" (PL-1717): the
  path from `layers --suggest` through the table, the baseline and its
  shrinking, to the design gate and CI wiring, with every command run against
  a scratch package. `tests/test_readme_guide.py` checks that each command in
  it names a real gate and only flags that gate's parser accepts.
- `oo-ratchet design --shadow-check REF --enforce` exits 1 when the comparison
  adds a finding of a gate-capable rule: `layer-import`, `unlayered-module`,
  `thick-entry`, `size-cap` or `stateless-single-method` (PL-1716). These were
  at least 90% precise on vox, quarry, lux and z-spec; the README gives each
  rule's measured precision and `docs/architecture/b4-design-precision.md` the
  raw labels. Off by default: without `--enforce` the exit status is unchanged.
- `oo-ratchet layers src/pkg/ --suggest` prints a starter `[tool.oo-ratchet.layers]`
  table and three lists, and never guesses a ring (PL-1713, PL-1730). A ring
  comes from a declaration (a module-level `__ring__ = "domain"` string, read
  from the syntax tree, or the existing fixed-form `[tool.oo-ratchet.layers]`
  table), then a package name (`domain`, `model`, `core` suggest domain;
  `adapters`, `infra` suggest adapters; `[tool.oo-ratchet.suggest]` replaces the
  names), else the module is unclassified with its evidence. `entry` still comes
  from `argparse`, `typer` or a console-script target. A module that reaches IO,
  directly or through in-package imports, is never suggested `domain`: it is a
  `CONFLICT` printed with the path (`a -> b -> open()`), as is intent that
  disagrees with entry evidence or with the rings the gate lets it import. Output
  is the ring list, the conflicts and the unclassified modules, each line with its
  reason, and a summary count. It writes nothing and the table is never applied
  automatically. Imports come from the gate's own edge extractor. It needs no
  git repository. The package root goes in `entry` (unclassified if a non-entry
  module imports it), and every script name targeting a module is kept. Names
  with glob characters are escaped, and a namespace root with one module and no
  `__init__.py` is accepted. Names and reasons are escaped so no dynamic text can
  start an active TOML line, and a `[project.scripts]` value must be a valid
  entry point (spaces around the colon are fine; extras are PEP 508 names, and
  an empty `[]` is allowed). Non-BMP module names are written as TOML
  `\UXXXXXXXX` escapes.
- `layers --json` adds three keys so a diagram can be drawn from the output
  alone (PL-1714): `module_rings` (each module's layer name, `null` when no
  layer claims it), `ring_edges` (violating layer-edge counts per pair of
  rings) and `marked_violations` (each violation with source and target
  module, both rings, and `kind` `layer` or `io`). The existing keys
  `modules`, `violations` and `unassigned` are unchanged.

### Changed

- `design` scopes two rules by ring when the fixed four-ring
  `[tool.oo-ratchet.layers]` table is configured (PL-1715):
  `stateless-single-method` and `stateless-function-bag` skip classes in
  `adapters` and `entry` modules, and `concrete-cross-package-import` skips
  imports made by `entry` modules (the composition root). Both still fire in
  the other rings and unlayered modules. With no layers table, or the
  declared-layers form, findings are unchanged. The two known false positives
  in `evals/design` (`decoys` `Codec`, `layer-leak` `FeeStore`) no longer fire,
  so their strict xfails are removed.

- The OO gate no longer pushes code into small one-class modules (PL-1685).
  `method_ratio`, `class_to_func_ratio` and `classes_per_module` are no longer
  gated or recorded in baselines; `--json` still reports them. `module_size`
  is a ceiling of 400 code lines (was 300, compared file by file): under it,
  growth is not a regression and shrinking is not an improvement; over it,
  smaller is better. Existing baselines load unchanged; their extra fields are
  ignored and dropped when a row is rewritten. On vox, modules failing a
  new-file target fall from 22 to 5.
- `avg_params` and `avg_complexity` are ceilings, like `module_size` (PL-1712).
  A file whose average moves but stays at or under its target (4 params, 5.0
  complexity) no longer regresses or improves; deleting a trivial function no
  longer counts against the file. Over the target, lower is still better.
  Adopters pass changes the gate used to refuse; baselines load unchanged.
- The `layers` gate enforces domain purity (PL-1711). With the fixed layer
  form, each IO module a `domain` module imports (`subprocess`, `pathlib`,
  `json`, ... as in the `domain-io` design rule) is a baseline edge such as
  `app.domain -> subprocess`, and a bare `open()` is `builtins.open`. A new one
  fails `layers --check`; a removed one is a stale entry that `--update`
  drops. Declared layers have no domain and get no purity edges. The baseline
  format is unchanged. vox, quarry, lux and z-spec configure the fixed form: a
  domain module that imports IO there shows up as new edges. The adopter runs
  `oo-ratchet layers src/pkg/ --update --allow-config-change --source <ref>`
  once and commits the baseline. CI runs `layers --check --allow-config-change`
  with the merge-base `--base-ref` in that PR, and the post-merge main run of
  that one merge commit runs `layers --check --base-ref HEAD~1 --require-base
  --tripwire --allow-config-change`; the flag comes off both afterward. With the flag, `--update` may add domain-purity edges (layer
  class `io`) to the baseline and lists them under `added` in the audit entry,
  and `--check` does not count them as growth over the base. Any other new
  edge is still refused. Without the flag nothing changes. Literal
  `importlib.import_module("subprocess")` and `__import__` calls and
  `builtins.open(...)` (also `import builtins as b`, `from builtins import
  open`) in a domain module are edges too; none count under `TYPE_CHECKING`,
  and names inside the scanned package are never IO. Failures that list a
  purity edge name the way out. The advisory `domain-io` design rule also
  ignores a bare `open()` under `TYPE_CHECKING`, so both agree.
- OO `--update` compares rows against the baseline at the merge base, as
  `--check` does, not against the in-tree baseline. A later commit on a branch
  is no longer refused for giving back part of an earlier commit's gain while
  staying no worse than `main` (PL-1685).
- The update summary and audit `files_improved` count only files with a metric
  strictly better than before, not every changed row.

### Fixed

- `design` no longer reports `split-cohesion` for a class whose methods touch no
  field and call no other method (a port or gateway with no state): LCOM4 has
  no edges to measure there. On vox, quarry, lux and z-spec the findings fall
  from 180 to 136 (PL-1716).
- `coupling --update` now drops the baseline row of every file that no longer
  exists, as the OO gate does, and reports it under `removed` in the summary
  and the audit entry (PL-1734). Before, a row for a file deleted before the
  merge base stayed forever, and a new module at that path was compared with
  the stale score instead of the new-file targets. A row of an existing file
  that fails to parse is still kept.
- `layers --check` now treats moving a module outward (toward `entry`) or out
  of `domain` in the fixed four-layer table as a policy widening, so
  promoting a domain module to `adapters` no longer escapes domain-purity
  enforcement. It needs `--allow-config-change`, like a widened `imports`.
  Moves toward `domain` and declared layers are unchanged. Only modules that
  exist at both the base and the current tree can move: a new module listed in
  an outer layer is not a promotion, and its edges are not judged under the
  base config. A module that loses its layer (for example a clean package
  initializer dropped from `domain`) is a widening too. The base's modules
  come from the committed tree (`git ls-tree`) for a single package
  directory: an `export-ignore`d module still counts, a base with only
  `__init__.py` (or none) works, a stray non-UTF-8 file name elsewhere does
  not block the check, a package at the repository root or moved to another
  directory (found by import name among top-level packages) is handled, and an
  ambiguous base package fails the check instead of passing. A `--namespace`
  or multi-root selection compares every current module (strict, no history),
  so a new module listed in an outer layer by name needs
  `--allow-config-change`. `LayersRatchet`'s base-modules argument is optional;
  without it every current module counts as present, the same strict default.
- Reading `[tool.oo-ratchet]` stops at the checkout root. A repository with no
  `pyproject.toml` inside a directory tree that has one adopted the outer
  file's namespace and roots.
- A gated metric missing from a file's base baseline row was skipped, so a
  hand-edited row could hide a regression. It is now judged by its target and
  never counts as an improvement.
- A file a branch improved, recorded, then reverted to its base contents left
  the improved row in the baseline, because the file was no longer in the
  diff. OO `--update` now rewrites any row the branch changed, and `--check`
  reports it as out of date until it matches the code.
- OO `files_improved` no longer counts a newly added file.

### Removed

- The extraction waiver (`oo/provenance.py`, `LineChange`,
  `GitRepo.line_changes`, the `EXTRACTED` review state). It exempted only the
  two class-shape ratios, which are no longer gated.

## [0.6.0] - 2026-11-23

### Added

- Opt-in `--namespace NAME` source selection across all gates, including design
  shadow checks. Multiple physical portions of a PEP 420 namespace are scanned
  together, preserving cross-root coupling, cycles and layer edges. Optional
  `[tool.oo-ratchet]` `namespace` and `roots` (paths or globs) configure the same
  selection. Legacy single-root invocations and configuration keys are unchanged;
  baseline and waiver paths remain repository-relative physical paths, with Git
  renames pairing files across workspace moves.

### Removed

- The unused `_is_slots` helper in the coupling metrics scanner.

## [0.5.0] - 2026-11-22

### Added

- `oo-ratchet layers <src> --check|--update`: layer gate with a shrinking baseline (`.oo-layers-baseline.json`, `.oo-layers-audit.jsonl`) built on the design check's layer code. `[tool.oo-ratchet.layers]` also accepts declared layers (`prefixes`, `imports`) beside the fixed four-layer form. The gate fails closed: unassigned modules, empty layers, a non-package `src`, config widened in the same change as a new violation, and re-exports and literal `importlib` imports are all counted.
- `oo-ratchet` writes diagnostics to a private, rotated log at
  `~/.punt-labs/oo-ratchet/logs/oo-ratchet.log` through the shared
  `punt-observe` package, per the punt-kit logging standard. stdout stays
  reserved for gate reports and `--json` output.
- Every gate run records one local usage event, `oo-ratchet.cli.<gate>`
  version 1, carrying only its outcome and duration, in
  `~/.punt-labs/oo-ratchet/telemetry.db` (90-day retention).
  `PUNT_TELEMETRY=off` or `OO_RATCHET_TELEMETRY=off` turns capture off;
  nothing leaves the machine.

### Changed

- `punt-observe==0.1.1` is now a runtime dependency. Ruff selects `LOG` and
  `G`, and `T20` (no `print`) now applies to `src/`.

## [0.4.0] - 2026-11-22

### Changed

- Shadow scans preserve symlink package spelling for layer matching and stable
  keys in both the merge-base and working-tree scans.
- Shadow merge-base checkout allows 300 seconds without changing the default
  timeout of other Git calls. Owned temporary files and worktree registrations
  are cleaned up after checkout timeouts, errors, or interrupted scans.
- Design scans retain files whose module names collide with packages instead of
  silently replacing them. Shadowed files receive stable source-relative keys;
  plain reports retain both paths and layer rules apply to both files.
- Shadow comparisons preserve finding multiplicity for stable design keys:
  repeated keys count as additional debt instead of being silently deduplicated.
  Added/removed lists repeat keys for each changed occurrence.
- `domain-io` is purely import-based, including os, os.path, pathlib, io,
  tempfile and glob, with TYPE_CHECKING imports exempt and findings keyed by
  the imported module. Domain code reaches the filesystem and environment
  through an injected port. Bare `open` calls fire only when no binding of that
  name occurs anywhere in the module; flow-sensitive alias analysis is removed.

### Added

- Shadow-mode `design <src> --shadow-check <git-ref> [--layers FILE] [--json]`
  compares a merge-base scan to the working tree using stable, line-independent
  design keys and the existing OO per-file comparisons. Ordered Tier 0/Tier 1
  debt checks bound repository-wide trades; no weighted sum, rename matching or
  baseline file is used. Deterministic text/JSON reports remain advisory (exit 0
  for every verdict, exit 2 for input errors); adopter gates and releases are
  unchanged.
- Advisory `primitive-params`, `tag-switch`, `middle-man`, `split-cohesion` and
  Tier 0 `size-cap` checks, using syntactic signatures, explicit project classes
  and LCOM4 components. Initializers are excluded from cohesion; layer-specific
  exemptions are documented. All seeded rule expectations are active, including
  the approved extra primitive finding for bad tag-switch and module cap for
  bad god-class. Findings still exit 0; adopter gates and thresholds are unchanged.
- Advisory `envied-data`, `feature-envy`, `data-clump` and `misplaced-function`
  checks using explicit syntactic receiver types and deterministic maximal
  shared-name intersections. They run without layer configuration, excluding
  entry/adapters when configured. Their eval expectations are now active;
  fixtures are unchanged. Findings still exit 0; adopter gates are unchanged.
- Optional strict `[tool.oo-ratchet.layers]` configuration and `design --layers`
  override, with advisory layer-import, domain-io, unlayered-module and thick-entry
  checks. Layer eval expectations now run without future-rule xfails. Findings
  still exit 0; adopter ratchet gates are unchanged.
- Seeded library-loan design eval pairs with behavior equivalence, finding-key
  recall/precision and ordering checks, and strict future-rule xfails.

## [0.3.1] - 2026-11-19

### Fixed

- Scoped OO and coupling `--update` now backfill and report missing baseline rows throughout the requested source tree, including committed files outside the diff and untracked files. Existing untouched rows and rename regression checks are preserved.
- Backfilled rows are recorded separately in the audit log, without synthetic metric deltas or improvement counts. Touched new files retain their existing accounting.

## [0.3.0] - 2026-11-18

### Changed

- **Behavior change (PL-1141):** a suppression waiver in `.suppression-relax.json` now only waives the change that adds it. Once the entry is on the comparison base (the merge-base, or `HEAD~1` for the post-merge tripwire) unchanged, it is retired and covers nothing. Before, a merged ceiling stayed live, so after a cleanup lowered a file's count, suppressions could grow back up to the old ceiling without a new waiver, and a ledger-only PR could pre-authorize future growth. A new rise in a file with a retired entry needs a fresh `oo-ratchet suppressions --relax FILE --justify ...`, which rewrites the entry. Retired entries can be deleted from the ledger.
- An unparseable `.suppression-relax.json` on the comparison base now fails the check.
- **Behavior change:** `module_size` now counts only lines that carry code. Docstrings (module, class and function), comments and blank lines no longer count; before, every non-blank line did. Every module's `module_size` drops (and many modules' `classes_per_module`), so committed `.oo-baseline.json` rows go stale: the OO check fails a touched file whose row no longer matches its score until the row is refreshed. When bumping to 0.3.0, refresh every row once with an audited `oo-ratchet oo SRC --rebaseline-files <every baselined file> --reason "adopt 0.3.0 counting"`; the refresh only lowers values, so nothing is loosened. The 300-line cap now applies to code lines.
- **Behavior change:** `classes_per_module` no longer counts exception classes (a base of `Exception`/`BaseException`, a name ending in `Error`/`Exception`/`Warning`, or an exception defined earlier in the module), enums (`Enum`, `IntEnum`, `StrEnum`, `Flag`, `IntFlag`, `ReprEnum`) or `@dataclass` classes, alongside the `Protocol`/`TypedDict` it already skipped. `class_to_func_ratio` still counts them. A module of only such classes now has `classes_per_module = 0`, which also makes a new extracted module of that shape eligible for the zero-class extraction carve-out.
- **Behavior change:** the default `efferent_coupling` limit is 10 (was 7). `__main__.py`'s 15 and `[tool.oo-ratchet.coupling.caps]` overrides are unchanged. This is a deliberate policy loosening in the package default, not an audited per-repo operation: no baseline rows change, and modules with 8-10 internal imports now pass. Adopters whose written rules say 7 (punt-kit's PL-CU-1 and the copies in lux, z-spec and vox) should update them to 10 when they bump, and can drop any cap at or below 10.
- Suppression waiver timestamps (`added_at`) now carry microseconds, so a re-relax within the same second never matches a merged entry.

## [0.2.3] - 2026-11-18

### Fixed

- Coupling `--rebaseline` audit entries now count `files_improved` (a file with a gain and no regression) and `files_regressed`, where before both were always 0.

## [0.2.2] - 2026-11-18

### Fixed

- `stateless-values = "any"` is a superset of the default exemptions again: a `@dataclass` or `__slots__ = ()` marker that stores no instance state stays exempt even when it mutates host collections (regressed in 0.2.1).
- `--rebaseline-files` (OO and coupling) records the metrics it improved in a new audit field, `improved`, as well as the regressions it waives in `deltas`. `improved` is audit-only and never read back as a waiver.
- Coupling `--rebaseline` records every changed metric as `deltas` and saves `--reason` in its audit entry.

## [0.2.1] - 2026-11-18

### Fixed

- `stateless-values = "any"` now counts in-place writes to private collections (`self._x[k] = v`, `+=`, `del`, and mutator calls such as `self._x.append(...)` / `.update(...)`) as private state, so those classes are no longer exempted from LCOM. A mutator-named call on any private attribute counts, collection or not (`self._client.update(...)` too): a class holding a private dependency has instance state.

## [0.2.0] - 2026-11-18

### Added

- `[tool.oo-ratchet.coupling] stateless-values = "any"`: LCOM skips every class that writes no private `self._*` state, counting `object`/`super()`/`type(self)` `.__setattr__` writes as state.
- `[tool.oo-ratchet.coupling.caps]`: per-file metric caps keyed by exact repository-relative path, used by `--check`, the per-file report and the bless gate.
- `oo-ratchet coupling --rebaseline-files PATHS --reason TEXT`: bounded, audited bless of named files; refuses a metric that is both over its cap and regressed against the base-committed baseline.

- `oo-ratchet suppressions --rebaseline --reason TEXT [--source REF]`: audited reset of the suppression baseline to the current counts, the one write allowed to raise the total, e.g. after adopting a package version that counts differently (PL-1175).

### Changed

- LCOM's stateless-value check no longer looks inside nested classes, in either mode: an inner class's `self` stores don't block exempting its parent.
- The summary grades (and exit code) judge a capped file against its cap and `__main__.py` against its relaxed table, so they agree with the per-file report.

## [0.1.0] - 2026-11-18

### Fixed

- `--tripwire` on all three gates, and it fails when main has no baseline.
- Coupling: `from pkg import mod`, relative imports in `__init__.py`, nested-package efferent coupling; audit records removed paths.
- Git paths with non-ASCII names are no longer dropped from the diff.
- Extraction provenance counts repeated lines (multiset overlap).
- Suppressions: PEP 263 coding cookies, file-level directives (`# ruff: noqa`, leading `# type: ignore`, ...), `.` targets.
- Non-object audit lines raise the gate's audit error; single-file OO targets record an error row.
- `--rebaseline-files` resolves relative paths against the repo root.
- The OO scorer reports unreadable or non-UTF-8 files as error rows instead of crashing (PL-778).

### Added

- Published to PyPI as `punt-oo-ratchet` (CLI `oo-ratchet`) via `release.yml` trusted publishing.
- `oo-ratchet` package and CLI (`oo-ratchet {oo,coupling,suppressions}`), extracted from vox's `tools/` ratchets.
- Extraction provenance for new zero-class modules, coupling `--tripwire`, `tokenize`-based suppression scan (from quarry).
- `--rebaseline-files` bounded bless with over-cap carry, vanished-row cleanup, removed rows in the audit log (from lux).
- Order-independent (Tarjan) import-cycle detection; `BaseModel`, `@dataclass` and empty-`__slots__` classes exempt from LCOM (from lux).
