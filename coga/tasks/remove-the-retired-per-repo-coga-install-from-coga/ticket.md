---
title: Remove the retired per-repo Coga install from .coga and account for everything
  Coga writes
status: canceled
owner: nicktoper
created: 2026-12-04 11:00
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    assignee: owner
agent: claude
---

## Description

Found in magicator on 2026-12-04: coga/.coga still held a full per-repo Coga install from 2026-07-14 (src/, a 171 MB .venv/, bin/coga, COGA_PIN pinned to 1bf1ce3a, pyproject.toml, README.md, requirements.txt) next to the live state (megalaunch-selection.json, recurring-runs/, dream-scans/). Nothing used it: the coga on PATH is the uv tool. No current Coga version detects it: src/coga has no reference to COGA_PIN, and run_state.legacy_state only inventories .coga/data and .coga/tmp, so coga validate reported 242 bytes of legacy state and missed 173 MB. The owner deleted it by hand.

Since that report, commit `c9fd8c247` ("Retire the hidden coga/.coga state
directory", same day) went further. It deleted `run_state.legacy_state()` and
the `legacy-state` validate warning. It moved the megalaunch selection and
Dream scans out of `.coga/`, and the recurring redesign stopped reading
`recurring-runs/` and `recurring-clone/`. **Coga now writes nothing under
`.coga/`; every entry there is retired.** That commit also set the opposite
policy: retired `.coga/` contents are "never read, reported or removed"
(pinned by a test), and leftovers are deleted by hand. This ticket reverses
that policy so no upgrade leaves files behind silently. The owner confirms
the reversal in `review-design` (Open Questions, Q1).

The ticket has three parts: (1) report and remove retired `.coga/` content,
(2) a principle in `coga-dev/principles`, in the owner's wording, and
(3) one inventory of everything Coga writes, which `validate` reads.

### Acceptance criteria

- [ ] A new inventory (proposed `src/coga/footprint.py`, see Proposed shape)
      declares every path Coga writes today and every path an earlier version
      wrote under `.coga/`. Each entry has an owner (module), a version range
      (`since`, and `until` for a retired path) and a removal rule.
- [ ] Repo-wide `coga validate` (`validate.run()`) reports each top-level
      entry of `<coga root>/.coga/` as a `retired-state` warning (severity
      `warn`, task `(state)`). The message names the path, its size on disk,
      the Coga versions that wrote it and what to do. Size is computed with
      `lstat` and never follows a link or a Windows reparse point.
      `validate_task()` (single-ticket validate) does not report it.
- [ ] `coga validate --fix` removes the entries whose removal rule is `fix`:
      `src/`, `.venv/`, `bin/`, `COGA_PIN`, `pyproject.toml`, `README.md`,
      `requirements.txt`, `tmp/`, `megalaunch-selection.json`, `dream-scans/`.
      It records one `Fix(kind="retired-state", task="(state)", path=...)` per
      removed entry. A failed removal becomes a `retired-state` issue naming the
      failure, and the run continues.
- [ ] `data/` keeps the existing pending-handoff rule. `--fix` removes it only
      when no `step-exit-failed` file and no `rebase-saved/` directory exist
      anywhere under it. Otherwise it stays, and the warning lists those paths
      and says to finish the handoff or inspect the backup, then delete
      `data/` by hand.
- [ ] Entries whose removal rule is `report` (`recurring-runs/` and
      `recurring-clone/`, pending Q1) and any entry the inventory does not list
      are reported and never removed. An unlisted entry is reported as "not
      written by any known Coga version; inspect it and delete it by hand".
- [ ] When `--fix` leaves `.coga/` empty, it removes the directory itself.
- [ ] Live state survives `--fix`: tickets under `tasks/`, `recurring/`,
      `coga.local.toml` and a live launch scratch token. The existing
      `orphan-tmp` sweep behaves as before.
- [ ] Test (new, in `tests/test_run_state.py` or a new `tests/test_footprint.py`):
      a fixture repo holds the July 2026 install (`src/`, `.venv/`, `bin/coga`,
      `COGA_PIN`, `pyproject.toml`, `README.md`, `requirements.txt`), `tmp/`,
      `data/` in both the clean and the pending variants, `dream-scans/`,
      `megalaunch-selection.json`, `recurring-runs/`, an unlisted entry, a
      symlink pointing outside `.coga/`, and live state. Assert the report
      (every entry with a size), what `--fix` removes and keeps, that the
      symlink target survives, and that a second `validate` reports only the
      kept entries.
- [ ] `tests/test_run_state.py::test_validate_ignores_retired_areas_and_only_repairs_new_orphans`
      is rewritten for the new policy. Its `orphan-tmp` assertions stay, and
      its pending `step-exit-failed` marker must survive `--fix`.
- [ ] Inventory consistency test: run `coga init` into a temp repo; every path
      it creates under the Coga root and the host root matches a current
      inventory entry. Every ignore line in the template
      `src/coga/resources/templates/coga/.gitignore` and in
      `commands/update.py` `_HOST_GITIGNORE_BODY` matches an inventory
      `gitignore` entry, and vice versa. Every retired entry has a removal rule
      and an `until`.
- [ ] Dream's `validate-drift/run.py` `MACHINE_LOCAL_FIX_KINDS` includes
      `retired-state`, so Dream never tries to commit the fix.
- [ ] `coga-dev/principles` has the new principle next to "Coga is
      stateless", in the wording the owner chose in `review-design` (recorded
      on the blackboard). Implement does not reword it.
