---
title: Dissolve coga_edge into ticket- and skill-owned code
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga-dev/microkernel
- coga-dev/codebase
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    skills: []
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
step: 5 (peer-review)
agent: claude
---

## Description

`src/coga_edge/` is a second Python package whose modules each have exactly
one owner: a packaged ticket or skill that reaches them through a 3-line
import shim. Shims make every owner read in two places, need their own
distribution, fork and upgrade rules (`coga/edge-code` and its upgrade
procedure), and add a third placement tier to the microkernel rule. This
ticket removes the package. Each module moves into its owner under
`src/coga/resources/templates/coga/`, so the code sits where the ticket or
skill that runs it is defined and forks by the same full-copy route as every
other packaged definition. Genuinely shared code stays in `src/coga/`. After
the change, the placement rule has two tiers: beside the owner, or in the
microkernel.

Recurring jobs already resolve their definition from the package unless the
repo holds a full local definition, and each period copies the selected
definition's `ticket.py` when it is created. Once the packaged `ticket.py`
is the full implementation, wheel upgrades reach the next period through that
existing copy. No launch-time fallback is added (see the design decision in
*Proposed shape*).

### Acceptance criteria

Removal and placement
- [ ] `src/coga_edge/` does not exist; `pyproject.toml`
      `[tool.hatch.build.targets.wheel] packages` is `["src/coga"]`; a built
      wheel contains no `coga_edge/` entry.
- [ ] `rg -n coga_edge src/ tests/ AGENTS.md docs/contexts docs/release-notes`
      finds only (a) the new release note, (b) the historical/migration
      passages in `coga/edge-code/edge-code-upgrades.md`, and (c) test
      assertions about removal. Shipped contexts, skills, workflows,
      ticket bodies and runtime code do not mention it.
- [ ] Each module lives at its owner, and the owner's file is the complete
      implementation, not a shim:
      | Old module | New home |
      | --- | --- |
      | `authoring` | `bootstrap/ticket/ticket.py` |
      | `megalaunch` | `bootstrap/megalaunch/ticket.py` |
      | `slack` | `bootstrap/slack/ticket.py` |
      | `phone_home` | `recurring/phone-home/ticket.py` |
      | `trim_log` | `recurring/trim-log/ticket.py` |
      | `blocker_reminders` | `recurring/blocker-reminders/ticket.py` |
      | `blackboard_size` | `recurring/blackboard-size/ticket.py` |
      | `validate_drift` | `bootstrap/skills/bootstrap/dream/tasks/validate-drift/run.py` |
      | `cleanup_orphan_markers` | `bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/run.py` |
      | `ticket_git`, `git_workflow` | `bootstrap/skills/git/_lib/ticket_git.py`, `.../git/_lib/git_workflow.py` |
      | `migrate_step_scripts` | `bootstrap/migrate-step-scripts/{ticket.md,ticket.py}` |
      | `migrate_in_progress` | `bootstrap/migrate-in-progress/{ticket.md,ticket.py}` |
      (paths relative to `src/coga/resources/templates/coga/`).
- [ ] Behavior is unchanged for every moved entry point: the same argv,
      exit codes, blackboard sections, notifications, `run_entry` /
      `run_reported` sequencing (report then bump, or report only), help
      and read-only guards. Each moved test still asserts the same failure
      behavior against the new location.
- [ ] No production module under `src/coga/` imports or path-loads any
      `.py` under `resources/templates/`. Core may still return their paths
      to run them as subprocesses, which `launch_script` and
      `step_scripts` already do. A guard test asserts this, replacing the
      `coga_edge` import guard.
- [ ] Every packaged `.py` under `resources/templates/` imports only the
      stdlib, Coga's runtime dependencies and shared `coga.*`. The one
      exception is a `git/*` or `code/merge-pr` script or a
      `bootstrap/migrate-step-scripts` ticket, which may import the git
      `_lib` modules after putting the directory from
      `coga.paths.resolve_skill_library` on `sys.path`. A guard test
      parses each file's imports.

Git skill library
- [ ] `coga.paths.resolve_skill_library(coga_os: Path, ref: str) -> Path`
      returns `<coga_os>/skills/<ref>` when that exists (or is a symlink),
      else the packaged `bootstrap/skills/<ref>`, and raises
      `FileNotFoundError` if the chosen directory is missing. It uses the
      same local-first choice as `launch_script.resolve_step_script`, which
      is refactored to call it. A local `_lib` therefore overrides the
      packaged one as a whole directory, never file by file.
- [ ] `git/ticket-enter`, `git/ticket-exit`, `git/recurring-enter`,
      `git/recurring-exit`, `git/push-and-open-pr`, `git/open-branch` and
      `code/merge-pr` `run.py` load `ticket_git` / `git_workflow` through
      that resolver (`ref="git/_lib"`). `code/merge-pr` keeps its ref,
      because frozen workflows name `run: code/merge-pr`.
- [ ] `git/_lib/` has no `SKILL.md`, so it is not a skill ref: it does not
      appear in `coga/.agent-skills/`, composition, or skill validation.
      The wheel still ships it, through the `bootstrap/` force-include.

