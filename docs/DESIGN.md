# Design Check Reference

The advisory `design` check, its rules, and the `design diff` and
`design check` ratchet that compares findings against a base commit. For CI wiring, start
with [Configuring a Repo](CONFIGURING.md).

**Contents:**

- [Code Smell Coverage](#code-smell-coverage)
- [Advisory Design Check](#advisory-design-check)
- [Base-ref Design Ratchet](#base-ref-design-ratchet)
- [Design Evals](#design-evals)

## Code Smell Coverage

Which of the 24 code smells in Fowler's *Refactoring* (second edition) the tool
reports, and by which rule. A rule name is a `design` rule described under
[Advisory Design Check](#advisory-design-check); "OO gate" is a metric of
`oo-ratchet oo` and "coupling gate" one of `oo-ratchet coupling`
([Reference](REFERENCE.md)). "Not reported" means no rule and no gate looks for
it. Three smells need a reader: `goal propose` reviews them
([Goal Advisor](CONFIGURING.md#goal-advisor-goal-propose)), and no rule reports them. A rule is listed under the smell `design list` prints for it.

| Smell | Reported by |
|-------|-------------|
| Mysterious Name | `goal propose` smell review: a scan shortlists places and a model judges them |
| Duplicated Code | `near-copy` |
| Long Function | `thick-entry`, `size-cap`; OO gate `max_complexity` and `complexity_excess` |
| Long Parameter List | `size-cap`; OO gate `max_params` |
| Global Data | `global-state` |
| Mutable Data | `mutable-data` |
| Divergent Change | Not reported |
| Shotgun Surgery | `shotgun-surgery`, in `design list` only |
| Feature Envy | `feature-envy`, `misplaced-function` |
| Data Clumps | `data-clump` |
| Primitive Obsession | `primitive-params` |
| Repeated Switches | `tag-switch` |
| Loops | `loop-pipeline` |
| Lazy Element | `stateless-single-method`, `stateless-function-bag`, `hollow-class`, `split-class`, `private-bundle`, `empty-subclass`, `thin-wrapper`, `misplaced-class` |
| Speculative Generality | `lone-implementation` |
| Temporary Field | `temporary-field` |
| Message Chains | `message-chain` |
| Middle Man | `middle-man` |
| Insider Trading | `insider-trading` |
| Large Class | `split-cohesion`, `size-cap`; OO gate `module_size`; coupling gate `max_lcom` and `avg_lcom` |
| Alternative Classes with Different Interfaces | `goal propose` smell review: a scan shortlists places and a model judges them |
| Data Class | `getter-heavy`, `envied-data` |
| Refused Bequest | `refused-bequest` |
| Comments | `goal propose` smell review: a scan shortlists places and a model judges them |

Four more rules report problems the catalogue does not name:

| Problem | Reported by |
|---------|-------------|
| A class more visible than its use needs | `too-visible` |
| An import against the layer table | `layer-import`, `domain-io` |
| A module the layer table does not place | `unlayered-module` |
| A stateful concrete class imported across packages | `concrete-cross-package-import` |

A rule reports only where its evidence is clear. Each rule's entry below says
what it does not read, so "reported" means the clear cases, never all of them.

## Advisory Design Check

`oo-ratchet design list src/pkg/ [--json] [--layers FILE]` reports OO design smells the metric
gates cannot see: stateless classes with one public method (a function wearing
a class) or several (a namespace of free functions), getter-heavy classes, and
stateful concrete classes imported across top-level subpackages instead of a
Protocol/ABC. Findings exit 0 except under `design check --base-ref REF` (below); invalid
input/configuration exits 2. It has no baseline file.

A smell does not always mark a problem. Under the heading of each rule that
has findings, `design list` prints two lines before them: the code smell the rule reports
(Beck and Fowler's name where it has one) and when a finding of that rule
should be left alone. A gate-capable rule adds a third line, `design check
fails a change that adds one.`: leaving a finding is for one the code already
has. The layer rules and `size-cap` are never left. The table is `SMELLS` in
`src/oo_ratchet/core/domain/smells.py`:

```text
primitive-params (1): public signature needs at least three primitive values
  smell: Primitive Obsession.
  leave it when: no value carries a rule that is checked in more than one place: a wrapper would be a class with no behaviour.
  src/pkg/store.py:12  replace_text  -- primitive parameters=3
```

`goal show` says the same of the advisory rules: allowed findings of the
`design-advisory` check are to be reviewed, each one fixed or left. Allowed
gaps of every other check are to be fixed, and so is a `domain-io` finding,
which is Tier 0. A finding left on purpose is recorded, with the reason, in
the `reviewed` list of `[tool.oo-ratchet.goal.design-advisory]`; the goal then
neither counts nor ranks it (`docs/CONFIGURING.md`, "Recording a Reviewed
Design Finding"). `design list` still reports it.

A class is stateless when neither its instances nor the class itself holds a
value that changes. An instance holds state when the class body annotates a
field that is not a `ClassVar`, declares a non-empty `__slots__`, or a method
writes an attribute of the instance (`self.x = ...`, `setattr(self, ...)`, the
object a `__new__` builds). The receiver is the method's first parameter,
whatever its name. A write in a nested scope counts at any depth and under
any statement, a nested class body included. It does not count inside a nested
function or lambda that binds the receiver's name itself: one with a parameter
of that name (unless it defaults to the receiver, as in `self=self`), or one
that assigns the name without declaring it `nonlocal`, nor in the statements of
a nested class body that assigns it. The decorators, default
values and annotations of such a function still count. The class parameter is
followed the same way. So is the object a `__new__` builds: the local the
method assigns a `__new__` call to or, when only a nested function makes that
call, the local of the same name there. The
class holds state when one of its own methods
changes a value kept on it, reached as `cls` in a class method or by the
class's own name: `cls.x = ...`, `cls.x += ...`, `del cls.x`,
`setattr(cls, ...)`, a store into a subscript (`cls.x[k] = ...`), or a call of
`append`, `add`, `update`, `pop`, `clear`, `setdefault`, `extend`, `remove`,
`discard` or `insert` on one of its attributes (`cls.x.append(v)`). Such a
class is the one holder of that value (a cached instance behind a lock, an
installed pool), and writing it as module functions would make the value a
module global, so no stateless rule reports it in any ring. A class constant
that is only read (`_DIGITS = re.compile(...)`, `MAX_BYTES = 1`) is not
state.

Optional layers come from the **nearest** `pyproject.toml` above the scanned
package, searched up to the root of the git repository or linked worktree that
holds it and never past it; a submodule reads the project above it (the rule is
in [CONFIGURING.md](CONFIGURING.md)). Or `--layers FILE` (the same TOML table):

```toml
[tool.oo-ratchet.layers]
entry = ["pkg", "pkg.cli*"]
adapters = ["pkg.adapters", "pkg.adapters.*"]
application = ["pkg.application", "pkg.application.*"]
domain = ["pkg.domain", "pkg.domain.*"]
```

Globs match full dotted module names, case-sensitively; `*` spans dots.
Overlaps use the first match in **entry → adapters → application → domain**
order, regardless of TOML order. Root `__init__.py` is named `pkg`. Missing
layer keys mean empty lists; unknown keys or non-list/non-string values error.
No table means no layer findings; an empty table marks every module unlayered.

- `layer-import`: imports an in-tree module in a layer further out, including
  relative, submodule and `TYPE_CHECKING` imports.
- `domain-io`: imports subprocess, socket, shutil, json, sqlite3, httpx, httpx2, requests,
  urllib.request, typer, rich, mcp, fastmcp, logging.handlers, os, os.path,
  pathlib, io, tempfile, glob, ssl, signal, select, selectors, socketserver,
  multiprocessing, mmap, fcntl, termios, dbm, shelve, zipfile, tarfile,
  fileinput, webbrowser, http.client, http.server, xmlrpc, ftplib, smtplib,
  poplib, imaplib, uvicorn, websockets, aiohttp, aiofiles, urllib3, boto3,
  botocore, redis, psycopg, psycopg2, psycopg_pool, websocket, serial_asyncio,
  psutil, serial, sounddevice, soundfile, pyaudio, pydub, mutagen, or a library
  the repository adds with the `io` key of `[tool.oo-ratchet.suggest]`
  ([IO Libraries](LAYERS.md#io-libraries)). A scanned module is
  never IO. Findings are import-based, once per
  imported module per import statement, keyed by that module; `TYPE_CHECKING`
  imports are exempt. Even `os.path.join` or `PurePath` usage triggers the rule.
  The one exception is `io`, which the module's usage decides. The in-memory
  members, an exact list (`_IoUsage.MEMORY` in `core/domain/domain_io.py`), are `StringIO`, `BytesIO`, `TextIOWrapper`,
  `BufferedReader`, `BufferedWriter`, `BufferedRandom`, `BufferedRWPair`,
  `IncrementalNewlineDecoder`, `UnsupportedOperation`, `BlockingIOError`,
  `DEFAULT_BUFFER_SIZE`, `SEEK_SET`, `SEEK_CUR` and `SEEK_END`. An `import io`
  is reported unless every read of the name is an attribute access to one of
  them. Everything else reports: `io.open`, `io.FileIO`, `io.open_code`, any
  other attribute (including the abstract bases `io.IOBase`, `io.RawIOBase`,
  `io.BufferedIOBase` and `io.TextIOBase`, even when used only in an
  annotation or `isinstance`, because their `__subclasses__()` reaches
  `FileIO`), `getattr(io, ...)`, passing `io` on, aliasing it (`stream = io`),
  a dunder read on an expression that names `io` or an imported member
  (`io.StringIO.__mro__`, `__base__`, `__self__`, `__class__`,
  `__subclasses__`; not `<member>.__init__` or `.__new__`, so
  `io.StringIO.__init__(self)` in a subclass is fine), and an `import io` in a
  module that calls `globals()`, or `locals()` or `vars()` with no argument at
  module level or inside a function that itself imports `io` (`vars(obj)` and
  `locals()` in a function that only uses a module-level `io` are not
  reflection on `io`). A `from io import` reports unless every
  imported name is an in-memory member and none is read with a dunder
  attribute, so `open`, `FileIO`, `_io` and `*` report while
  `from io import StringIO, BytesIO` does not. `_io` (the C module behind `io`)
  is an IO module itself: `import _io` reports. An `import io` with no use is
  not reported. A literal `importlib.import_module("io")` still counts as IO in
  the layers gate.
  Domain code reaches the filesystem and environment through an injected port.
  Bare `open(...)` calls also fire, but any binding of `open` anywhere in the
  module (including parameters, nested definitions and pattern captures)
  suppresses all of them. Dynamic imports are not analyzed.
  A file-system method called on a `Path` object also fires, keyed `pathlib`
  (see "Path file IO" below). There is otherwise no alias, scope or
  control-flow inference.
- `unlayered-module`: matches no declared glob.
- `thick-entry`: an entry function/method exceeds cyclomatic complexity 4,
  using the same scope-aware computation as the OO metrics.

Threat model. `domain-io` and the layers `io` edges catch accidental IO in domain
code. They do not stop code written to evade them: general object reflection
(`(1).__class__.__base__.__subclasses__()` reaches `FileIO` with no import at
all) cannot be closed by a static rule, so evasion through reflection is out of
scope. The `io` allow-list above is fail-closed for ordinary spellings, not a
proof of purity. A nested function that closes over a function-local `import io`
and reads it through `locals()` is likewise out of scope.

Path file IO. A `TYPE_CHECKING`-only `from pathlib import Path` hides the
import, so a domain module can take a `Path` parameter and call
`path.read_text()` without importing IO. The `domain-io` rule and the layers
gate's `io` edges therefore also count these calls, outside `TYPE_CHECKING`:
`read_text`, `read_bytes`, `write_text`, `write_bytes`, `open`, `iterdir`,
`glob`, `rglob`, `walk`, `exists`, `is_file`, `is_dir`, `is_symlink`,
`is_junction`, `is_mount`, `is_socket`, `is_fifo`, `is_block_device`, `is_char_device`,
`stat`, `lstat`, `owner`, `group`, `samefile`, `mkdir`, `rmdir`, `unlink`,
`rename`, `replace`, `touch`, `chmod`, `lchmod`, `symlink_to`, `hardlink_to`,
`readlink`, `resolve` and `expanduser`, plus `Path.cwd()` and `Path.home()`.
The finding and the layers edge are keyed `pathlib`, so a module that already
imports `pathlib` at runtime gains no new edge. The receiver counts as a
`Path` only on syntactic evidence in the same module: a name imported from
`pathlib` (`Path`, or `pathlib.Path` through `import pathlib [as x]`), a name
annotated `Path`, `Path | None`, `Optional[Path]` or `"Path"` (a parameter,
variable, class attribute or `self.x`), a name assigned a path expression
(`Path(...)`, a `/` join, `.parent`, `.with_suffix(...)`, `.joinpath(...)`,
`.resolve()` and similar, also through an annotated assignment with a path
value or a `:=`), or such an expression used directly. An attribute counts as
a path only on `self` or `cls`, or as the `.parent` of a path; an attribute of
any other object (`document.source`) never does. Limits: the evidence is by
name across the whole module, so a name annotated `Path` in one function makes
a same-named unannotated name elsewhere count as a path, and an attribute
annotated `Path` on one class makes `self.<name>` count in every class;
types from other modules, return types and `isinstance` narrowing are not
followed; `list[Path]` elements and loop variables over them, and tuple or
list unpacking, are not followed; a method of an object with no evidence
(`doc.read_text()`) never counts; and a module that never names
`pathlib.Path` has no path evidence.

With the fixed four-ring table, two class and import rules are scoped by ring
(no table, or the declared-layers form, changes nothing):

- `stateless-single-method` and `stateless-function-bag` are not reported for
  a class in an `adapters` or `entry` module that the tree uses as a value: a
  stateless codec or wiring class handed around as an object at the boundary
  is not a function-object strategy. A class is reported in every ring when
  the tree shows it is no value: the tree mentions the class name outside the
  class's own body, and every such mention is `Name.method(...)` where
  `method` is a static or class method of the class. Any other mention makes
  the class a value: the name passed as an argument, assigned, returned,
  stored, named in an annotation (`Name`, `type[Name]`), used as a base class
  or called (`Name()`), and `Name.method` read without being called. A name
  in a string counts when the string reads as an expression: a quoted
  annotation (`codec: "Name"`) or an entry of `__all__`. A method of the class
  decorated with anything but `staticmethod`, `classmethod`, `property` or
  `override` makes it a value too: the decorator registers it (a Typer
  `@app.command()`). So does a decorator on the class itself, other than
  `dataclass`, `final`, `runtime_checkable`, `dataclass_transform` and
  `deprecated`: it is handed the class (`@register`). A class imported under
  another name (`from .a import Codec as C`) is a value when the tree
  mentions that other name, however it is mentioned, a call `C.method(...)`
  included; for `stateless-function-bag`, `C().method(...)` is a call (below). A class the tree names nowhere outside its own body
  keeps the exemption: nothing shows how it is used, and code outside the
  tree may hold it. Names are matched bare across the scanned tree, so a name
  two classes share counts as used as a value. For
  `stateless-function-bag`, `Name().method(...)` is a call like
  `Name.method(...)`, not a use as a value, when `Name` resolves to the
  class and the class defines `method`. In `domain`, `application` and
  unlayered modules this boundary exemption does not apply, so
  `stateless-single-method` fires there whatever the use.
- `stateless-function-bag` is also not reported, in any ring and with or
  without a layer table, for a class the tree receives as a value. Such a
  class stands for an interface, and module functions would break its
  callers. The value uses are exactly these, where the value is the class,
  or an instance built on the spot (`Name()`):
  - an argument of a call, or a default of a function or lambda;
  - the value of a `return`, `yield` or `yield from`, or the body of a
    lambda;
  - a store in a field: an assignment to an attribute, or in a class body,
    also under an `if` or `try` there;
  - a store in an item of a container that is not local to a function
    (`CODECS["tax"] = Name`, `self._codecs["tax"] = Name`);
  - a list, tuple, set, dict or comprehension of them given to a name that is
    not local to a function, or added to such a name with `+=` or `|=`;
  - the name of the class in an annotation of a parameter, field or return,
    or in the bound of a type parameter.

  Containers, comprehensions, conditional expressions, `or` and `:=` are
  looked through. In an annotation a dotted name is one name (`Name.Inner`
  does not name `Name`), and a string of `Literal`, the metadata of
  `Annotated` and a call name nothing. Not value uses: a mention inside the
  class's own body, a plain module-level alias (`codec = Name`), a container
  local to a function, a method read (`Name.method`), `with Name() as x`,
  `for x in (Name, Name)`, a `match` class pattern, and an instance bound to
  a local and then passed (`x = Name(); charge(x)`).

  Each name is resolved to its class through the imports of the scanned
  tree, those inside a function too, with their aliases, re-exports and star
  imports. A name that cannot be resolved changes nothing. So does a name
  that a function, a class body or a type parameter binds some other way (a
  class body's names are not seen inside its methods), and a module name
  that a function rebinds through `global`.
- `concrete-cross-package-import` is not reported for imports made by an `entry`
  module: the entry ring is the composition root and wires concrete adapters.
  It is also not reported when the import points at a strictly inner ring
  (entry, adapters, application, domain, outermost first): the Dependency Rule
  lets an outer ring depend on the entities of an inner one, so an adapter or
  use case importing a domain class is not a leak. A domain module importing
  a class of another top-level package that is also in `domain` is not
  reported either: domain entities legitimately refer to each other. The same
  holds for an `adapters` module importing a class of another top-level
  package in `adapters`: adapters compose each other, and building the
  sibling adapter is the wiring, so a Protocol would only add a factory. It
  still fires when the imported module is in the same `application` ring (in
  another top-level package; a Protocol would decouple them) or an outer
  ring, or matches no ring, and for imports made by unlayered modules.
  The rule is advisory and not gate-capable, so under `design diff` and
  `design check` adopters see these findings removed from the added set, and
  nothing new can block.
  The ring of the imported module is that of the module the name is imported
  from, not of a re-exported definition behind it. With no table, or the
  declared-layers form, nothing changes.

Data-placement checks run **without** layer configuration too. With a table,
declarations and consumers in `entry` or `adapters` are excluded; application,
domain and unlayered modules remain eligible:

- `envied-data` (D1): a dataclass, NamedTuple, attrs-like or slotted data class
  with no public behavior beyond properties has at least two distinct fields
  read together in a function in another module. Keyed on the data class.
- `feature-envy` (D2): a function reads at least three distinct attributes of
  one explicitly typed project-class parameter; in methods that must exceed
  the number read on `self`. `from_*` classmethods are exempt. A parameter
  whose annotation resolves to a project class that is a `typing.Protocol`
  (or `typing_extensions.Protocol`) class, or an `abc.ABC` class declaring one
  of `abstractmethod`, `abstractproperty`, `abstractclassmethod` or
  `abstractstaticmethod`, is skipped: behavior cannot move onto an interface,
  since every implementation would have to carry it. Bases and decorators are
  resolved through the module's imports (aliases and `abc.` or `typing.`
  attribute spellings included; a name bound only by imports of the marker,
  such as a `try`/`except ImportError` or `sys.version_info` pair, counts), so a
  `Protocol` from `asyncio` or Twisted, an ABC with no abstract method, a
  look-alike decorator and every other concrete class are still reported. Known
  limits, also reported: a `metaclass=ABCMeta` class; a class that is abstract
  only through a project base (`class Item(Base)` where `Base(ABC)`); a
  Protocol re-exported from a project module (`from .compat import Protocol`),
  since a relative import is not followed; and a name with another binding
  (`else: Protocol = object`). `feature-envy` stays advisory; it is not
  gate-capable, so `design check` never fails on it.
- `message-chain`: a function reaches through one object into those behind it,
  as in `order.customer.address.city`. A chain starts at a parameter whose
  annotation names a class of the scanned tree, or at a field or property of
  `self` that does; each further attribute read or method call is a step. The
  class of a step is read from the tree: an annotated field, a property's or a
  called method's return annotation, `Self`, and the same on the class's bases
  in the tree. The function is reported when one chain takes a step on at
  least two classes of the tree other than the one it started at. One finding
  per function names its longest chain and the classes it reaches through:
  `reaches order.customer.address.city through Customer and Address`. Ask the
  first object for what you need: give its class a method that returns the
  answer. Left alone: a step on an object of the same class as the one it was
  read from (a fluent chain such as `query.where(...).limit(...)`); a step on
  an object of the function's own class; and any step whose class the tree does
  not say, so a value from outside the tree, a missing annotation, an
  annotation that is a union or a container, a module path (`os.path.sep`) and
  an enum member end the chain there. `message-chain` stays advisory; it is not
  gate-capable, so `design check` never fails on it.
- `data-clump` (D3): at least four field/parameter names are shared by at least
  three class/signature owners. Names occurring in fewer than three owners are
  pruned before pairwise intersections, retaining maximal sets for each identical
  owner group. Higher-order subsets can still be missed when every pair has extra
  names that survive this global frequency filter. Each occurrence
  is keyed on its owner, with comma-separated sorted names in `detail`.
  Overload stubs and Protocol methods are not owners. A class and its methods
  count as one independent owner, reported once on the first matching declaration
  (the class when its fields match). Separate signature name sets are never
  unioned to fabricate support.
  One class that holds exactly the shared names is not reported, and each other
  owner's `detail` ends `; <Class> holds them`, the type to pass in place of the
  names. A class holds them when they are its fields, or the parameters of its
  `__init__` or `__new__` (it may keep them in private fields). Two or more
  such classes repeat each other, and all are reported. The cause id of a clump
  is made from the names alone, so it does not change when such a class appears.
- `misplaced-function` (D4): a public module function's first positional
  parameter is annotated with a project class and the function reads, writes
  or calls a member of that parameter (a nested function or lambda counts), or its return annotation names a
  project class whose fields it reads. A function that only passes its first
  parameter on is not reported, and neither is one whose first parameter is an
  interface (a `Protocol`, an `ABC`, or a class with an `@abstractmethod`): the
  class could not hold it.
  The move would take the function's imports with it: each import of its own
  module, outside every function and class body, that binds a name the
  function uses and does not bind itself (Python's symbol table decides
  which names the function reads from its module: a parameter or a local of
  the same name is not such a read).
  Each such import names one scanned module, read as the `layers` gate reads
  it: `from a import b` names `a.b` when that is a module, else `a`; `import
  a.b` without `as` is used through `a.b` or the bare `a`, not `a.c`; a star import of a scanned
  module is used by a name that module binds outside its functions and
  classes (`__all__` is not read). A function is
  not reported when one of the following refuses the move.
  An import circle: the function uses, at run time, a project class of
  another module or one of those imports, and importing that module loads the
  module of the class the function would move onto, directly or through the
  scanned modules it imports (any `import` or `from ... import` of that module
  or of a name in it, star imports included). Importing a module imports its
  packages first, so each package's `__init__.py` is followed like any other
  module, except a package around both the module being imported and the
  class's module: that one is loading already. A name used only in an
  annotation, an import under `if TYPE_CHECKING:` and an import inside a
  function make no circle. The function's own module counts too: when the
  function reads, at run time, a name that module defines (a constant, a
  function or a class, a helper beside it included; its own name is not one;
  a `match` capture and a name declared `global` anywhere in the module are,
  a comprehension's variable is not),
  the class's module would have to import it, which is a circle when that
  module loads the class's module, directly or through the scanned modules it
  imports. A module that names the class only in annotations, under `if
  TYPE_CHECKING:`, loads nothing, and the function is reported. A function
  already in the class's own module is reported: the move adds no import.
  The coupling gate's limit on imports of the package's modules: the file's
  `efferent_coupling` cap in `[tool.oo-ratchet.coupling.caps]`, matched by
  its whole path from the folder of `pyproject.toml`, or without one
  10 (20 for `__main__.py`). The wider limits the coupling gate gives a
  module of the entry ring and a package `__init__.py` that only lists names
  are not used here: such a module is held to 10. The count is the modules the class's module
  imports now, plus what the coupling gate would count for the imports the
  function needs at run time: those written directly in the module body, by
  that gate's own reading of each. A module already over the limit holds a
  function that adds no import to it. Invalid coupling settings stop the scan
  with an error; with `--layers FILE` no `pyproject.toml` is read and every
  file has the default limit.
  Size: a class's module that is, or would then be, over the `module_size` or
  `complexity_excess` target is not named, because that module is to be fixed
  first. Size is counted in code lines,
  as the `oo` gate counts them: no blank lines, comment-only lines or
  docstrings. The size added is the function's own code lines, decorators
  included; the import lines it would take along are not counted.
  The layer table: the function names a project class of a module that the
  layer of the class's module may not import, needs an import of such a
  module, or imports such a module in its own body. A name in an annotation
  and an import under `if TYPE_CHECKING:` count here, as they do for the
  `layers` gate. A class defined beside the function does not count: it could
  move with it. Either form of the table decides this; a module in no layer
  forbids nothing and is forbidden to no layer. A standard-library IO call
  that the layer forbids does not exempt the function.
  `create_*` functions are exempt.

These are syntactic checks, not type or flow analysis. Receivers are typed only
by parameter annotations, local annotations, or a direct `name = ProjectClass(...)`
assignment to an imported or locally declared project class name. Repeated
bindings (including a parameter's initial binding) discard a receiver's type;
statement order is irrelevant. Import aliases and re-exports are followed as
module-level declarations only; any repeated module-level binding makes the
name ambiguous, regardless of statement order or branch. Other bindings include captures, loop/with
targets, imports, nested def/class names, walrus targets, global/nonlocal
declarations and deletions. Value aliases, factory results, call chains and container
annotations do not propagate receiver types. Nested function bodies are checked
separately, not attributed to their enclosing function.
Direct constructor assignment is ignored when the constructor name is bound
anywhere in that function; explicit annotations remain separate syntactic sources.

Additional advisory shape checks run with the same syntactic project-class index:

- `primitive-params` (D5): public signatures that need at least three `str`,
  `int`, `float`, `bool`, `dict` or unannotated values, excluding the receiver.
  Only parameters with no default count, and a keyword-only `bool` does not: a
  default, a flag, `*args` and `**kwargs` are options and fallback values, not
  the data a type would hold. A name with its fallback
  (`read_field(name, default)`) is two values and is not reported.
  With layers configured, only domain modules qualify; without layers it applies
  everywhere. Nested functions and private APIs are not public signatures.
  A constructor is read only when `hollow-class` reports its class: that class
  is a function, and the constructor's parameters are the function's. Any other
  constructor is left alone, because a small type that holds primitives must
  take them.
- `tag-switch` (D6): an if/elif chain or match with at least three literal or
  enum-member-form arms on the same name/attribute. Adapter modules are exempt.
  Contiguous same-block `if` arms ending directly in `return` or `raise` also
  form a chain; intervening statements and nested bodies break that sequence.
  Qualified member spellings are syntactic; external enum values are not inferred.
- `middle-man` (D7): at least two public methods, all single-call forwarding to
  the same `self.<field>` collaborator. Explicit Protocol subclasses are exempt.
  The field must hold a collaborator. Its declared type is the annotation in
  the class body, else the annotation where `__new__` or `__init__` assigns it,
  else the annotation of the constructor parameter assigned to it. When that
  type names a class of the scanned tree (`Worker`, `Worker | None`,
  `Optional[Worker]`, `Box[int]` for a tree class `Box`, quoted or not), the
  class is reported. When it names anything else (`str`, `list[Worker]`, a
  class from outside the tree), the calls are the class's own work on its data
  and it is not reported. A field with no declared type is reported: the scan
  cannot tell what it holds.
- `temporary-field`: a field of a class that construction leaves unset and
  only a small part of the class uses (Fowler's Temporary Field). All of these
  hold. The class has at least four methods beside `__new__`, `__init__`,
  `__post_init__` and the methods that open an object (`__enter__`,
  `__aenter__`, `setUp`, `asyncSetUp`), all of which count as construction.
  So does a method one of them calls on the object (`self._reset()`), and a
  method that one calls, however deep.
  Construction gives the field no value, or `None`: none of those methods
  stores another value, and the class body does not declare it
  with one (a dataclass field declared `X | None = None` counts as unset; a
  field a decorated class declares without a value comes from the caller and
  is set). Exactly one other method gives it a value that is not `None`. One
  or two other methods name it, and they are fewer than half the methods, so
  a field most of the class reads is state and is not reported. No attribute
  of that name is used anywhere else in the scanned tree, so no subclass, base
  or caller relies on it. A value computed once and kept is not reported: the
  method that sets it is a property, a `cached_property` or is decorated
  `cache` or `lru_cache`; the field's name holds `cache` or `memo`; or that
  method tests the field against `None` or for truth (`if not self.x`) and
  returns it. A field a property reads is not reported either: the property
  hands it to callers. Three more shapes are not reported. A method of the
  class sets the field back to `None` or deletes it: the field is a value
  held between a start step and its undo step. The method that sets it is a
  dunder method, which the language or a framework calls. The method that
  sets it is a plain setter: its body, after a docstring, is only assignments
  of its own parameters. A class method's
  stores are the state of the class and are not read. The finding is at the
  line that sets the field, its symbol is `Class.field`, and its detail reads
  `set only by parse, read only by total`. Pass the value as an argument, or
  move the field and those methods into their own class. Advisory only.
- `global-state`: a module-level name that functions or methods change
  (Fowler's Global Data and Mutable Data). The name is bound by an assignment
  at the top level of a module, or only by a `global` statement. A function or
  method of that module changes it when it rebinds it under `global NAME`, or
  changes it in place: it stores to or deletes one of its items
  (`NAME[k] = v`, `NAME[k] += 1`, `del NAME[k]`, however deep), or calls
  `append`, `add`, `update`, `pop`, `clear`, `setdefault`, `extend`, `remove`,
  `discard` or `insert` on it or on one of its items. A nested function counts
  for the function around it. Not reported: a name nothing changes; a name
  changed at the top level only, such as a table built while the module is
  imported; a parameter or local of the same name, however the function binds
  it (an assignment, a `for`, `with` or comprehension target, a capture of a
  `match` pattern, an `import` in the function, the name of an `except`
  clause, a nested function or class); a name imported from
  another module; `__all__`; and the result of `getLogger`, `get_logger`,
  `TypeVar`, `ParamSpec`, `TypeVarTuple` or `compile` (a logger, a type
  variable, a compiled pattern). A lazy value or cache with one owner is not
  reported either: exactly one function changes the name, and that function
  tests it (a comparison such as `is None` or `key in NAME`, `not NAME`,
  `if NAME:`, or `NAME[key]` inside a `try` that catches `KeyError`) and
  returns it or a value read from it. A name two or more functions change is
  reported. There is one finding per name, at the line
  that binds it; the symbol is the name and the detail names up to three of
  the functions, `changed by clear_caches and get_backend`. Give the name to
  one class that owns it. A class attribute that the class's own methods
  change is that cure and is never reported. Advisory only.
- `mutable-data`: a function that changes a collection its caller still holds
  (Fowler's Mutable Data). A parameter is read when its annotation says one
  collection (`list`, `dict`, `set`, `deque`, `Counter`, `defaultdict`,
  `OrderedDict` or a `Mutable...` one, also as `X | None`, `Optional[X]` or
  quoted). `type[dict]` is the class, not a collection, and a name the module
  imports from anywhere but `collections`, `collections.abc` or `typing` (a
  metrics library's `Counter`) is not one either. Reported: an entry removed
  (`remove`, `pop`, `popitem`, `popleft`, `discard`, `clear`,
  `del names[key]`) or overwritten under a string written in the code
  (`env["PWD"] = home`). Adding to a collection is not reported: an argument
  that collects results, a registry or a cache is passed in to be added to.
  Also not reported: a function whose name says it changes its argument (a word
  such as `add`, `delete`, `fill`, `update`, `load` or `strip`, between
  underscores or at a capital letter), a dunder method, a method of a class
  named `...Builder`; a parameter the function binds again; and a collection
  the function also adds to or names in a `while` test (a worklist). Handing
  back is not reported either: the function returns or yields the collection
  (`yield from` too) or what it took out of it, directly, through a variable,
  or inside a conditional, `or`, walrus, tuple or list expression. A call
  around a taken entry (`return Loan(terms.pop("days"))`) is not handing it
  back. A store into any slice counts as adding.
  A key written in the code that is removed (`pop` or `del`) and then stored under
  again, on that line or a later one, is left alone. `*args`, `**kwargs`, an
  unannotated parameter and a class of the scanned source are not read. There
  is one finding per function and parameter, at the first change; the symbol is
  `function.parameter` and the
  detail reads `removes an entry of names` or `overwrites an entry of env`.
  Advisory only.

  The rule reads syntax, not the paths a program can take, and stays quiet
  when that leaves it unsure. Six cases it therefore does not read: a store
  written before a removal of the same key on one line, taken for a restore; a
  removal under a condition followed by a store under its key; an early
  `return names` on one branch with a change on another; a change made before
  the parameter is bound again; a collection imported under another name
  (`from typing import List as Names`); and a `while` test that mentions the
  parameter without draining it.
- `shotgun-surgery`: three or more files that change together (Fowler's
  Shotgun Surgery): one kind of change edits all of them. A set is reported
  when at least 4 commits touch every file of it, and those are more than half
  of the commits that touch any of them. A file is in one set at most. The
  finding is on the first file of the set, its symbol is that module, and its
  detail names the others: `with keys.key_action and keys.key_listing,
  changed together in 5 of 8 commits`. Leave it when the files are the two
  sides of a port and its adapter. A module and its own tests are one file:
  `test_<module>.py` or `<module>_test.py`, beside it or in a `tests` folder
  beside it, and their commits are counted together. State files under
  `.punt-labs/` are not counted. Advisory only.

  The history is that of the repository that holds the source, read with one
  `git log`; with `GIT_DIR` set, as in a git hook, it is the repository git
  works in from the working directory. Renames are followed along each branch,
  without git's limit on how many one commit may hold. A file that two
  branches account for differently (one deleted it and the merge kept it, or
  one saw a rename the other did not) is left out. Merge commits are not
  counted, and nor is a commit that touches more than 30 of the scanned files;
  tests, documents and records do not count toward the 30, because a squashed
  pull request carries them along. There is no evidence, and the rule says
  nothing, outside a repository, before the first commit, in a shallow clone
  and with fewer than 20 commits, merges not counted; the diagnostic log says
  which. A git error fails the scan, and so does a `HEAD` git cannot read.
  Only `design list` reads history: `design diff`, `design check` and `goal
  show` do not report this rule.
- `split-cohesion` (D8): LCOM4 exceeds one for at least three instance methods,
  connected through shared `self` fields or direct calls to each other.
  Static/class methods, property/cached-property accessors (including setters
  and deleters), and `__init__`, `__new__`, `__post_init__` do not enter
  the count or graph. Nested declaration bodies do not contribute edges.
  LCOM4 is the number of connected groups the counted methods form. Two
  methods are joined when both use a field `self.X`, or when one calls the
  other as `self.m(...)`. A call `self.X(...)` where X names a method of the
  class (a plain, static or class method) is a call, not a field use; a call
  through anything else, such as a field holding an injected callable or a
  property, or a method inherited from a base class, is a use of field X. With
  fewer than three counted methods, or when no method uses a field and none
  calls a method of the class, LCOM4 is 1. A call that connects nothing (a
  method calling itself, or calling `__init__`) still counts as a call there,
  so three field-free methods with such a call score 3. The coupling
  gate's LCOM differs: it measures shared data only, so a call joins two
  methods there only through the fields the called method uses, and it scores
  the share of method pairs that share no field. A class whose methods share
  no field but all call one helper method that uses no field
  has LCOM4 1 and coupling LCOM 1.0. [Targets and Counting Rules](REFERENCE.md#targets-and-counting-rules) has the
  side-by-side rules for predicting both numbers.
- `hollow-class` (D9): a class with at most a constructor (`__init__`,
  `__new__`, `__post_init__`) and one public instance
  method, that is one function. Four shapes report. A function written as a
  class: the class has a constructor and no other method, and every use of its name in the scanned
  tree builds it and calls the method once, either `Name(...).method(...)` or
  `x = Name(...)` where the only later mention of `x` in that function is one
  `x.method(...)` outside any loop, comprehension or nested function. A call
  of any other method on the new object is another use. No object outlives the call, so the detail reads
  `every use is Name(...).method(...): a function`. Any other mention of the
  name anywhere in the tree (an instance kept in a field or a module variable,
  one returned, passed or called twice, an annotation, a base class) means the
  class is not this shape. One kept instance is still a use on the spot: a
  constructor of another class builds the name into a field
  (`self._price = Price(items)`) outside any loop, that class stores the field
  nowhere else and reads it once, as `self._price.method(...)` outside any
  loop, comprehension or nested function, in the method its users call or a
  private method that method runs once on itself, and that class is itself
  only built and called on the spot. The field is the class's own: one set or
  called on another object (`other._price`) does not count. Rewritten as a function, that class builds and calls the kept one on
  the spot. The classes are read until a round adds none, so a chain of such
  classes reports each one, and the detail names the keeper: `every use is
  Price(...).total(...), counting the one kept in a field of hollow Bill: a
  function`. A keeper whose name two classes share, or that is kept itself
  as a stored call, shelters the class as before. A class one of whose methods
  uses its own instance as a value (stores it, passes it as an argument or
  returns it) is not this shape either: the instance can outlive the call,
  and a function has none to hand on. Reading a field or an item, asking the
  type (`type(self)`, `isinstance`, `issubclass`), reaching a field by name
  (`getattr`, `setattr`, `object.__setattr__`) and `__new__`, a classmethod or
  a staticmethod returning the instance (bare, through `cast`, as a branch of
  a conditional, as an operand of `and`/`or` or drawn by `next` from a
  generator) hand nothing out; `return register(self)` passes it on. The
  instance is the one the coupling exemption reads (REFERENCE.md), so a
  factory that stores, passes or yields what it built hands it out. `__new__`
  adds every bare name returned that is no parameter; a new instance stored
  without a name (`cls._one = super().__new__(cls)`) is handed out. A nested
  function that binds the same name reads its own in its body, and the
  method's in its defaults.
  Three mentions of the class's own name inside its own body
  are not such a mention, because they keep no instance: the return annotation
  of its constructor, the name as the owner of an attribute that is not a
  method decorated with anything but `@staticmethod` (`Name.LIMIT`,
  `Name._helper(...)`), and the name inside `isinstance` or `issubclass`. A
  class whose name another class in its module shares gets none of the three. Names are matched bare, so two classes of one name
  share their uses. A function and its helpers: the class is used that same
  way, with or without a constructor; its other methods all have private
  names; and no method changes a field. A method changes a field
  when it assigns or deletes `self.<field>` or an item of it, or calls a
  method of it and drops the result, as in `self._seen.add(x)`. The detail reads
  `every use is Name(...).method(...) and no method changes a field: a
  function and its helpers`. A class with helpers whose methods change a field
  keeps working state in it and is not reported; a class with one method is
  reported even when that method changes a field, which is then a local
  variable of the function. Both shapes are judged by the rewrite
  they ask for. The public method as a function takes its own parameters and
  the constructor's (with no constructor in the class body, one for each
  declared field). Each private method as a function takes its own
  parameters and one for each field it reads, itself or through a method of
  the class it calls. A field here is any `self.<name>` that is not a method,
  a class constant or a special name; a method that passes `self` on reads
  every field. Parameters are counted as `max_params` counts them. When any
  of those functions would take more than 4 parameters, one under the
  `max_params` target, the class saves its callers and helpers those
  arguments and is not reported: the rewrite would leave a signature with no
  room for another argument. So pulling a private
  helper out of a one-method class changes whether it is reported only when
  the helper changes a field or would itself take more than 4 parameters.
  A stored call: the class has no other
  method,
  the method takes no argument and its body is one call on a `self.<field>`
  collaborator, as in `return self._gauge.measure(self._target)`; the detail
  names the field. A class beside its own work: the class has no other
  method, and the method calls at least two
  functions defined at the top level of the class's module; the detail lists
  them. It is judged by the same rewrite and not reported when the method as a
  function would take more than 4 parameters. A second public method, a special method such as `__len__`, or a
  public method that is a property, a static method or a class method means
  the class is not reported. Neither is a value or type
  declaration, a `Protocol`/ABC or a class with a base. A class whose method
  name an abstract class anywhere in the tree declares implements that
  interface (the match is by name, as for the stateless rules, so a method
  that only shares a port's method name is skipped too) and is reported only
  as the first two shapes, where nothing holds it as that interface. The rule
  applies in every ring. It does not report a stateless class holding one static method:
  that is `stateless-single-method`, which the `adapters` and `entry` rings
  exempt only for a class the tree uses as a value.
- `split-class`: one class cut into several. A base class of the scanned tree
  has two or more direct subclasses that are each built for one call: the
  body of the subclass defines one method and no other, a public instance
  method (a docstring, annotations and constants beside it are fine), and
  every use of its name in the tree builds it and calls that method once, on the spot, as `hollow-class` reads a use (`Check(ledger)
  .run(limit)`, or a local built and called once; a property read once counts
  as the call). Nothing uses the base as a type: the tree names it only in the
  base list of a class, so nothing can hold a subclass as the base. Those
  subclasses are the methods of one class. Each is reported, the base is not,
  and the detail names the others: `built for one call, as are Reset and
  Update under Operation: one class with a method each`. It names at most
  three, sorted, and counts the rest (`and 2 more`). A subclass that does not
  qualify is not counted, and the others are still reported when two or more
  qualify: one kept in a field, passed on, returned, called twice or
  subclassed itself, one whose body defines any other method (a constructor,
  a private helper, a property, a static or class method, a second public
  method: it holds work of its own, and merging it would make one class do
  unrelated jobs), one that names a second base or a class keyword, a value or type declaration, and one
  that defines a method the base also defines, constructors aside (the base
  then calls into the subclass: a template method). Nothing is reported when
  the base is named anywhere else (an annotation, `isinstance`, a call that
  builds it, an argument, an assignment), when one of its methods stores,
  passes or returns its own instance, or when the base is a `Protocol`, an
  ABC, a class with an abstract method, an exception, an enum or another
  value declaration, or is defined outside the scanned tree. Three mentions of
  the base's name in its own body are not such a use, the same three as for
  `hollow-class`. Nor is anything reported when the merge cannot be made
  within the limits: the code lines of the base's module plus those of the
  qualifying subclasses in other modules would exceed the `module_size`
  target of 400. Subclasses already in the base's module add nothing. The
  base a subclass names is resolved through the imports of its module: a
  class from outside the tree (`thirdparty.Operation`) is not the tree's
  class of that name. A class whose name another class of the tree shares is
  neither a base nor a counted subclass. Merge the subclasses into one class
  with a method each.
- `private-bundle` (D10): a top-level class with a private name (`_Name`), no
  base, no method and one to three annotated fields, when exactly one other
  top-level statement of the module names it, that statement is a class, and
  the class declares a field annotated with the bundle
  (`_settings: _Settings`). The fields are that class's own state under
  another name. A bundle that a module function or a second class names, that
  the class only passes around or keeps in a container (`list[_Row]`), or
  that is public, is not reported. A quoted annotation is not read. Keyed on
  the bundle; the detail names the holding class.
- `near-copy`: three or more small top-level classes of one package that read
  the same once their own names, their constants and their collections of data
  are left out. A collection is data when it is a table, such as
  `[Spec("leaf", LeafCodec, make=build_leaf)]`; one that reads `self`, a
  parameter or a variable is code. An entry that calls a function is compared
  as code: tables of `re.compile(...)` whose patterns differ read the same,
  those whose flags differ do not, nor do `[os.getcwd()]` and `[time.time()]`.
  Small means that the methods of the class hold at most 12 statements in all.
  `__slots__` and a `__new__` that only builds the object do not make two
  classes differ. An interface, an exception, an enum and a value
  with fields of its own are not reported: each gives its data a meaning. The
  detail names three of the other copies and counts the rest. Make them one
  class that takes the data, or one table.
- `empty-subclass`: a top-level class with exactly one base, a class of the
  scanned tree, and a body of nothing but a docstring, `pass` or `...`. It adds
  nothing to its base: use the base class and delete it (Collapse Hierarchy).
  A second base, a keyword in the class statement (`metaclass=`, or one that
  `__init_subclass__` takes), a decorator, a type parameter, an annotation, an
  assignment and a method each add something, and so does a base with a type
  argument (`Box[int]`). The class is not reported when its base, or any class
  of the tree above the base, is an exception (an empty exception subclass is
  a named error type), an enum, a `Protocol`, a `TypedDict`, a `NamedTuple` or
  a class with an abstract method. A class is an exception when a base of it
  is named `...Error`, `...Exception` or `...Warning`, or is `SystemExit`,
  `KeyboardInterrupt`, `GeneratorExit`, `StopIteration`, `StopAsyncIteration`,
  `BaseExceptionGroup` or `ExceptionGroup`, or when the tree raises it
  (`raise Name`, `raise Name(...)`) or names it in an `except` clause; a class
  the tree raises is not reported itself. Nor is the class reported when its
  base, or a class of the tree above the base, acts on each subclass: it
  defines `__init_subclass__` or is declared with `metaclass=`, so the empty
  subclass is registered or built differently. Nor is it reported when the tree tells it
  apart from its base by name: the name is inside the arguments of
  `isinstance` or `issubclass` or the type of an `except` clause, is a class
  pattern of `match`, an operand of a comparison, a key of a dictionary
  literal, an entry of a set or tuple literal, or a base of another class.
  A class that the `__init__` of a package imports, or that an `__all__`
  lists, is not reported either: code outside the tree may rely on the name.
  The base is resolved through the imports of the module, so a class is left
  alone when its base is defined outside the tree, even when a class of the
  tree has the same name (`class Child(thirdparty.Base)`), and when two
  classes of the tree share its name or its base's. The detail names the base (`adds nothing to Reader`).
- `thin-wrapper`: a top-level class that wraps one value and adds nothing,
  held by one class only. Keep the value in the class that holds it and delete
  the wrapper (Inline Class). The class has exactly one field and no
  behaviour: it is a `@dataclass` with one annotated field, or its first
  method is an `__init__` or `__new__` that only stores its one parameter in
  one field, unchanged. Beside the field it may have a docstring, a
  class-level declaration of the field, `__slots__` and one property that
  only returns the field. It has no base, no class keyword, no type parameter
  and no decorator but `dataclass`; `frozen=True` is not behaviour, `order=True`
  and `unsafe_hash=True` are. A constructor that checks or converts the value,
  raises, stores twice or has a computed default makes a value type that
  guards its data, and any other method (`__eq__`, `__str__`,
  `__post_init__`) is behaviour: neither is reported. The tree names the
  class only as the whole annotation of a field in the body of exactly one
  other class, its holder, and in calls that build it, and every such mention
  is in the holder's module. Any other mention makes it a type of its own and
  it is not reported: a parameter or return annotation (the holder's own
  methods included), a field of a second class, a part of a larger annotation
  (`list[Strength]`, `Strength | None`), `isinstance`, a base, a `match`
  pattern, the class passed as a value, or the name in a string that reads
  as an expression and is no docstring (a quoted annotation, an `__all__`). The return
  annotation of the class's own constructor is no mention. A class that the
  `__init__` of a package imports, or that a module other than the holder's
  imports, is not reported. The holder's annotation must resolve to the class
  through the imports of the holder's module: a field annotated with a class
  from outside the tree that has the same name holds another class. A class
  is left alone when two classes of the tree share its name or its holder's.
  The detail
  names the holder (`one field and no behaviour, held only by Person`).
  `private-bundle` reports a private class of one to three fields and no
  method that one class of its module holds; a class both rules find is
  reported as `thin-wrapper`.
- `lone-implementation`: an interface that one class implements, beside it
  (Speculative Generality). Merge it into its one implementation: name the
  class where the interface is named and delete the interface. The interface
  is a top-level abstract class, or a `Protocol`, of the tree. Exactly one
  class of the tree is below it, at any depth, and that class is top-level and
  not abstract. Only a class that names the interface as a base counts: a
  class that merely has the methods of a `Protocol` does not, because a
  caller writes such a `Protocol` to name what it needs of a class it must not
  import, and the tests hand it another. A `Protocol` is not reported at all
  when a third class of the tree has every method it declares: that class
  can be passed where the `Protocol` is asked for, so the `Protocol` is the
  only type it shares with the implementation. Methods are matched by name
  alone. The tests are not scanned, so the
  rule reports only where nothing shows that a second implementation is
  meant: the interface, its implementation and every module that names the
  interface are in the same package and the same layer of the layer table.
  An interface in an inner layer with its implementation further out is a
  port and its adapter, and is not reported; neither is an interface that a
  module of another package or layer names, that the `__init__` of a package
  imports, or that an `__all__` lists. Nor is an interface that a module below
  its implementation names: a module the implementation's module imports,
  directly or through other modules, cannot import the implementation in
  turn, so the interface is what keeps the two apart. A module that already
  imports the implementation's module does not count: naming the
  implementation adds no import there. Every import statement
  counts, one inside a function or under `TYPE_CHECKING` too, and the
  interface's own module counts when it names the interface outside the
  class itself. Each base is resolved through the imports of its module, so
  a class under a base from outside the tree is no implementation of an
  interface of the same name. An interface
  is left alone when two classes of the tree share its name. The detail names
  the implementation (`only DiskStore implements it, in the same package: one
  class`). Always advice: a fake in the tests is a second implementation the
  scan cannot see.
- `misplaced-class`: a class that is the one public definition of its module,
  when one other module is all that uses it. Move it beside its user. It is
  reported only when the move can be made: that module is the only one that
  imports the class's module, both are in the same layer, and the move makes no
  forbidden import or import cycle. A user's module that is, or would then be,
  over the module size or complexity excess target is not named, because that
  module is to be fixed first. Nor is one the move would fill past 90% of the
  module size target (360 of 400 code lines): the next change to it would split
  it again. Size is counted in code lines, as the `oo`
  gate counts them: no blank lines, comment-only lines or docstrings. The
  finding says the sum of the two modules and the limit (`together they are
  212 code lines, limit 400`), so a count of all lines is not mistaken for it. Nor is it reported when the user imports
  the module only inside a function, a `try` or an `if`, when a name one of the
  two defines means something else in the other, or when either runs as a script. An interface, a class that implements one,
  an exception, a subclass and a class that the `__init__` of a package imports
  stay where they are. So does a class whose only user is an `__init__.py` or a
  `__main__.py`. When history holds both files, `design list` adds how often
  they changed together (`the two files changed together in 7 of 8 commits`,
  counted as for `shotgun-surgery`). The verdict does not depend on it.
- `too-visible`: a class with a public name that only its own module uses. Give
  it a private name. A class that the `__init__` of a package imports, that
  `__all__` lists, or that a public signature of the package names is not
  reported: code outside the tree may use it. Neither is an interface, a class
  that implements one, a subclass or an exception. Always advice, because the
  scan cannot see users outside the tree.

  The last two rules read who uses each class. A module uses a class when it
  imports it, in any scope and through re-exports, or writes its name as an
  attribute or a string. The last two are matched by name alone, so a class can
  be given a user it does not have and never loses one. The size of both is the
  share of the class that is wrapping rather than work, so a tiny class weighs
  more than one with real methods.

  A class is reported by at most one of the eleven small-class rules, the first
  that finds it: `near-copy`, `empty-subclass`, `thin-wrapper`, `hollow-class`,
  `split-class`,
  `stateless-single-method`, `private-bundle`, `lone-implementation`,
  `refused-bequest`,
  `misplaced-class`, `too-visible`. `goal show` reports all
  such classes of one package as one problem whose size is the sum of theirs.
  `design check` compares the findings of every rule, so a class that gains a
  second problem is refused, and prints the first rule for each class.
- `refused-bequest`: a class with exactly one base, a class of the scanned
  tree, that rejects what the base gives it (Refused Bequest). Hold an object
  of the base and call it, instead of inheriting from it (Replace Inheritance
  with Delegation). It is advisory: `design check` never fails on it. One of
  two things is reported, the first that holds.

  `overrides <method> to refuse it`: the class defines a public method that
  its base defines too, the base's body does work, and the override's body is
  nothing but a docstring, `pass`, `...`, a `raise`, `return` or
  `return None`. A base method that itself only raises or passes is a hook to
  fill in, and overriding it refuses nothing. `__call__`, `__iter__`,
  `__len__`, `__getitem__`, `__contains__` and `__enter__` count as public
  methods; every other name with a leading underscore does not. The last
  definition of a name is the method: a stub decorated `overload` is skipped,
  in the class and in its base. A class under an `if TYPE_CHECKING:` is not
  read.

  `uses nothing of <Base>`: the class has at least two methods, and its base
  at least two public methods that do work (properties are not counted). The
  class names none of the members of its base or of the classes of the tree
  above it: it overrides no method, sets no class attribute the base
  declares, reads or writes no `self` or `cls` attribute of theirs, and never
  calls `super()` or builds itself with `cls(...)`. And the tree does not use
  it as its base: the base's name is in no annotation (quoted or not) and in
  no argument of `isinstance` or `issubclass`, the class is the base of no
  other class, and no module that mentions the class reads one of those
  members off an object other than `self` or `cls`. This half needs every
  class above the base to be a class of the tree, `object` or `Generic`:
  what a base from outside the tree gives is not known.

  Neither is reported when the class, its base or a class of the tree above
  the base is an exception or a warning, an enum, a `Protocol` or `ABC`
  subclass, or has an abstract method. A class of several bases, or with a
  keyword in its class statement (`metaclass=`), is left alone, and so is a
  base that is not a class of the tree. A dataclass that only adds fields has
  no method and is never reported. Names are matched syntactically, so the
  second half is deliberately quiet: on this package, lux, vox, quarry and
  punt-kit it reports nothing, of 159 subclasses of a tree class.
- `loop-pipeline`: a `for` loop whose whole body builds one value (Loops). The
  body is one statement, at most under one `if` with no `else`: it appends to a
  list, adds to a set, stores a dictionary item, or adds into a number. Write it
  as a comprehension, `sum` or a generator. The same block must bind the name to
  an empty value (`[]`, `{}`, `list()`, `set()`, `dict()`, the last three only
  where neither the module nor the function binds that name), or the number to a
  constant (negative too), and not mention it again before the loop. A loop that adds to
  something that already holds values is not reported. Nor is one whose target,
  iterable, filter or value names what it builds, that has an `else`, or that
  uses `await` or `yield`, an `async for`, or a loop outside a function. Nor is
  one an expression could not replace without changing behaviour: the name is
  declared `global` or `nonlocal` or named by a nested function or lambda, the
  loop is inside a `try`, its loop variable is read on a later line, or a
  dictionary key holds a slice. One finding per function names every value its
  loops build. An empty value bound by tuple assignment
  (`evens, total = [], 0`) is not read. Always advice.
- `insider-trading`: two classes that each read or write a private field of the
  other, or two modules that each import a private name of the other (Insider
  Trading). One finding per pair, on the one that comes first by file path. A
  private name starts with one underscore and has something after it: `_` and
  dunder names are none. An imported name
  may start with two underscores if it does not end with two; an attribute
  that starts with two is mangled, so it is never another class's field. A class is followed through a parameter or local
  annotated with one project class (`Ledger | None`, `Optional[Ledger]` and
  `type[Ledger]` too), a local assigned a
  constructor call, a field whose type is declared, or the class name itself. It
  is not followed through a name declared and assigned later
  (`ledger: Ledger` then `ledger = Ledger()`), through the result of a call
  (`Ledger().`), through an unannotated field, or inside a function, lambda or
  class within a method. Also not read: a private field inherited from a base,
  a class-level default without an annotation, a `ClassVar` read through the
  class name, a mangled `_Q__y` name, a parameter bound a second time, a field
  set in `__new__` on a name other than `self`, and a class that arrives by
  star import or is imported twice. A private method is not a field. A class and its own
  subclass may share, and a pair in which either class has a base that cannot be
  resolved, a standard library base included, is left alone. An imported name
  counts when the module it comes from binds it at its top level. Modules of the
  tests (a `test` or `tests` folder, `test_*`, `*_test`, `conftest`) are left
  out. The rule covers every layer: privacy between two classes or modules
  applies in all of them. `cls` means the class only as the first parameter of
  a class method. Always advice.
- `size-cap`: modules over 400 code lines, classes over 25 methods, signatures
  over five parameters, or complexity over ten. Code lines and complexity use
  existing ratchet measures; parameter counting excludes receivers and variadics.
  A symbol has one finding with all exceeded measures in `detail`; module overflow
  is keyed on `<module>`. These caps apply regardless of layer.

All design findings remain advisory and exit 0, except under `design check`
(below). These ceilings are design signals; the OO and coupling targets are separate.

## Base-ref Design Ratchet

`design diff --base-ref REF` scans the base commit and reports only the findings
the change adds and removes. `design check --base-ref REF` prints the same report.

A finding is identified by its rule, module and symbol. A finding of a module
that git reports as renamed since the base is compared under the new module name,
so a rename or a directory move alone adds and removes nothing. A `layer-import`
symbol that names a renamed module is renamed with it. Findings are matched one
for one: two at the base and three now is one added. A removed finding is listed
under the module name it had at the base. A renamed source directory is scanned
at the base where its renamed files were, and only the findings of renamed files
are carried over. Git compares the base with tracked
files, so stage a new path (`git mv`) for a local run to see the rename.

```bash
oo-ratchet design diff src/pkg/ --base-ref origin/main
oo-ratchet design diff src/pkg/ --base-ref origin/main --layers layers.toml --json
oo-ratchet design check src/pkg/ --base-ref origin/main
```

`--base-ref` scans the source at the Git merge-base of the reference and `HEAD`,
then scans the working tree, including uncommitted Python files. It uses the OO
gate's Git adapter and per-file metric comparison; no baseline file or audit
waiver is read. The base scan uses an isolated detached worktree that is removed
afterward, also when the run is stopped by Ctrl-C, SIGTERM or SIGHUP. A run ended
by SIGKILL, stopped again while it cleans up, or stopped while git needs more than
10 seconds to finish creating the worktree, leaves some of it; the next run
in the repository that makes such a worktree removes the rest and its
registration, and leaves the worktree of a run still going alone. If the folder is
already gone, as after a reboot that clears `/tmp`, only Git's registration is
left, and `git worktree prune` clears it. On Windows a leftover stays until you
remove it. Without `--layers`, each tree discovers its own layer configuration; an
explicit override is applied to both scans.

Design debt is a multiset of `(rule, module, symbol)` keys: line numbers and
diagnostic detail do not participate. Each finding contributes one occurrence;
an increased count adds debt even when that key already exists. Reports repeat
a key once per added or removed occurrence, in sorted order.
Modules are dotted names rooted at the scanned
package (`pkg.sub`, including its `__init__.py`), not checkout paths. Only a git
rename matches keys of two module names; no other finding offsets another.
If a module and a package share an import name (`foo.py` and `foo/__init__.py`),
both are scanned. The package retains `pkg.foo`; the shadowed file uses a
source-relative identity such as `pkg:foo.py`. Layer matching and relative
imports still use the logical import spelling for both files.

The ordered, unweighted verdict is:

1. Any added Tier 0 key (`size-cap`, `layer-import`, `domain-io`):
   **`would-fail: tier0`**.
2. Any added Tier 1 key (every other design rule): **`would-fail: tier1`**.
3. Otherwise, any removed Tier 1 key: **`good-deed: trade`**. This is a
   repository-wide trade; any Tier 2 regressions are explicitly accepted.
4. Otherwise, any Tier 2 per-file OO metric regression: **`would-fail: tier2`**.
5. A Tier 2 improvement and no regression: **`good-deed`**; else **`neutral`**.

Removing only Tier 0 debt does not buy a trade. Tier 2 reuses the existing OO
comparison and new-file absolute checks, comparing a renamed file with its old
one, with no weighted sum. Text prints the verdict, added/removed keys for each design tier, then
per-file OO metric deltas; JSON includes the same content, improved/regressed
lists and accepted regressions. Both formats have deterministic ordering and
are byte-identical on repeat runs against unchanged inputs.

**`design diff` does not gate a build.** All findings and verdicts
exit **0**, even `would-fail`. Invalid paths, refs, layer configuration,
unreadable Python or parse errors exit **2** rather than presenting an incomplete
scan as an improvement.

**Under `design list`**, a module that does not parse is listed under
`skipped (unparseable)` (the `skipped` array in `--json`) and the run still
exits 0. A module too deeply nested for Python to build its syntax tree is a
parse error, under `design list`, `diff` and `check` alike. A module that
parses but is nested too deeply to walk stops the run with an error. A module or
directory the scan cannot read (no read permission, not
UTF-8) exits **2** with `cannot read <path>: <reason>`: the findings of such a
scan would describe only part of the package.

`design check --base-ref REF` is the opt-in gate. It exits **1**, after printing
the report, when the comparison adds a finding of a **gate-capable** rule, and
writes the added keys to stderr. `design diff` and `design check` require
`--base-ref`; without it they exit 2 (`oo-ratchet: error: Missing option
'--base-ref'.`). `design list` takes no `--base-ref` and exits 2 when given one.
Added findings of every other rule still exit 0.

Limits of the comparison: it matches findings by key (rule, module, symbol), so
moving code to another module without a rename git can detect reads as one
removed and one added key (exit 1), and swapping one forbidden import for another
with the same exported name reads as unchanged (exit 0). For an exact edge-by-edge check of forbidden
imports use the `layers` gate, which baselines module-pair edges.

Gate-capable rules are the ones measured right at least 90% of the time on vox,
quarry, lux and z-spec ([`architecture/b4-design-precision.md`](architecture/b4-design-precision.md) holds the
method, the raw labels and the table):

`layer-import`, `unlayered-module`, `thick-entry`, `size-cap` and
`stateless-single-method` (`Rules.GATE_CAPABLE` in `core/domain/findings.py`).
`hollow-class`, `split-class` and `private-bundle` are gate-capable too, and
are not in that measurement: each states a fact about the code (how the tree
uses the class, or what the class holds), so `design check` exits 1 on a
change that adds one.
`empty-subclass` and `thin-wrapper` are gate-capable on the same ground: each
states what the class holds and how the tree names it.
`refused-bequest` stays advisory: whether the tree uses a class as its base is
read from names, and no measured precision record exists for it.
`near-copy` and `misplaced-class` are gate-capable as well. Read by hand on lux
and vox, 10 of 10 near-copies and 38 of a random 40 misplaced classes were
right. A change is refused for a misplaced class only when it adds that class:
`diff` and `check` leave out a class of the base tree that becomes misplaced
where it is, and one that was misplaced and whose unchanged code now sits in
another module, and `design list` and `goal show` still report it. A class of a
renamed module is left out only when it was already misplaced at the base, so a
move that misplaces it is refused. `too-visible` was right 13
times of 13 there and stays advisory.
The first four state a fact about the code, rechecked by an independent count;
their precision is relative to the declared layer table and the stated ceilings.
The other rules stay advisory; their measured precision is in the same record.

## Design Evals

**Design evals.** `evals/design/` seeds library-loan bad/good pairs, one directory per case (including `protocol-envy`: a
concrete-class parameter is reported, a Protocol-typed one is not; and `hollow-class` and `private-bundle`, one per sub-scale rule) with
shared behavior checks and stable `(rule, path, symbol)` keys in `expected.toml`.
`tests/design/test_design_evals.py` checks recall, precision and ordering for every seeded
rule. Known false positives remain strict xfails, never fixture workarounds.
`make check` lints and type-checks the fixtures and runs the harness, but the
self-ratchets still scan only `src/oo_ratchet/`. The `layers.toml` of the
decoys, domain-ring, layer-leak and ring-precision pairs is consumed by the
scanner with `--layers` (and by the eval harness).

**Replay cases.** `evals/replay/cases.toml` lists real classes from this
repository's history, each judged by a person as `sub-scale`, `sound` or
`disputed`. `tests/design/test_replay_cases.py` scans each at its commit: a
sub-scale class must be reported and a sound one must not. `hollow-class`
reports `GoalCheck`, `ModuleCouplingMetrics` and `ClassRules`;
`private-bundle` reports `_Settings`. `stateless-single-method` reports
`DesignInput`, a stateless class with one static method in the `adapters`
ring: its one caller calls `DesignInput.report(...)` and nothing uses the
class as a value, so the ring exemption does not cover it.