- [ ] Docs updated in the same PR: `docs/release-notes/retired-coga-state.md`
      (its "Upgrading leaves existing `.coga/` files in place" paragraph is
      replaced with the validate/--fix behavior), the user topic that
      documents `orphan-tmp` (`coga/launch`, "Run state") or the topic that
      owns validate findings, `coga-dev/codebase` (new module in the source
      map), and `coga-dev/packaging` (points to the inventory for
      machine-local artifacts instead of restating the list).
- [ ] `python -m pytest` passes; `coga validate --json` in this repo is clean
      apart from pre-existing findings.

### Proposed shape

1. **Inventory module: `src/coga/footprint.py`** (new, shared core; Q3 covers
   placement). Pure data plus small helpers, standard library only:

   ```python
   @dataclass(frozen=True)
   class Written:
       path: str                 # POSIX-relative to its anchor; trailing "/" = directory
       anchor: str               # "coga-root" | "host-root" | "work-dir"
       owner: str                # writing module, e.g. "coga.commands.init"
       since: str                # first version that wrote it, e.g. "0.2.0"
       until: str | None = None  # last version that wrote it; None = still written
       removal: str = "uninstall"  # "uninstall" | "fix" | "fix-unless-pending" | "report" | "check:<kind>"
       tracked: bool = True      # committed to Git, or machine-local
       gitignore: bool = False   # init adds an ignore line for it
       note: str = ""
   WRITTEN: tuple[Written, ...]
   def retired_state_entries() -> dict[str, Written]   # top-level names under ".coga/"
   ```

   Current entries (implement confirms each against the code):
   - Coga root, tracked, from `commands/init.py` `_do_init` copying
     `resources/templates/coga/`: `coga.toml`, `context.md`, `.gitignore`,
     `tasks/`, `recurring/`, `workflows/`, `bootstrap/`, the layout contexts
     directory (see `config.resolve_layout_contexts_path`). From
     `paths.logs_dir()` and `paths.ticket_log_path()`: `log/` and per-task
     `events.log`.
   - Coga root, machine-local, ignored: `coga.local.toml`
     (`init.render_local_toml`) and the `.coga/` ignore line, kept so that
     leftovers are never committed.
   - Host root: `CLAUDE.md` and `AGENTS.md` (`init._write_agent_guides`), and
     the host `.gitignore` managed block (`update.ensure_host_gitignore`).
   - Work dir (outside the checkout): `coga-<repo>-<hash8>/`
     (`run_state`; removal = the `orphan-tmp` sweep).
   - The template ignore patterns `**/_template/` and `**/_template.md`, as
     `gitignore` entries.

   Retired entries under `.coga/` (`anchor="coga-root"`, path `.coga/<name>`):

   | name | owner | written | removal |
   |---|---|---|---|
   | `src/`, `COGA_PIN`, `pyproject.toml`, `README.md`, `requirements.txt` | `coga.commands.init` (git-clone vendoring) | 0.2.0 (#454) – #590 | fix |
   | `.venv/`, `bin/` | `coga.commands.init` (vendored CLI) | 0.2.0 – #759, before 0.4.0 | fix |
   | `tmp/` | `coga.run_state` | – 4e83d6cfc | fix |
   | `data/` | `coga.run_state` / step scripts (`COGA_TASK_DATA_DIR`, `step-exit-failed`, `rebase-saved/`) | – 4e83d6cfc | fix-unless-pending |
   | `megalaunch-selection.json` | `coga_edge.megalaunch` | – c9fd8c247 | fix |
   | `dream-scans/` | Dream scan protocol | – c9fd8c247 | fix |
   | `recurring-runs/` | recurring runner | – recurring redesign | report (Q1) |
   | `recurring-clone/` | recurring `scope: clone` | – recurring-clone-scope | report (Q1) |

   Implement turns the commit and PR references into package versions
   (from `git tag --contains` and the `pyproject.toml` version at each commit)
   where they exist. Q4 asks whether ranges should be versions or dates. The
   existing retired checks (`validate._check_legacy_shared_log` for
   `coga/log.md`, `validate._check_retired_resources_dir` for `resources/`)
   get inventory entries with `removal="check:legacy-shared-log"` and
   `"check:retired-resource-overrides"`. Their code is unchanged.

2. **Detection and removal: `src/coga/run_state.py`.** Add
   `retired_state(cfg) -> list[RetiredEntry]` (path, size, matched `Written`
   or `None`, pending paths for `data/`). Use the deleted
   `legacy_state()` walk as a model: `lstat`, `_is_reparse_point`, never
   follow links. Add `remove_retired(entry) -> list[str]`, which reuses
   `_remove_tree()` (it already handles read-only trees and never follows
   links) and `_summarize()`. Add a small `_human_size(n)` (for example
   `173.4 MB`).

3. **Reporting: `src/coga/validate.py` `_check_run_state()`.** After the
   orphan sweep, call `run_state.retired_state(cfg)`. Without `fix`, append one
   `Issue` per entry. With `fix`, remove entries whose rule allows it, append a
   `Fix` for each, re-report the rest, then remove `.coga/` if empty. Update its
   docstring, which currently says "report the retired areas read-only".

4. **Dream:** add `"retired-state"` to `MACHINE_LOCAL_FIX_KINDS` in
   `src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py`.

5. **Tests:** the acceptance tests above. Keep `GENERATED_TEMPLATE_DIRS` in
   `tests/test_packaging.py` as is, since it lists build artifacts and not only
   Coga writes. Add a comment there that points to the inventory for the
   `.coga` entry.

6. **Docs:** the principle (owner wording), the release note, the user
   topic, `coga-dev/codebase` and `coga-dev/packaging`, as listed in the
   acceptance criteria.

Order: inventory, then detection, validate, tests, Dream kind, docs and
principle.

### Out of scope

- Refactoring `_check_legacy_shared_log` and `_check_retired_resources_dir`
  into the generic retired check. They only get inventory entries.
- Making `coga uninstall` or `coga init` read their path lists from the
  inventory. The consistency test is the guard for now; a follow-up ticket can
  remove the duplication.
- Inventorying every file inside `tasks/`, `recurring/` and other directories
  that contain files. The inventory works at the level of top-level paths and
  named files.
- Anything outside the checkout other than the launch work area: agent CLI
  session files, uv tool installs, `~/.claude`.
- Reading or migrating content from retired files (for example recovering a
  `rebase-saved/` backup). Validate only reports it.
- A `--fix` mode that removes `report`-rule or unlisted entries.

## Context

### Code facts

- `src/coga/run_state.py`: `sweep_orphans()` and `find_orphans()` handle
  the launch work area. `_remove_tree()` removes a tree, retries once with
  owner-writable directories and never follows links. `_is_reparse_point()`
  is the Windows link guard. `legacy_state()`, `LegacyArea` and
  `legacy_exit_marker()` were deleted in `c9fd8c247`; `git show
  c9fd8c247 -- src/coga/run_state.py` has the old walk to use as a model.
- `src/coga/validate.py`: `run()` calls `_check_run_state(cfg, report,
  fix=fix)` last; `validate_task()` does not call it. `Issue`, `Fix` and
  `Report` are the dataclasses near the top. `_check_legacy_shared_log()` and
  `_check_retired_resources_dir()` are the existing one-off retired-path checks.
- `src/coga/step_scripts.py` `exit_failure()` no longer reads
  `.coga/data/tasks/<slug>/step-exit-failed` (removed in `c9fd8c247`). A
  marker there is a handoff that was unfinished at upgrade. `rebase-saved/`
  backups lived under `$COGA_TASK_DATA_DIR`, which was `.coga/data/...`
  until `4e83d6cfc` ("Move launch scratch outside the checkout").
- `src/coga/commands/update.py` `_HOST_GITIGNORE_BODY` and
  `src/coga/resources/templates/coga/.gitignore` both ignore `.coga/` ("Keep
  local recurring state and backups from earlier versions out of Git").
- `src/coga/commands/init.py` `_do_init()` copies the template tree,
  writes `coga.local.toml`, and calls `_write_agent_guides()` (CLAUDE.md,
  AGENTS.md). `src/coga/commands/uninstall.py` `_Plan` lists the same
  footprint for removal.
- The vendored install: `d0645a197` (#454, 2026-06-26, v0.2.0 era) wrote
  `COGA_PIN`, `requirements.txt` and the clone. `a96c3e1e0` (#590, 2026-07-17)
  switched to vendoring the installed package. `38019f7c0` (#759,
  2026-09-08) deleted the vendored venv and `bin/` wrapper. `v0.4.0` is
  `7cccb27e4` (2026-10-02). magicator's `1bf1ce3a` is 2026-07-14.
- `tests/test_run_state.py::test_validate_ignores_retired_areas_and_only_repairs_new_orphans`
  pins the current "never read, reported or removed" policy. This ticket
  changes it.
- `tests/test_packaging.py` `GENERATED_TEMPLATE_DIRS` (`.coga`, `.venv`,
  `.claude`, `.codex`, `__pycache__`) and the local-installation fixture paths
  (`.coga/.venv/bin/activate`, `.coga/bin/coga`) treat these paths as
  machine-local artifacts outside the definition inventory.
  `docs/contexts/coga-dev/packaging/SKILL.md` restates this.
- Dream `validate-drift/run.py` `MACHINE_LOCAL_FIX_KINDS = {"orphan-tmp"}`
  filters out fixes that do not need a commit.
- Release notes: `docs/release-notes/retired-coga-state.md` (current
  "delete by hand" guidance) and `recurring-clone-scope.md`
  (`recurring-clone/` "can be deleted by hand").
- Principles: `docs/contexts/coga-dev/principles/SKILL.md`, bullet
  "**Coga is stateless.**" under `## Principles`.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

The recurring runner writes delegate on materialized period tickets. It
names the parent template's frozen bootstrap/<name> target.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev records branch:, base:, remote:, reviewed: (the commit OID),
and pr: (the full /pull/ URL). Write one field per line and omit unknown
values. coga/git owns the fields and the workflow that writes them.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/remove-the-retired-per-repo-coga-install-from-co
base: main
remote: origin

## Open Questions

**Q1. Reverse the `c9fd8c247` policy?** That commit (2026-12-04, after this
ticket was written) chose "retired `.coga/` contents are never read, reported
or removed" and told operators to delete them by hand. This spec reports all
of `.coga/` and lets `--fix` remove the safe entries. Recommendation: reverse
it as specified. `fix` covers the install, `tmp/`, `megalaunch-selection.json`
and `dream-scans/`. `data/` is removed only when it has no `step-exit-failed`
marker and no `rebase-saved/` backup. `recurring-runs/`, `recurring-clone/` and
unlisted entries are report-only. The ticket's original wording treated
`recurring-runs/` and `recurring-clone/` as live state; no current code reads
them. Should `--fix` remove them too? (The `recurring-clone-scope` release
note already says that directory can be deleted by hand.)

**Q2. Principle wording (owner decides).** The draft goes next to "Coga is
stateless". "State directory" is changed to "`.coga/`", which is now only a
retired area:

> - **Coga accounts for everything it writes.** Every path Coga writes, in the
>   repo, in `.coga/` or in launch scratch, has a declared owner (a module and
>   the versions that write it) and a removal path. When a version stops
>   writing a path, the same change teaches `coga validate` to report it and
>   `--fix` to remove it, so no upgrade leaves files behind silently.

Owner decision: _(pending, review-design)_

**Q3. Where does the inventory live?** The microkernel rule wants at least two
real consumers for a new core module. With uninstall/init reuse out of scope,
`validate` (through `run_state`) is the only production reader; the
consistency test is the other user. Options: (a) new `src/coga/footprint.py`
(recommended: it names the concept, and uninstall/init can become consumers
later); (b) a `WRITTEN` table inside `run_state.py`.

**Q4. Version ranges as package versions or commits/dates?** Several retired
paths stopped between tags (#590, #759, `4e83d6cfc`, `c9fd8c247`).
Recommendation: package versions where a tag brackets the change, otherwise
"before <next tag>" with the commit in `note`.

## Design notes

- Investigated 2026-12-18 against `main` at `dabc16a4b`. No code in
  `src/coga` writes under `.coga/`; `grep -rn '\.coga' src/coga` finds only
  the gitignore lines.
- `data/` can contain unique work (`rebase-saved/` backups as well as
  `step-exit-failed` markers), so the pending-handoff rule covers both.

## Evaluator review

**Needs revision before implementation.** The body sections compose correctly
and the frozen design workflow fits. The main risk is deleting durable work
on an ordinary repair pass. Dream's `validate-drift/run.py` defaults to fixing.

### Must resolve

1. **Protect durable data beyond the two markers (Q1).** At `4e83d6cfc^`,
   `src/coga/resources/prompt.md` (“Unversioned state”) directed agents to
   keep keys, evidence and run records in task data and shared state in
   `data/_shared/`. The shipped `coga/launch` “Run state” promised no automatic
   deletion. A marker-free tree can contain the only copy. Prefer report-only
   for populated data, or define an allowlist of disposable scaffolding.
   Test a marker-free task attachment and shared file, plus each pending
   marker independently. Keep actionable warnings for the latter.
2. **Require positive identification before removal.** In
   `c9fd8c247^:src/coga/run_state.py`, `legacy_state` silently skips
   `OSError`. That can hide a backup which the permission retry then deletes.
   Warn and retain an incompletely inspected tree. Check `.coga` itself
   before enumeration (a linked root exposes outside children), match name
   and type, and retain mismatches. A scratch probe confirmed `_remove_tree`
   uses `shutil.rmtree` and leaves a regular `COGA_PIN` in place. Unlink
   regular files separately. The chmod retry in `_make_owner_writable`
   checks only `S_ISLNK`, missing Windows directory junctions. Require no
   traversal on retry too. Test a linked root, nested link or junction,
   unreadable subtree and failed removal alongside a successful sibling.
3. **Correct the historical inventory (Q4).** At `c634bad38`,
   `src/coga/git.py::_save_pending` wrote `.coga/pending-publication.json`
   and `src/coga/review_conflict.py::_save` wrote `.coga/human-review.json`.
   Both were removed in `1099f14c3`. List and test them as known, preferably
   report-only. Also account for checkout-root `.coga/worktrees/`
   (`6bb191750`, `git._launch_worktree_base_dir`) separately from the
   Coga-root scan. `commands/update.py::write_pin` still wrote `COGA_PIN`
   after #590 through `38019f7c0^`. Use commit bounds when tags cannot
   distinguish writers. Both `c9fd8c247` and today's tree declare 0.4.1.
4. **Define what counts as a current write.** A fresh scaffold probe and
   `tests/test_init.py::test_init_into_empty_dir` confirm `bootstrap/` is
   absent. Use `commands/update.py::FRESH_SCAFFOLDS` and
   `_write_fresh_job_selection` for init, and cite separate runtime writers.
   Define directory coverage, compare ignore patterns per anchor (both
   blocks ignore `.coga/`), and distinguish ignore-only rules from writes.
   Configured contexts can be outside the init target per
   `test_init_materializes_configured_contexts_at_checkout_root`. Give them
   a checkout-relative anchor. Also `run_state._tokens` only selects token
   names and locks. The checkout record and `format_bridge._admit` migration
   journal need their own dispositions. The orphan sweep leaves both alone.
5. **Cover Dream warnings as well as fixes.** A sample `retired-state`
   warning reached the unknown-kind fallback in `validate-drift/run.py`.
   Adding only the fix filter will fail
   `tests/test_dream_validate_drift.py::test_classifier_explicitly_covers_every_emitted_validator_kind`.
   Require an explicit human-needed branch in `classify_issue` and test
   that local fixes skip Git.
6. **Settle Q2 and Q3 consistently.** The draft principle promises automatic
   removal even for report-only entries. Allow documented manual removal.
   Under `coga-dev/microkernel` (“Count callers of one symbol”, “Settled
   read/report placements”), keep the table private to the reviewed
   validation contract unless a second production consumer ships with it.
   A consistency test and future reuse do not establish shared infrastructure.

### Optional recommendations

- Attach `coga-dev/principles` for the wording change per `coga/context.md`.
  Specify logical bytes (sum of leaf `lstat().st_size`, as in the old walk)
  if that is what the warning should display.

### Verification

Five focused Linux tests passed against the current behavior (retired
state and orphan repair, fresh and relocated init, Dream classification
coverage and local fix filtering). These are baseline checks only.

### Cancellation (owner decision, 2026-12-24)

Canceled at `review-design`; nothing was implemented. Q1-Q4 are moot.

- Nothing in `src/coga` writes or reads `.coga/` any more, so leftovers cannot
  grow.
- The inventory, scanner and `--fix` rules conflict with the "Fail loud"
  principle as extended on 2026-12-08 (`2d13c6ed3`): no code to detect,
  diagnose or work around a rare case.
- `.coga/data` can hold the only copy of work, so a person has to inspect it.

Accepted cost: other upgraders are not told about a leftover vendored install.

Cleanup by hand, 2026-12-24 (paths are under `~/Code`):

- Kept: `solarmonero/coga/.coga/data` (7.8 GB, 82,072 files). Nearly all of it
  is experiment output in `evidence/` directories; the owner decides. Under
  `tasks/core/slices-native/` it has `rebase-saved/` backups in `1-poc-*`,
  `2-real-test-*` and `3b-gem5-*`, and a `step-exit-failed` marker in `1-poc-*`.
- Kept: `coga/coga/.coga/data` (this repo). It has `rebase-saved/` copies of old
  tickets and `bootstrap/orient/cleanup-backup-1796077184/`.
- Deleted: `.venv/`, `bin/` and `COGA_PIN` in `tablet/coga/.coga` and
  `codex/multiply/coga/.coga` (vendored Coga 0.3.0, about 171 MB each, unused).
  Their other entries were left in place.

Possible docs follow-ups, no ticket created:
`docs/release-notes/retired-coga-state.md` does not mention the vendored
install and still says to keep `recurring-runs/` and `recurring-clone/`; the
"accounts for everything it writes" principle could be its own docs ticket.

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: changes the owner declined