Recurring jobs (bundled unless forked)
- [ ] A package-backed recurring job, where `coga/recurring/<name>/` is a
      state-only carrier or absent, materializes periods whose `ticket.py`
      is a byte copy of the installed packaged `ticket.py`. After a wheel
      upgrade, the next period runs the new implementation, and existing
      periods keep their frozen copy. `recurring._create_at_slug` already
      does this; there is no new code here, only test coverage.
- [ ] A fork remains exactly what `recurring_state.inspect_parent_dir`
      already classifies. A full local definition (kind `definition`) owns
      its `ticket.py`, and its periods copy that file. A `ticket.py` beside
      a carrier is `incomplete` and refused. A period's own `ticket.py` is
      a frozen copy, not a fork. `coga/edge-code` states this, and tests
      cover a package-backed period, a full local fork's period, and the
      incomplete case.
- [ ] trim-log's phone-home compatibility check
      (`_phone_compatible`, which compares a local or period phone-home
      `ticket.py` with the packaged bytes) keeps working now that the
      packaged bytes are the full implementation.
- [ ] Phone-home still runs its private `--worker` by re-executing
      `Path(__file__)`, which is now the period's or the fork's
      `ticket.py`. Its development-tree suppression and self-containment
      tests pass against the new file.

Dream workers
- [ ] The packaged Dream body (`recurring/dream/ticket.md` Phases 1 and 5,
      plus the dispatch paragraph) and the two worker skills' `SKILL.md`
      run `python "$COGA_COGA_OS_ROOT/.agent-skills/bootstrap/dream/tasks/<name>/run.py"`
      with the interpreter that runs `coga`. Through the generated skill
      view, that path is a local skill override when present and the
      packaged skill otherwise. The text still says an unimportable or
      missing worker is a failed phase.
- [ ] `validate_drift`'s `stale-workflow` remediation names the new
      migration command (below). It imports nothing from the migration.

Migrations
- [ ] `coga launch bootstrap/migrate-step-scripts -- [--apply | --path <ticket>]`
      and `coga launch bootstrap/migrate-in-progress -- [--apply] [--path <ticket>]`
      behave as `python -m coga_edge.<module>` did, with the same report,
      apply and exit codes. No aliases are added. The `ticket.md` files
      state the one-shot purpose and safety notes now in the module
      docstrings. `coga/lifecycle`, `coga/git`, and the four workflow
      definitions that cite `migrate_step_scripts` point at the new
      command.

