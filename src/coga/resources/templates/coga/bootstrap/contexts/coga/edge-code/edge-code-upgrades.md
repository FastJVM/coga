# Upgrading packaged ticket and workflow-script code

This is the operator procedure owned by [coga/edge-code](SKILL.md), not an
installer, launch hook or recurring updater.

**Historical sections.** Step 4's `locate` command, *Recipe-backed recurring
shims* and *Dream Phase 1/5 reconciliation* record the procedure for releases
that shipped the `coga_edge` package. Their commands import `coga_edge` and
work only against those wheels. To upgrade to a wheel without `coga_edge`,
use steps 1–4 for the inventory, quiescing, baselines and interpreter, then
follow [Dissolving `coga_edge`](#dissolving-coga_edge). Its replacement
commands accept every older shim generation directly. Work in a reviewed migration
branch in the host Git root. Use the actual configured recurring/tasks roots
below if the repository changes the default layout. This includes parked,
blocked and legacy `paused` copies, not just the active recurring task.

1. Inventory first. These commands deliberately include hidden and ignored
   files; inspect each candidate's contents and provenance, not just its name.
   Narrow the resulting list by reviewed evidence of the affected job. A
   familiar slug or a clean Git tree does not prove upstream ownership.

<!-- migration:inventory -->
```sh
rg --files --hidden --no-ignore -g '*.py' coga/recurring coga/tasks | LC_ALL=C sort
```

For a release removing recipe targets, also inventory their exact callers in
Python shims and markdown, including Dream Phase 1/5 in templates and all
outstanding/parked period bodies. Search names even when callers are customized.
The removed names so far are:

- `validate-drift` and `cleanup-orphan-markers`, moved to `coga_edge` workers;
  reconcile Dream with [its Phase 1/5 passages](#dream-phase-15-reconciliation-recipe-removal).
- `blocker-reminders`, moved to `coga_edge.blocker_reminders`; replace
  its shim as in [Recipe-backed recurring shims](#recipe-backed-recurring-shims).
- `autoclose`, `branch-sweep`, `open-pr`, `publish-state` and
  `prepare-checkout`, deleted by the plain-Git migration with no replacement
  worker. Retire a local `autoclose-merged` or `branch-sweep` definition and
  its outstanding periods; a step that ran `open-pr` follows `code/open-pr`
  (the `git/push-and-open-pr` script); `publish-state` and `prepare-checkout`
  callers are dropped, and changes are committed with ordinary Git
  ([coga/git](../git/SKILL.md)).
- `autofix-analyze`, first moved to the command ticket
  `bootstrap/autofix-analyze` (`coga autofix-analyze`), then deleted with
  the post-sweep analyst and no replacement command. The daily
  [`recurring/autofix`](../recurring/autofix/SKILL.md) job reads the logs
  instead. Drop every `coga run autofix-analyze`, `coga autofix-analyze` and
  `run_recipe(cfg, "autofix-analyze", ...)` caller, and remove an
  `[autofix] agent` key or an `[agents.<name>].analyze` key from the
  configuration: both are now rejected as unknown.

<!-- migration:callers -->
```sh
rg -n --hidden --no-ignore -g '*.md' -g '*.py' -e 'coga run (validate-drift|cleanup-orphan-markers|blocker-reminders|autoclose|branch-sweep|open-pr|publish-state|prepare-checkout|autofix-analyze)' -e 'run_recipe\(.*(blocker-reminders|autoclose|branch-sweep|open-pr|publish-state|prepare-checkout|autofix-analyze)' -e 'coga autofix-analyze' coga/recurring coga/tasks
```

2. Quiesce affected launches and sweeps in **all participating checkouts**.
   Inspect the operator's sessions and processes (for example `ps -eo
   pid,ppid,args`), wait for scripts and private workers to exit, or explicitly
   stop their owning sessions. A ticket status alone is not process evidence.
   Keep executing code and frozen instructions untouched while a run exists;
   do not install the replacement wheel until those runs have stopped.
   A process listing taken inside a sandboxed agent session shows only that
   sandbox's processes: it is not host-wide evidence and cannot rule out cron,
   other users or hosts, agent-app schedulers, or other clones. When the
   session cannot see them, the owner records which writers participate,
   which are excluded, and who stops them. An observed editable install or a
   fresh import is not upgrade evidence and does not prove a running
   supervisor reloaded the code; record the reviewed wheel's hash as
   step 4 requires.

3. Retain the old wheel and its hash, and extract its source without running
   the job. Set `OLD_SOURCE` to that exact old shipped implementation. For
   unreleased installs record the source commit/blob too: phone-home's original
   full script was introduced by PR 880 (`ac14d63fc`), after version 0.3.2 was
   stamped. That version alone cannot establish a baseline. In a source clone
   with the verified commit available, extract it with:

```sh
git show ac14d63fc:coga/recurring/phone-home/ticket.py > /tmp/phone-home-old.py
git rev-parse ac14d63fc:coga/recurring/phone-home/ticket.py
```

For a wheel baseline, use `python -m zipfile -e /path/to/old.whl
/tmp/old-wheel` and inspect its resource tree. Keep unknown origins and byte
differences as review items. Repeat this comparison with `CANDIDATE` set to each
inventoried source, including committed customizations:

<!-- migration:compare -->
```sh
if test -f "$OLD_SOURCE" && cmp -s "$OLD_SOURCE" "$CANDIDATE"; then
    printf 'stock: %s\n' "$CANDIDATE"
else
    printf 'review: %s\n' "$CANDIDATE"
fi
```

4. Install the new wheel in the existing Coga environment. Resolve its actual
   interpreter from the console script's shebang. A user install's scripts
   directory need not contain Python; for a uv/pipx environment, keep the
   shebang's interpreter path without resolving its symlinks out of the venv:

<!-- migration:interpreter -->
```sh
COGA_PY=$(python3 - <<'PY'
import os
from pathlib import Path
from shutil import which

script = which("coga")
if script is None:
    raise SystemExit("coga is not on PATH")
with Path(script).open() as stream:
    line = stream.readline().rstrip("\r\n")
interpreter = line[2:] if line.startswith("#!") else ""
path = Path(interpreter)
if (not path.is_absolute() or any(c.isspace() for c in interpreter)
        or not path.name.startswith("python") or not path.is_file()
        or not os.access(path, os.X_OK)):
    raise SystemExit("No direct Python shebang: inspect the launcher and use its environment manager to identify the interpreter")
print(interpreter)
PY
) &&
"$COGA_PY" -c 'import sys; print(sys.executable)'
```

Stop if resolution fails. For an `env` shebang or shell wrapper, inspect the
launcher and its owning environment manager, set `COGA_PY` to that
installation's Python, and verify it with `"$COGA_PY" -c 'import sys;
print(sys.executable)'` before proceeding. Do not substitute an unrelated
ambient Python. Then upgrade that installation:

```sh
"$COGA_PY" -m pip install --upgrade /path/to/reviewed-coga.whl
```

For a tool environment without pip use its existing environment manager to
replace that same installation. Record the wheel hash (`sha256sum
/path/to/reviewed-coga.whl`), not just `importlib.metadata.version("coga")`.
Locate the new files by importing, which does not execute `main` or deliver:

<!-- migration:locate -->
```sh
"$COGA_PY" -c 'from pathlib import Path; import coga_edge.phone_home as job; from coga.paths import packaged_template_path; print(Path(job.__file__).resolve()); print(packaged_template_path("recurring", "phone-home", "ticket.py"))'
```

Set `NEW_SHIM` to the second printed path. Review old/new artifact diffs.
For each **proven stock** candidate selected for continued execution, prepare
this guarded replacement (with `OLD_SOURCE`, `CANDIDATE`, `NEW_SHIM` set to
absolute paths). It refuses unknown/edited files rather than overwriting them:

<!-- migration:replace -->
```sh
cmp -s "$OLD_SOURCE" "$CANDIDATE" && cp "$NEW_SHIM" "$CANDIDATE"
```

For a package-backed parent, do not copy a shim beside its state carrier:
upgrade the package instead. A carrier plus local executable is an incomplete
fork. The replacement procedure above applies to existing full local definitions
and already-frozen period scripts; it never materializes a missing definition.

Select both the template and outstanding periods, including parked ones that
may resume. Do not regenerate periods, reset parent markers, or complete/cancel
tasks to obtain new code. Preserve frontmatter, blackboards, `period_state`,
generation, frozen workflows and unrelated attachments byte-for-byte.

For each edited file, explicitly choose a manual port to the new implementation
or retention as a full local fork, and review compatibility with the new shared
core. Unknown baselines stay unchanged until reviewed. To create a fresh full
fork after adoption, inspect the first located path (`IMPLEMENTATION`), then:

```sh
less "$IMPLEMENTATION"
cp "$IMPLEMENTATION" "$CANDIDATE"
git diff -- "$CANDIDATE"
```

Retain any previous customized source in Git before replacement. Restore the
stock shim to rejoin upstream implementation updates.

### Recipe-backed recurring shims

The release that moved blocker-reminders to
`coga_edge.blocker_reminders` removed its name
from `coga run`. Shims written before it reach the old code in one of two
stock shapes, and both stop working once the new wheel is installed:

- the registry shim (PR 827, `368ae080b`) calls
  `run_recipe(load_config(), "<name>", [])` and then runs `coga bump` itself.
  It now fails with `unknown recipe '<name>'`;
- the earlier direct shim (PR 705, `df1d06022`) imports
  `coga.blocker_reminders`, which no longer exists. It
  now fails with `ModuleNotFoundError`.

Either failure leaves the period `active` and reported by the sweep. It
never runs other code. Copies live wherever recurring creation or a full local
override put them: a full override's `coga/recurring/<name>/ticket.py`, each
outstanding period's `ticket.py`, and parked copies. A package-backed
definition (a state-only carrier) needs no template change: its future periods
copy the new packaged shim. Inventory the callers, including customized ones:

<!-- migration:recipe-shim-callers -->
```sh
rg -n --hidden --no-ignore -g '*.py' -e 'coga run (blocker-reminders)' -e 'run_recipe\(.*(blocker-reminders)' -e 'coga\.(blocker_reminders)' coga/recurring coga/tasks
```

Each stock generation is one exact file per job. Extract both from the
retained old wheel (`coga/resources/templates/coga/recurring/<name>/ticket.py`)
or a source clone, and compare every candidate against both with the
`compare` command above. A candidate matching either is stock:

```sh
git show 368ae080b:src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.py > /tmp/blocker-reminders-827.py
git show df1d06022:src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.py > /tmp/blocker-reminders-705.py
```

Set `JOB=blocker-reminders` and locate the installed module and shim:

<!-- migration:locate-job -->
```sh
"$COGA_PY" - <<'PY'
import importlib
import os
from pathlib import Path
from coga.paths import packaged_template_path
job = os.environ["JOB"]
module = importlib.import_module("coga_edge." + job.replace("-", "_"))
print(Path(module.__file__).resolve())
print(packaged_template_path("recurring", job, "ticket.py"))
PY
```

Set `NEW_SHIM` to the second printed path, and use the `replace` command above
for each proven stock candidate, once per baseline. It refuses a customized
file. Port a customized shim by hand. Its old invocation:

```python
code = run_recipe(load_config(), "blocker-reminders", [])
if code:
    sys.exit(code)
sys.exit(subprocess.run([sys.executable, "-m", "coga.cli", "bump", os.environ["COGA_TASK_SLUG"]], check=False).returncode)
```

becomes the following call. Preserve any repo-specific reporting around it.

```python
from coga_edge.blocker_reminders import main

raise SystemExit(main([], scheduled=True))
```

`main(..., scheduled=True)` completes the step itself, so delete the shim's own `coga bump`; a
second bump would advance the next step. It also writes the shared
`## Recipe Failure` report.

To keep a reviewed copy instead of following wheel updates, copy the installed
module over a stock new shim. Do this for a full local override's
`ticket.py` (never beside a state-only carrier) or a single period's. The copy
refuses any other existing file:

<!-- migration:job-fork-copy -->
```sh
"$COGA_PY" - <<'PY'
import importlib
import os
import shutil
from pathlib import Path
job = os.environ["JOB"]
module = importlib.import_module("coga_edge." + job.replace("-", "_"))
target = Path(os.environ["CANDIDATE"])
stock = Path(os.environ["NEW_SHIM"]).read_bytes()
assert not target.exists() or target.read_bytes() == stock, f"review existing {target}"
shutil.copyfile(module.__file__, target)
print(target)
PY
```

The copy imports only shared `coga` modules and completes its own step.
Restoring the stock shim rejoins wheel updates. Inventory the callers again:
finding none (exit 1) is the expected result. Replacement and the fork copy
change no state: frontmatter, blackboards, `period_state`, generation and
frozen workflows stay byte-for-byte.

### Dream Phase 1/5 reconciliation (recipe removal)

The release that moved Dream's workers to `coga_edge` removed the
`validate-drift` and `cleanup-orphan-markers` recipe names; `coga run` now
refuses both with exit 2. Dream bodies written before it still name them: a
local Dream override's `ticket.md`, outstanding and parked Dream periods, and
customized copies. A stale passage fails its phase loudly; it never runs other
code. Reconcile each selected markdown file after installing the new wheel and
before resuming Dream. Write each passage below to a text file, without its
fence lines and without a trailing newline, and set `OLD_PASSAGE` to the old
passage and `NEW_PASSAGE` to the replacement.

If the body also contains the old dispatch paragraph, reconcile it separately
with the same command. This updates the interpreter instructions for either
package-backed or forked phases.

<!-- migration:dream-dispatch-old -->
```text
The two deterministic phases (1 and 5) run registered recipes directly from
this Dream task. Before each run, read the matching skill's
`## Known Skill Contract`, keep reads and writes inside its declared scope,
then invoke the exact `coga run` command below. The recipe inherits this
task's `COGA_TASK_*` context and writes its `## Dream Skill: <name>` section
directly to this task's blackboard. Do not create child worker tasks.
```

<!-- migration:dream-dispatch-new -->
```text
The two deterministic phases (1 and 5) run Python workers directly from
this Dream task. Before each run, read the matching skill's
`## Known Skill Contract`, keep reads and writes inside its declared scope,
then invoke the exact command below with the Python interpreter that runs
`coga`. The worker inherits this task's `COGA_TASK_*` context, writes its
`## Dream Skill: <name>` section directly to this task's blackboard, and never
advances this task. An interpreter that cannot import the worker is a failed
phase, not permission to substitute another command. Do not create child worker tasks.
```

Phase 1, as shipped before the move:

<!-- migration:dream-phase-1-old -->
```text
Read `bootstrap/dream/tasks/validate-drift`, then run
`coga run validate-drift`. The recipe runs the same deterministic surface as
`coga validate --json`, classifies every issue, and appends
`## Dream Skill: validate-drift` to this task's blackboard.
```

Phase 1 for a package-backed Dream (the shipped body):

<!-- migration:dream-phase-1-new -->
```text
Read `bootstrap/dream/tasks/validate-drift`, then run
`python -m coga_edge.validate_drift`. The worker runs the same deterministic
surface as `coga validate --json`, classifies every issue, and appends
`## Dream Skill: validate-drift` to this task's blackboard.
```

Phase 1 for a full local Dream fork that runs its own copy:

<!-- migration:dream-phase-1-fork -->
```text
Read `bootstrap/dream/tasks/validate-drift`, then run
`python "$COGA_COGA_OS_ROOT/recurring/dream/validate_drift.py"`. The worker
runs the same deterministic surface as `coga validate --json`, classifies
every issue, and appends `## Dream Skill: validate-drift` to this task's
blackboard.
```

Phase 5, as shipped before the move:

<!-- migration:dream-phase-5-old -->
```text
Read `bootstrap/dream/tasks/cleanup-orphan-markers`, then run
`coga run cleanup-orphan-markers`. The recipe detects cleanup candidates and
gates deletion through `bootstrap/delete-task` (`coga run delete-task`). That
delete surface ships, but until its cleanup PR-dispatch wiring is finished the
recipe reports `human-needed` and deletes nothing.
```

Phase 5 for a package-backed Dream (the shipped body):

<!-- migration:dream-phase-5-new -->
```text
Read `bootstrap/dream/tasks/cleanup-orphan-markers`, then run
`python -m coga_edge.cleanup_orphan_markers`. The worker detects cleanup
candidates and gates deletion through `bootstrap/delete-task`
(`coga run delete-task`). That delete surface ships, but until its cleanup
PR-dispatch wiring is finished the worker reports `human-needed` and deletes
nothing.
```

Phase 5 for a full local Dream fork that runs its own copy:

<!-- migration:dream-phase-5-fork -->
```text
Read `bootstrap/dream/tasks/cleanup-orphan-markers`, then run
`python "$COGA_COGA_OS_ROOT/recurring/dream/cleanup_orphan_markers.py"`. The
worker detects cleanup candidates and gates deletion through
`bootstrap/delete-task` (`coga run delete-task`). That delete surface ships,
but until its cleanup PR-dispatch wiring is finished the worker reports
`human-needed` and deletes nothing.
```

Choose the fork passages only for a full local Dream override (its own
`coga/recurring/dream/ticket.md` definition, not a state-only carrier) that
should keep running a reviewed copy instead of following wheel updates, and
for that override's periods. The fork path assumes the default
`coga/recurring/` layout; adjust it to the configured recurring root. Copy the
installed workers beside the override's ticket first, with `DREAM_DIR` set to
that directory. The copy refuses to overwrite an existing file:

<!-- migration:dream-fork-copy -->
```sh
"$COGA_PY" - <<'PY'
import os
import shutil
from pathlib import Path
import coga_edge.cleanup_orphan_markers
import coga_edge.validate_drift
destination = Path(os.environ["DREAM_DIR"])
for module in (coga_edge.validate_drift, coga_edge.cleanup_orphan_markers):
    target = destination / Path(module.__file__).name
    assert not target.exists(), f"review existing {target}"
    shutil.copyfile(module.__file__, target)
    print(target)
PY
```

Recurring creation copies only `ticket.py`, so the fork's periods run the
copies beside the override's ticket. A copied worker imports nothing from
`coga_edge` and stops receiving wheel fixes; restoring the
package-backed passages rejoins them.

After reviewing the diff, this bounded edit replaces one exact match in the
ticket body and preserves all other bytes:

<!-- migration:reconcile -->
```sh
"$COGA_PY" - <<'PY'
import os
import re
from pathlib import Path
path = Path(os.environ["CANDIDATE"])
old = Path(os.environ["OLD_PASSAGE"]).read_bytes()
new = Path(os.environ["NEW_PASSAGE"]).read_bytes()
raw = path.read_bytes()
frontmatter = re.match(rb"\A---\r?\n.*?^---\r?\n", raw, re.MULTILINE | re.DOTALL)
assert frontmatter, "review missing frontmatter"
fences = list(re.finditer(rb"^<!-- coga:blackboard -->[ \t]*\r?$", raw, re.MULTILINE))
assert len(fences) == 1 and frontmatter.end() <= fences[0].start(), "review ticket fence"
start, end = frontmatter.end(), fences[0].start()
body = raw[start:end]
assert old and body.count(old) == 1, "review customized or ambiguous passage"
path.write_bytes(raw[:start] + body.replace(old, new, 1) + raw[end:])
PY
```

Export these variables for the Python command. A refusal means a customized,
missing or ambiguous passage: port that copy by hand to one of the new
commands, keeping its other text. Preserving its bytes does not ensure it will
run. Inventory callers again and review each remaining one; the command
finding none (exit 1) is the expected result. Frontmatter, frozen workflows,
`period_generation` and blackboards stay untouched. Record tester adoption
before upgrading them to a contracting wheel; do not ship recipe removal as an
unattended wheel-only upgrade.

5. Review `git diff --check` and the precise file diff; merge through normal
   repo practice. In a scratch copy, verify with CI/pytest suppression and fake
   transport, never production phone-home merely to inspect code. The automated
   receipts are `tests/test_edge_distribution.py`: commands above are executed
   against stock/edited/parked legacy copies, the shipped Dream passages and
   the blocker-reminders shim; the reconciled commands and
   the replaced or forked periods then run against the installed wheel (and,
   for Dream, a full local fork), with state and unrelated text checked
   byte-for-byte.

Ensure every executing checkout and interpreter has the corresponding reviewed
repo/wheel pair before resuming sweeps. For rollback, stop affected sessions
again, restore a compatible retained wheel and the reviewed executable and
instruction edits together. **Never roll back telemetry state, task lifecycle
state or audit history.** No external repository rollout is authorized by the
implementation of this procedure.

## Dissolving `coga_edge`

The release that removed the `coga_edge` package moved each module into the
ticket or workflow script that runs it ([release notes](https://github.com/FastJVM/coga/blob/main/docs/release-notes/dissolve-coga-edge.md)).
Every packaged `ticket.py` and workflow script `run.py` is the full implementation.
A local copy that still imports `coga_edge` fails with `ModuleNotFoundError`
and leaves its ticket or period unfinished; it never runs other code. A
package-backed recurring job (a state-only carrier, or no local directory)
needs no change: its next period copies the new packaged `ticket.py`.

1. Inventory every local copy that names the package, in recurring
   definitions, outstanding and parked periods, command-ticket overrides and
   workflow script overrides. Use the configured roots if the layout differs:

<!-- migration:dissolve-inventory -->
```sh
(
  cd coga || exit 2
  rg --files-with-matches --hidden --no-ignore --sort path \
    -g 'recurring/**' -g 'tasks/**' -g 'bootstrap/**' -g 'workflows/_scripts/**' \
    -e 'coga_edge|coga\.blocker_reminders|run_recipe\(.*blocker-reminders' \
    -e 'coga run (validate-drift|cleanup-orphan-markers|blocker-reminders)' .
)
```

2. For each `.py` candidate, set `REL` to its packaged counterpart, relative
   to the package templates:

   | Local copy | `REL` |
   | --- | --- |
   | `coga/recurring/<name>/ticket.py`, `coga/tasks/recurring/<name>/ticket.py` | `recurring/<name>/ticket.py` |
   | `coga/bootstrap/<name>/ticket.py` | `bootstrap/<name>/ticket.py` |
   | `coga/workflows/_scripts/<ref>/run.py` | `bootstrap/workflows/_scripts/<ref>/run.py` |

   Set `OLD_SOURCE` to the same file from each shim generation you shipped:
   the retained old wheel's `coga/resources/templates/coga/<REL>`, plus, for
   blocker-reminders, the two earlier generations extracted under
   *Recipe-backed recurring shims*. Locate the new file without running it:

<!-- migration:dissolve-locate -->
```sh
"$COGA_PY" -c 'import sys; from coga.paths import packaged_template_path as p; print(p(*sys.argv[1].split("/")))' "$REL"
```

   Set `NEW_SHIM` to the printed path and run the guarded
   `replace` command from step 4
   (`cmp -s "$OLD_SOURCE" "$CANDIDATE" && cp "$NEW_SHIM" "$CANDIDATE"`) once
   per generation. It replaces only a byte-identical stock file. Leave a
   command ticket's `ticket.md` alone: a `bootstrap/ticket` override keeps its
   `agent:`, and only its script changes. For a local `git/session-exit`
   override, also copy the new `session_publish.py` beside `run.py` from
   the same packaged script directory. Review any existing local helper
   before replacing it. A local script directory supplies all its files.

3. A refused candidate was edited. Port it by hand: start from the new
   packaged file and reapply the local change. A script that imported a Git
   helper (`ticket_git`, `git_workflow`, `recurring_publication`) loads it from
   the `git/_lib` script library instead:

   ```python
   from coga.paths import script_library

   sys.path.insert(0, str(script_library("git/_lib")))
   from ticket_git import ...  # noqa: E402
   ```

   A `ticket.py` beside a state-only carrier is an incomplete fork; remove it
   rather than replacing it. Every local full script freezes its
   implementation: it does not follow wheel updates until its owner
   reconciles it again.

4. Retire phone-home while sweeps are quiesced. Inventory active and parked
   definitions, carriers and outstanding periods. Preserve local changes and
   state in Git before removing reviewed stock copies and their selection
   from `recurring/jobs.toml`. An active local definition can still run when
   its selection is absent, so explicitly disable a retained fork. Review
   unfinished periods with their owner before retiring them. The retired
   `[telemetry]` setting may stay in `coga.toml`.

5. Reconcile Dream's Phase 1/5 passages with the `reconcile` command from
   *Dream Phase 1/5 reconciliation*. `OLD_PASSAGE` is whichever passage the
   body holds: the shipped `coga_edge` passage (`dream-phase-1-new`,
   `dream-phase-5-new`), the older `coga run` passage (`dream-phase-1-old`,
   `dream-phase-5-old`) or a fork passage (`dream-phase-1-fork`,
   `dream-phase-5-fork`). Reconcile the dispatch paragraph
   (`dream-dispatch-new` or `dream-dispatch-old`) the same way. `NEW_PASSAGE`
   is:

<!-- migration:dissolve-dream-dispatch -->
```text
The two deterministic phases (1 and 5) run Python workers directly from
this Dream task. Before Phase 1, from the checkout root and with the Python
interpreter that runs `coga`, print Dream's effective definition directory
once and keep the printed absolute path as `<dream-dir>`:
`python -c 'from coga.config import load_config; from coga.recurring import resolve_template_source; s = resolve_template_source(load_config(require_user=False), "dream"); d = None if s.error else s.definition_dir; print(d) if d else exit(s.error or "dream has no definition directory")'`.
It prints the packaged definition, or a full local `coga/recurring/dream/`
override when one exists; a state-only local carrier holds no definition and
does not count. A non-zero exit fails the run before Phase 1. Before each
run, read the worker's `<dream-dir>/<name>/README.md` `## Worker Contract`,
keep reads and writes inside its declared scope, then invoke the exact
command below with the Python interpreter that runs `coga`. The command runs
`<dream-dir>/<name>/run.py`. The worker inherits this task's
`COGA_TASK_*` context, writes its `## Dream Skill: <name>` section directly to
this task's blackboard, and never advances this task. A worker that is missing
or cannot run is a failed phase, not permission to substitute another command.
Do not create child worker tasks.
```

<!-- migration:dissolve-dream-phase-1 -->
```text
Read `<dream-dir>/validate-drift/README.md`, then run
`python "<dream-dir>/validate-drift/run.py"`.
The worker runs the same deterministic surface as `coga validate --json`,
classifies every issue, and appends `## Dream Skill: validate-drift` to this
task's blackboard.
```

<!-- migration:dissolve-dream-phase-5 -->
```text
Read `<dream-dir>/cleanup-orphan-markers/README.md`, then run
`python "<dream-dir>/cleanup-orphan-markers/run.py"`.
The worker detects cleanup candidates and gates deletion through
`coga run delete-task` (`coga/tickets/discovery`, "Deleting a task"). Until
its cleanup PR-dispatch wiring is finished the worker reports `human-needed`
and deletes nothing.
```

   The phase passages match the shipped Dream body; the dispatch passage
   carries the shipped body's definition-directory command. Dream's workers
   live in its definition directory, so a reviewed worker fork belongs to a
   full local Dream definition `coga/recurring/dream/` (adjust the path to the
   configured recurring root). The command below materializes one from the
   installed package: absent or state-only, it copies the whole packaged
   definition and keeps a state-only carrier's blackboard; for an existing
   full local definition, it keeps that `ticket.md` and adds the packaged
   supporting files. It refuses to overwrite any other existing file. Then
   replace `<worker>/run.py` with the reviewed fork copy. Its periods resolve
   `<dream-dir>` to the local definition, and the local definition stops
   following packaged Dream updates until its owner removes it:

<!-- migration:dissolve-dream-fork-copy -->
```sh
"$COGA_PY" - <<'PY'
import shutil
from pathlib import Path
from coga.paths import packaged_template_path
from coga.recurring_state import ABSENT, CARRIER, DEFINITION, STATE_ONLY, inspect_parent_dir
from coga.taskfile import BLACKBOARD_FENCE
source = packaged_template_path("recurring", "dream")
target = Path("coga/recurring/dream")
parent = inspect_parent_dir(target)
assert parent.kind in {ABSENT, CARRIER, DEFINITION, STATE_ONLY}, f"review {target}: {parent.problem}"
fence = BLACKBOARD_FENCE.encode()
files = sorted(p for p in source.rglob("*") if p.is_file() and "__pycache__" not in p.relative_to(source).parts)
ticket = source / "ticket.md"
for path in files:
    if path != ticket or parent.kind != DEFINITION:
        dest = target / path.relative_to(source)
        assert not dest.exists() or (path == ticket and parent.kind == CARRIER), f"review existing {dest}"
for path in files:
    dest = target / path.relative_to(source)
    if path == ticket and parent.kind == DEFINITION:
        continue
    dest.parent.mkdir(parents=True, exist_ok=True)
    if path == ticket and parent.kind == CARRIER:
        saved = dest.read_bytes().split(fence, 1)[1]
        dest.write_bytes(path.read_bytes().split(fence, 1)[0] + fence + saved)
    else:
        shutil.copyfile(path, dest)
    print(dest)
PY
```

6. Run the inventory again. Paths are relative to the Coga root. Review any
   remaining matches, including historical notes. Exit 1 means no matches.
   An error (exit 2) means the inventory is incomplete.
   Frontmatter, blackboards, frozen workflows and state stay byte-for-byte.
   `tests/test_edge_distribution.py` executes these commands against stock and
   edited legacy copies and then runs the replaced scripts and reconciled Dream
   commands against the installed wheel.