Docs, fixtures, migration of existing copies
- [ ] Rewritten to the two-tier rule: `AGENTS.md`, `coga-dev/microkernel`
      (the microkernel rule, settled placements, "Edge packaging
      invariants" becomes "Packaged code invariants"), `coga-dev/codebase`
      (source map), `coga-dev/codebase/gotchas`, `coga-dev/packaging`,
      `coga-dev/internals/{agent-spawn,notifications,spool-merge,compose}`,
      `coga/edge-code` (kept at the same ref and retitled "Packaged ticket
      and skill code": placement, forks, upgrades), `coga/changing-coga`,
      `coga/first-task`, `coga/megalaunch`, `coga/recurring/templates`,
      `coga/blockers/remind`, and every shipped ticket body in the
      inventory above. Each fact keeps one owner.
- [ ] `coga/edge-code/edge-code-upgrades.md` gains a "Dissolving
      `coga_edge`" section. It gives the guarded `cmp && cp` replacement,
      with `OLD_SOURCE` set to each shipped shim generation and `NEW_SHIM`
      set to the new packaged `ticket.py`, for three cases: a full local
      definition's stock shim, an outstanding or parked period's stock
      shim, and the Dream Phase 1/5 passages (old `python -m coga_edge.*`,
      then the new skill path, then the fork path). Its fork-copy snippets
      copy packaged files with `packaged_template_path(...)`, not
      `module.__file__`. Older sections that describe a historical release
      may keep their `coga_edge` text, marked as historical.
- [ ] `tests/test_edge_distribution.py` executes the new section's commands
      against stock and edited legacy copies, as it does for the existing
      sections.
- [ ] This repo's own live copies are reconciled with that procedure in the
      same PR: the outstanding Dream period `coga/tasks/recurring/dream/`
      body and the seeded fixture's
      `tests/fixtures/seeded-repo/coga/recurring/trim-log/{ticket.py,ticket.md,operations.md}`.
- [ ] A release note at `docs/release-notes/dissolve-coga-edge.md` covers
      the removal, the new homes, the migration commands, and the breaking
      `python -m coga_edge.*` spellings.
- [ ] `uv run pytest` passes, with the exact count recorded per
      `coga-dev/testing`. `coga validate` is clean on this repo.

### Proposed shape

Design decision: copy, not resolve at launch. "Bundled unless forked"
already holds for the recurring *definition*:
`recurring.template_source_for_selection` picks a local `definition`
directory, else the packaged one. `_create_at_slug` copies that definition's
`ticket.py` into each period. The shims existed so that a frozen period
copy would still pick up the installed logic. With full implementations,
the copy is taken from the current packaged file at every creation, so
upgrades reach the next period. The only behavior that changes is that a
period materialized before an upgrade finishes on its old frozen code. That
matches the existing rule that a period freezes its dispatch
(`create_task(delegate=...)` comment) and needs no core change. We
considered resolving the template's `ticket.py` at launch with
`launch_script.script_entry_point`. That needs recurring catalog knowledge
in launch (an import cycle with `recurring.py`), a new env var for Dream
attachments, and a new rule for whether period copies win. It is listed as
an open question rather than chosen.

Order of work (keep the suite green at each step):

1. **Resolver + git lib.** Add `paths.resolve_skill_library`; refactor
   `launch_script.resolve_step_script` onto it. `git mv` `ticket_git.py` and
   `git_workflow.py` to `bootstrap/skills/git/_lib/`. In each consumer
   `run.py` replace `from coga_edge.X import ...` with a short prelude:
   ```python
   from coga.paths import resolve_skill_library
   from coga.task_env import discover_coga_os_root
   sys.path.insert(0, str(resolve_skill_library(discover_coga_os_root(), "git/_lib")))
   from ticket_git import ...  # noqa: E402
   ```
   (verify `discover_coga_os_root()`'s signature and fallback; if a script
   already receives `COGA_COGA_OS_ROOT`, prefer it). Point
   `tests/test_ticket_enter_exit.py`, `test_step_scripts.py`,
   `test_open_pr.py`, and the merge-pr tests at the moved modules through a
   path loader.
2. **Command tickets.** Replace `bootstrap/{ticket,megalaunch,slack}/ticket.py`
   with the module bodies (`git mv` the module over the shim to keep
   history; keep the shim's `__main__` call shape, `raise SystemExit(main(...))`).
   Add `tests/packaged_code.py::load_packaged_module(*parts, name=...)`,
   generalizing `tests/report_helpers.py`. It loads by path and registers
   in `sys.modules` under a stable name so `monkeypatch.setattr(module, ...)`
   keeps working. Switch `test_megalaunch.py`, `test_ticket.py`,
   `test_authoring.py`, `test_commands.py`, `test_notification_messages.py`,
   `tests/fixtures/authoring_cancellation.py` and the slack tests to it.
3. **Recurring jobs.** Same move for phone-home, trim-log,
   blocker-reminders and blackboard-size. Update `tests/conftest.py`
   `load_phone_home`, `test_trim_log.py`, `test_blocker_reminders.py`,
   `test_blackboard_size.py`, `test_telemetry.py`, and
   `test_recurring_state.py`. Rewrite `tests/test_recurring_shims.py` as
   `test_recurring_scripts.py`. It checks that each packaged recurring
   `ticket.py` is a full implementation with no `coga_edge`, that a period
   created headless runs it and closes its own step, and that a full local
   fork's period runs the fork.
4. **Dream workers.** Move the two modules to their skills' `run.py`.
   Update the Dream body, the two `SKILL.md` files,
   `test_dream_validate_drift.py`, `test_dream_worker_templates.py`, and
   `test_dream_skill_scripts.py`. Fix the `stale-workflow` remediation
   string.
5. **Migrations.** Create the two bootstrap command tickets from the
   modules. `migrate-step-scripts` imports `ticket_git` through the
   resolver. Update `test_migrate_step_scripts.py`,
   `test_migrate_in_progress.py`, and the doc pointers.
6. **Package removal.** Delete `src/coga_edge/`, fix `pyproject.toml`,
   update `test_packaging.py` (wheel contents) and `test_smoke.py`. Replace
   the edge guard in `test_edge_distribution.py` with the two guard tests
   from the criteria.
7. **Docs, upgrade procedure, release note, reconcile live copies.**

### Out of scope

- Resolving recurring `ticket.py` at launch instead of copying it (Open
  Question 2), and any change to which siblings recurring creation copies.
- Simplify/1's recurring rebuild. This ticket keeps `_create_at_slug`'s
  copy behavior as is, and simplify/1's design also says "copied as today".
- Renaming `code/merge-pr`, adding aliases for the migrations, or deleting
  them.
- A `coga validate` check for leftover `coga_edge` shims (Open Question 4).
  A stale shim already fails loudly with `ModuleNotFoundError`.
- Reducing megalaunch's or authoring's import cost, or splitting
  megalaunch's 2.5k-line module.
- Renaming the `coga/edge-code` ref.

## Context

### Code facts the spec rests on

- Recurring definition selection: `src/coga/recurring.py`
  `template_source_for_selection()` checks the active and parked parent
  dirs (`recurring_state.inspect_parent_dir`) and uses the packaged
  `packaged_recurring_dir()/<name>` only when no local `definition`
  exists. `Template.script_entry_point` is that definition's `ticket.py`.
  `_create_at_slug()` copies it with `shutil.copyfile` into the period's
  task dir ("Only the reserved name").
- `recurring_state.py` module docstring and `RUNTIME_STATE_FILES` define
  the state-only carrier. A `ticket.py` beside it is `INCOMPLETE`.
- Period identity is `TaskRef.directory == "recurring"`
  (`recurring.frozen_task_delegate`, `_live_task_for_template`).
- `launch_script.resolve_step_script()` holds the local-or-packaged skill
  choice (`skill_dir` vs `paths.bootstrap_skill_dir`) that
  `resolve_skill_library` factors out. `launch_script.script_entry_point()`
  runs a task's own `ticket.py` when no step `run:` applies.
- `agent_skills.refresh_agent_skill_view()` builds
  `<coga_os>/.agent-skills/<ref>` symlinks, local over packaged, keyed by
  directories that contain `SKILL.md`, so `git/_lib` stays invisible.
  Ordinary launch refreshes it. The `git/ticket-enter` `SKILL.md`
  ("Run the local or packaged `git/ticket-enter/run.py rebase`") is the
  precedent for agents running a skill's `run.py`.
- `task_env.build_task_env()` exports `COGA_COGA_OS_ROOT`, and
  `task_env.discover_coga_os_root()` is already used by `validate_drift`.
- Every `coga_edge` module is a single file importing only stdlib, runtime
  dependencies and `coga.*`. The one exception is `migrate_step_scripts`,
  which imports `coga_edge.ticket_git`. `validate_drift` mentions
  `migrate_step_scripts` only in a remediation string, not an import.
- `blocker_reminders` imports the private `coga.recurring._pause_origins`,
  which simplify/1 plans to delete. Whichever ticket lands second must
  reconcile it.
- trim-log's `_phone_compatible()` compares phone-home `ticket.py` bytes
  (local and period) to `packaged_template_path("recurring", "phone-home",
  "ticket.py")`. `install()` there copies `_LEGACY_INSTALL_FILES`,
  including `recurring/trim-log/ticket.py`.
- Phone-home's worker re-executes `Path(__file__).resolve()` with
  `--worker`. `_development_tree()` walks the file's parents for a Coga
  source checkout.
- `pyproject.toml` `[tool.hatch.build.targets.wheel]` ships `src/coga`;
  `bootstrap/` is excluded from the walk and force-included wholesale. So
  `bootstrap/skills/git/_lib/*.py` and `bootstrap/<cmd>/ticket.py` ship.
  `recurring/<name>/ticket.py` ships through the `src/coga` walk.
- Both migrations are recent (`09205d5e2`, 2026-11-26; `de2b1eb53`,
  2026-11-29), and `validate.py` still emits `stale-workflow` and
  `invalid-status` pointing at them, so they stay.
- This repo's `coga/recurring/*` parents are state-only carriers except
  `upstream-coga` and `usage-report`, which are repo-own jobs that don't use
  `coga_edge`. The only outstanding period is `coga/tasks/recurring/dream/`,
  which has no `ticket.py` but a body naming `coga_edge` workers.
- Current `coga_edge` mentions outside tasks (for the inventory):
  `rg -n coga_edge src tests AGENTS.md docs`.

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
## Dev

branch: coga/simplify-2-dissolve-coga-edge-into-ticket-and-sk
base: main
remote: origin


## Origin

Decided with the owner in a `coga chat` session (2026-12-04):
- Direction: no `coga_edge`; code is a ticket's/skill's, else microkernel.
- Considered and rejected: moving `ticket_git` into core (would make Git
  policy kernel); a repo-wide default enter/exit hook (owner prefers
  per-workflow hooks).
- Open for design: bundled-fallback mechanics for recurring tickets; skill
  library loading mechanism; fate of the migration modules.

## Open Questions

1. **Dream workers as skill `run.py`, not Dream ticket attachments.** The
   Origin placement said "the Dream ticket's attachments". The spec instead
   puts them beside the skills that already own their contracts
   (`bootstrap/dream/tasks/{validate-drift,cleanup-orphan-markers}`). An agent
   cannot locate a packaged Dream attachment: it lives in site-packages, and
   recurring creation copies only `ticket.py` into the period. A skill
   `run.py` is reachable local-first through `coga/.agent-skills/`.
   Choosing attachments would need either a new env var exporting the
   template's definition dir or copying more siblings into periods. Confirm
   the skill placement.
2. **Copy-at-creation vs resolve-at-launch for recurring `ticket.py`.** The
   spec keeps today's copy, now of the full implementation, so a wheel
   upgrade reaches the *next* period and an in-flight period keeps its frozen
   code. The alternative stops copying and has launch resolve the template's
   effective `ticket.py` for `recurring/<name>` tasks, so even in-flight
   periods get new code. That costs core changes in `launch_script` plus a
   migration of existing copies. It matters more under simplify/1, where a
   broken run stays `blocked` and holds the template until a human clears
   it. Is copy acceptable?
3. **`git/_lib` override granularity.** The spec resolves `git/_lib`
   local-first as a whole directory (`coga/skills/git/_lib/` replaces the
   packaged lib for every git script, packaged or local). A local override
   of a single `git/*` skill keeps using the packaged lib, as it uses
   `coga_edge` today. OK, or should a local `_lib` apply only to local
   scripts?
4. **Validate check for stale shims.** Should `coga validate` warn on any
   task/template `ticket.py` that still imports `coga_edge`, so a stale shim
   is caught before its period fails? It is currently out of scope; the
   failure is already loud at run time.
5. **Ordering with simplify/1.** Simplify/1 (at review-design) plans a new
   `python -m coga_edge.migrate_recurring_state` and deletes
   `recurring._pause_origins`, which `blocker_reminders` imports. If this
   ticket lands first, simplify/1 should ship its migration as
   `bootstrap/migrate-recurring-state` and drop the `blocker_reminders`
   dependency. If simplify/1 lands first, this ticket moves its module
   too. Which order?

## Evaluator review

**Verdict. Revise before implementation.** The proposed homes fit one PR. `recurring.template_source_for_selection`, `_create_at_slug`, and `recurring_state.inspect_parent_dir` support the proposed copy and fork rules without a new launch mechanism. The body sections compose correctly and the frozen workflow has the intended owner gate.

### Must fix before implementation

1. **Include command and Git skill overrides in the upgrade.** The existing `coga/edge-code/edge-code-upgrades.md` inventory searches recurring definitions and tasks. `coga/tickets/authoring` explicitly tells users to copy `bootstrap/ticket/` and change just `agent:`. On upgrade that user's stock local shim still wins and its import fails, including when megalaunch interviews a draft. Local copies of the Slack and megalaunch commands and Git step scripts can fail the same way, including during ticket publication. Inventory the configured local bootstrap and skill trees, offer guarded replacements for stock files, and identify edited imports for manual porting. Test that an authoring override retains its chosen interviewer and that a copied Git hook works after upgrade. Explain that a local full script now freezes its implementation on subsequent upgrades.

2. **Decide trim-log's behavior across two full-script wheels.** `src/coga_edge/trim_log.py::_phone_compatible` compares the existing phone-home period to the *currently installed* bytes, without checking its status. After a routine wheel upgrade that changes phone-home, even a completed, unedited period from wheel A makes trim-log on wheel B refuse. Migrating legacy shims once cannot address subsequent upgrades. Specify whether to retain that refusal and how the operator safely resumes, or how compatibility is established while protecting unread movement. Exercise A → B with an older stock period and with a customized period, checking the audit log and cursor on refusal.

3. **Specify migration behavior at the public launch boundary.** Both migration modules' `main` functions accept a repository without a configured user and resolve relative `--path` from the caller. Ordinary `launch._prepare_target` requires a user, and `launch_script.run_script_phase` changes cwd to the host root and exports `COGA_INVOCATION_CWD`. The step-script migration also accepts `--remote` and `--base`, rewrites immediately on `--path`, and fetches even during its default report. Define the supported userless invocation or accept the compatibility change. Require subprocess checks from a subdirectory for both path operands, help outside a repo, and refusal before writes or fetch under inappropriate read-only dispatch. `run_bootstrap_script_help` clears task-root variables, and `discover_coga_os_root(cwd)` requires an argument and can return `None`. The Git library must be available for the migration without making parser help depend on a checkout.

4. **Preserve the two documented manual operations.** `coga/blockers/remind` promises a hand run that never bumps, even with inherited valid script attribution (`tests/test_blocker_reminders.py::test_main_runs_from_the_edge_and_bumps_only_a_launched_script_task`). The existing shim calls `main([], scheduled=True)`, and the module's standalone dispatch selects scheduled mode by the filename `ticket.py`. Simply renaming the module loses the distinction. Name and test the manual invocation as well as the scheduled one. Give `recurring/trim-log/operations.md` an executable replacement for its standalone `--install` command and test it from a repo that has yet to enable the job.

5. **Resolve Dream's worker from the selected skill when discovery links are unavailable.** `agent_skills.refresh_agent_skill_view` skips a link on `OSError` or under a linked ancestor. Launch warns and continues. I forced symlink creation to raise `OSError` in scratch and confirmed the packaged validate-drift skill existed while its view entry was absent. Both Dream phases would then fail on a supported installation. Specify a path derived from the effective skill (for example via `paths.resolve_skill_path`), and test packaged and locally overridden workers with the view unavailable. A missing worker in the selected skill should still fail its phase.

6. **Narrow the import guard to the code whose dependencies this PR changes.** `bootstrap/recurring-promote/ticket.py` imports its own `promotion.py`, and `bootstrap/skills/coga/{gmail,google-calendar}/` have their own `requirements.txt` for Google client imports. The all-template rule would reject shipped behavior unrelated to the move. Keep the kernel-to-template guard on kernel sources, excluding the resource tree itself. Scope the second guard to the moved files and Git consumers, or account explicitly for owner-local siblings and optional skill dependencies.

7. **Remove the completed Dream period from the same-PR requirement.** The tracked `coga/tasks/recurring/dream/ticket.md` has `status: done`. The frozen workflow's `git/ticket-exit/run.py::commit_code` excludes the tasks tree from the PR, and its publication step carries only this simplify ticket. Leave the completed period as history and exercise the guarded reconciliation on a resumable fixture. If a live period actually needs migration at rollout, handle it on the base through its own state publication.

### Recommendations for the owner

- Record the landing order with `simplify/1-simplify-recurring-around-copied-run-tickets` in the implementation scope. Its current design adds a migration under the retiring package and removes `_pause_origins`, used by blocker reminders.
- Let the removal search distinguish current operator instructions from dated release records. `docs/release-notes/audit-retention.md` and `package-definitions.md` already name the historical install command. Point readers to its replacement without rewriting which command those releases shipped.

**Verification.** Nine existing cases passed across the trim-log incompatible-cursor, blocker-reminder manual/scheduled, step-script migration path, and in-progress migration path tests. Those tests establish the current baseline. The cross-wheel and public CLI cases above are acceptance work for the implementation.

## Owner decisions (settled 2026-12-07)

Implementation follows the spec as amended here. These decisions override the
body where they conflict.

**Scope change: delete phone-home instead of moving it.** Owner: phone-home is
a debug/reporting tool for the log and isn't needed now. Delete the
`recurring/phone-home/` template, `bootstrap/workflows/phone-home/`,
`src/coga/movement_cursor.py` (its only consumers are phone-home, trim-log and
`log_retention.fingerprint`), the `"phone-home"` entry in
`commands/update.py`, its block in the packaged `coga.toml`, and the topics
and tests that cover it. trim-log still moves to `recurring/trim-log/ticket.py`
but keeps only age-based trimming: drop `_phone_compatible` and the
unread-movement cursor guard. simplify/log/6 decides whether trim-log
survives. The phone-home acceptance criteria in the body are void, and the
release note announces that telemetry stops.

**Open Questions**
- OQ1: Dream workers live at the skill `run.py`.
- OQ2: copy at creation. In-flight periods keep their frozen code.
- OQ3: a local `coga/skills/git/_lib/` replaces the packaged lib as a whole
  directory, for every git script.
- OQ4: no validate check for stale shims.
- OQ5: main gained two more `coga_edge` modules. Their homes are
  `migrate_recurring_state` -> `bootstrap/migrate-recurring-state/{ticket.md,ticket.py}`
  and `recurring_publication` -> `git/_lib/recurring_publication.py`
  (consumers: `git/recurring-exit`, `git/recurring-publish`). Rebase onto main
  before starting; main also carries simplify/log work.

**Evaluator items**
1. The "Dissolving `coga_edge`" section also inventories
   `<coga_os>/bootstrap/*/ticket.py` and `<coga_os>/skills/{git,code}/**/run.py`.
   It replaces stock shims with a guarded `cmp && cp` and lists edited files
   for manual porting. It states that a local full script freezes its
   implementation across upgrades. Tests cover an authoring override that
   keeps its `agent:` and a copied git hook that works after upgrade.
2. Moot: phone-home is deleted (see scope change).
3. The migrations run only as `coga launch bootstrap/migrate-*` and need a
   configured user. A relative `--path` resolves against
   `COGA_INVOCATION_CWD`. `--remote` and `--base` stay. The parser runs before
   the git `_lib` loads, so `--help` works outside a repo. Tests cover a
   subdirectory invocation for each migration and help outside a repo.
4. The blocker-reminders `ticket.py` `__main__` stays scheduled, and
   `python <ticket.py> --manual` never bumps. Both modes are tested.
   trim-log's `operations.md` `--install` becomes
   `python "$(python -c 'from coga.paths import packaged_template_path as p; print(p("recurring","trim-log","ticket.py"))')" --install`,
   tested from a repo that has not enabled the job.
5. The Dream body and the worker `SKILL.md` files resolve the worker with
   `coga.paths.resolve_skill_library(coga_os, "bootstrap/dream/tasks/<name>")/run.py`
   through a `python -c` one-liner, not through `.agent-skills`. Tests cover a
   packaged worker, a local override and a missing worker, all with no skill
   view.
6. The kernel->template guard scans `src/coga/**/*.py` minus `resources/`. The
   import guard covers only the moved files and git consumers.
7. Leave the done Dream period alone and run the reconciliation on a
   resumable fixture period. The removal search excludes dated release notes,
   which get a pointer to the replacement instead.

**Migrations** move now, unchanged in behavior. Follow-up
`simplify/9-delete-the-one-shot-migrations-after-migrating-e` (draft) runs
them in every repo, then deletes all three along with validate's pointers. It
also decides whether Coga gets a "one-time recurring task".

---

## PR

```yaml
title: Dissolve coga_edge into ticket and skill code
author: claude
author_evidence: Implement session ran Claude Opus 5.5 (attended, with the owner).
head: d920012b5d9c1e1b70c9a1db57199ae47ae01c76
base: c5b0fef084c68adac1169e9608fabdc0143e1329
depth: deep
rationale: >-
  Breaking package change. It removes coga_edge and phone-home, moves the Git
  helpers to a local-first skill library, and turns the migrations into
  command tickets. Any local shim that imports coga_edge stops working until
  its owner follows the upgrade procedure. Peer review has not run yet.
implementation: >-
  Each coga_edge module now lives beside its owner under resources/templates as
  that file's full implementation. git/_lib is loaded via
  coga.paths.script_skill_library. Dream Phase 1/5 run each worker's run.py.
  The migrations are bootstrap/migrate-* command tickets: a relative --path
  resolves against COGA_INVOCATION_CWD, and --apply is refused under
  --read-only. Phone-home, its workflow, and the movement cursor are deleted;
  [telemetry] is inert but still accepted. trim-log retains by age only. The
  edge-code-upgrades.md section "Dissolving coga_edge" and the
  dissolve-coga-edge release note document the upgrade.
deviations: >-
  The owner widened scope on 2026-12-07: phone-home is deleted rather than
  moved, and trim-log drops the phone-home guard. The Dream Phase 1/5 commands
  are now inline rather than fenced, so the upgrade doc can quote them as
  exact passages.
limitations: >-
  Linux only; Windows and macOS checks are release-only. The follow-up draft
  simplify/9-delete-the-one-shot-migrations-after-migrating-e shares the
  number 9 with upstream simplify/9-run-recurring-work-in-a-temporary-worktree.
  The full slugs differ, so the draft was not renamed.
files:
  AGENTS.md: "Microkernel rule: two tiers, beside the owner or in core."
  coga/recurring/jobs.toml: "This repo drops its phone-home selection and carrier."
  coga/recurring/phone-home/ticket.md: "Removed with phone-home."
  docs/README.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/codebase/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/internals/compose/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/internals/notifications/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/internals/spool-merge/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/microkernel/objectives/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/contexts/coga-dev/packaging/SKILL.md: "Owner-topic and release-note updates for the new homes."
  docs/release-notes/audit-retention.md: "Owner-topic and release-note updates for the new homes."
  docs/release-notes/dissolve-coga-edge.md: "Release note for the breaking move and the phone-home removal."
  docs/release-notes/package-definitions.md: "Owner-topic and release-note updates for the new homes."
  pyproject.toml: "Wheel ships only src/coga."
  src/coga/commands/update.py: "Updates references to the new homes and the removal of phone-home."
  src/coga/config.py: "Drops telemetry_enabled; [telemetry] still loads but nothing reads it."
  src/coga/launch_script.py: "Step scripts resolve through resolve_skill_library."
  src/coga/log_retention.py: "Drops the phone-home movement hold."
  src/coga/movement_cursor.py: "Removed with phone-home."
  src/coga/paths.py: "Adds resolve_skill_library and script_skill_library."
  src/coga/recurring.py: "Updates references to the new homes and the removal of phone-home."
  src/coga/recurring_state.py: "Updates references to the new homes and the removal of phone-home."
  src/coga/resources/__init__.py: "Updates references to the new homes and the removal of phone-home."
  src/coga/resources/templates/coga/bootstrap/autofix-analyze/ticket.py: "The shim is replaced by the full implementation."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md: "Packaged-code ownership and the Dissolving coga_edge upgrade procedure."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: "Packaged-code ownership and the Dissolving coga_edge upgrade procedure."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: "The shim is replaced by the full implementation."
  src/coga/resources/templates/coga/bootstrap/migrate-in-progress/ticket.md: "Command-ticket definition for the one-shot migration."
  src/coga/resources/templates/coga/bootstrap/migrate-in-progress/ticket.py: "Moved from src/coga_edge/migrate_in_progress.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/migrate-recurring-state/ticket.md: "Command-ticket definition for the one-shot migration."
  src/coga/resources/templates/coga/bootstrap/migrate-recurring-state/ticket.py: "Moved from src/coga_edge/migrate_recurring_state.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/migrate-step-scripts/ticket.md: "Command-ticket definition for the one-shot migration."
  src/coga/resources/templates/coga/bootstrap/migrate-step-scripts/ticket.py: "Moved from src/coga_edge/migrate_step_scripts.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/SKILL.md: "Dream worker skill text for its run.py."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/run.py: "Moved from src/coga_edge/cleanup_orphan_markers.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: "Dream worker skill text for its run.py."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/run.py: "Moved from src/coga_edge/validate_drift.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/skills/code/merge-pr/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/skills/coga/blockers/remind/SKILL.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/skills/git/_lib/git_workflow.py: "Moved from src/coga_edge/git_workflow.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/skills/git/_lib/recurring_publication.py: "Moved from src/coga_edge/recurring_publication.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/skills/git/_lib/ticket_git.py: "Moved from src/coga_edge/ticket_git.py; now the owner's full implementation."
  src/coga/resources/templates/coga/bootstrap/skills/git/open-branch/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/skills/git/push-and-open-pr/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-publish/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-exit/run.py: "Loads the Git helpers from git/_lib via script_skill_library."
  src/coga/resources/templates/coga/bootstrap/slack/ticket.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/slack/ticket.py: "The shim is replaced by the full implementation."
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.py: "The shim is replaced by the full implementation."
  src/coga/resources/templates/coga/bootstrap/workflows/code/agent-merge.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/workflows/code/design-then-implement.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-review.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/workflows/code/with-self-review.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/workflows/docs/with-review.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/bootstrap/workflows/phone-home/run.md: "Removed with phone-home."
  src/coga/resources/templates/coga/coga.toml: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/recurring/blackboard-size/ticket.py: "The shim is replaced by the full implementation."
  src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md: "Points readers at the new homes and drops phone-home and coga_edge."
  src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.py: "The shim is replaced by the full implementation."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Phase 1/5 run each worker skill's run.py, resolved local-first."
  src/coga/resources/templates/coga/recurring/phone-home/operations.md: "Removed with phone-home."
  src/coga/resources/templates/coga/recurring/phone-home/ticket.md: "Removed with phone-home."
  src/coga/resources/templates/coga/recurring/phone-home/ticket.py: "Removed with phone-home."
  src/coga/resources/templates/coga/recurring/trim-log/operations.md: "Age-only retention, and the packaged-script install command."
  src/coga/resources/templates/coga/recurring/trim-log/ticket.md: "Age-only retention, and the packaged-script install command."
  src/coga/resources/templates/coga/recurring/trim-log/ticket.py: "The shim is replaced by the full implementation."
  src/coga/task_env.py: "Adds invocation_path for migration --path arguments."
  src/coga_edge/__init__.py: "Removed with the coga_edge package."
  src/coga_edge/authoring.py: "Removed with the coga_edge package."
  src/coga_edge/blackboard_size.py: "Removed with the coga_edge package."
  src/coga_edge/blocker_reminders.py: "Removed with the coga_edge package."
  src/coga_edge/megalaunch.py: "Removed with the coga_edge package."
  src/coga_edge/phone_home.py: "Removed with the coga_edge package."
  src/coga_edge/slack.py: "Removed with the coga_edge package."
  src/coga_edge/trim_log.py: "Removed with the coga_edge package."
  tests/conftest.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/fixtures/authoring_cancellation.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/fixtures/edge-migration/README.md: "Legacy shim and Dream baselines for the upgrade-procedure tests."
  tests/fixtures/edge-migration/blocker-reminders-edge.py: "Legacy shim and Dream baselines for the upgrade-procedure tests."
  tests/fixtures/edge-migration/dream-edge.md: "Legacy shim and Dream baselines for the upgrade-procedure tests."
  tests/fixtures/edge-migration/phone-home-old.py: "Removed with phone-home."
  tests/fixtures/edge-migration/ticket-edge.py: "Legacy shim and Dream baselines for the upgrade-procedure tests."
  tests/fixtures/edge-migration/ticket-exit-edge.py: "Legacy shim and Dream baselines for the upgrade-procedure tests."
  tests/fixtures/seeded-repo/coga/recurring/trim-log/operations.md: "Seeded trim-log copy reconciled to the packaged definition."
  tests/fixtures/seeded-repo/coga/recurring/trim-log/ticket.md: "Seeded trim-log copy reconciled to the packaged definition."
  tests/fixtures/seeded-repo/coga/recurring/trim-log/ticket.py: "Seeded trim-log copy reconciled to the packaged definition."
  tests/packaged_code.py: "Test-only loader for packaged scripts as packaged.<name>."
  tests/required_package_resources.txt: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_authoring.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_blackboard_size.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_blocker_reminders.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_commands.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_config.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_dream_skill_scripts.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_dream_validate_drift.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_dream_worker_templates.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_edge_distribution.py: "Placement guards, wheel upgrade, and the executed dissolve procedure."
  tests/test_init.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_launch_script.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_log_retention.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_megalaunch.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_migrate_in_progress.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_migrate_recurring_state.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_migrate_step_scripts.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_notification_messages.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_packaging.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_recurring_enter_exit.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_recurring_scripts.py: "Period copy, fork, upgrade, and failure behavior of packaged recurring scripts."
  tests/test_recurring_shims.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_recurring_state.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_runner.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_smoke.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_step_scripts.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_suite_temproot.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_telemetry.py: "Removed with phone-home."
  tests/test_ticket.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_ticket_enter_exit.py: "Retargeted to the packaged scripts; phone-home cases removed."
  tests/test_trim_log.py: "Retargeted to the packaged scripts; phone-home cases removed."
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Independent review is the workflow's next step (peer-review).
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: d920012b5d9c1e1b70c9a1db57199ae47ae01c76
    base: c5b0fef084c68adac1169e9608fabdc0143e1329
    detail: 3116 passed, 27 skipped (Linux, Python 3.12).
  - command: .venv/bin/coga validate
    status: passed
    head: d920012b5d9c1e1b70c9a1db57199ae47ae01c76
    base: c5b0fef084c68adac1169e9608fabdc0143e1329
    detail: Exit 0; only pre-existing obsolete-key, unfrozen-workflow and empty-description warnings.
```

## Blockers

- [x] [2026-12-04 12:53] [agent:claude] id=20261204T125313 Implementation needs owner answers first: the evaluator's 7 must-fix items and Open Questions 1-5 were not resolved at review-design. Proposed answers are on the blackboard under '## Implement: blocked on owner decisions'. Owner calls: (OQ5) land this before simplify/1-simplify-recurring-around-copied-run-tickets; (2) trim-log compares only live phone-home periods' bytes; (3) migrations require a configured user via coga launch, --path relative to invocation cwd. Reply 'ok' to accept all, or amend per item.
  resolved: [2026-12-07 10:36] [system] Coga megalaunch automatically resolved this blocker after dependency simplify/1-simplify-recurring-around-copied-run-tickets finished.

- [x] [2026-12-07 10:37] [agent:claude] id=20261207T103705 Still need owner answers; the 2026-12-07 auto-unblock came from a dependency finishing, not a reply. Decide: (2) trim-log compares phone-home bytes only for live periods; (3) the migrations run only via coga launch with a configured user, and --path resolves against the invocation cwd; (OQ5, new) homes for the two modules added to coga_edge on main: migrate_recurring_state -> bootstrap/migrate-recurring-state, recurring_publication -> git/_lib. Details are under '## Implement: blocked on owner decisions'. Reply 'ok' to accept all, or amend by number.
  resolved: [2026-12-07 11:54] [human:nicktoper] Owner (2026-12-07): accept all proposals (OQ1-4, evaluator items 1,4-7) with these amendments. (2) Superseded: delete phone-home entirely in this ticket (template, workflow, movement_cursor, init job list, coga.toml block, docs/tests) instead of moving it; trim-log moves to recurring/trim-log/ticket.py and keeps age-only trimming without the phone-home compatibility/cursor guard (simplify/log/6 decides its fate). (3) Accepted: migrations run only via coga launch with a configured user; relative --path resolves against COGA_INVOCATION_CWD. (OQ5) Accepted: migrate_recurring_state -> bootstrap/migrate-recurring-state, recurring_publication -> git/_lib. Migrations move now; a separate follow-up ticket deletes all three migrations (and validate's pointers) after migrating every repo, possibly via a new one-time recurring task concept.
