---
title: 5 Rethink ticket statuses
status: done
owner: nicktoper
created: 2026-12-04 12:06
contexts:
- coga-dev/principles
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
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
agent: claude
---

## Description

Shrink the ticket status set to `active`, `blocked`, `done` and `canceled`,
removing `draft` and `paused`. Then "ready to run" is the default. "Not ready
yet" is simply a ticket that cannot be launched (no workflow, or an empty
`## Description`), which launch detects. "Waiting on a human" is `blocked`
with a recorded reason. Whether a ticket can run is checked when it is
launched, not stored as a status.

Today expressing these takes status juggling: `draft` means both "still being
written" and "written but not started", so complete tickets filed from a chat
session stayed `draft` and a bare megalaunch skipped them; `coga block`
refuses a `draft`, so parking an undesigned ticket took `mark active` then
`block`; there is no way back to `draft`; and `paused` and `blocked` overlap
("not running, needs someone") while megalaunch, recurring and reminders each
special-case both.

The activation concept goes with `draft` (owner: "no need to activate").
What `coga.mark.prepare_active` does today either moves to launch time
(freezing a bare `workflow:` ref, seeding `step: 1`, defaulting `agent:`,
checking the operator and required extension fields) or is dropped (the
pre-launch blackboard-synthesis gate; owner decision 2026-12-08).

Migrating existing tickets is `simplify/11-migrate-draft-and-paused-tickets-to-the-new-sta`,
not this ticket.

### Acceptance criteria

Statuses and creation
- [ ] `coga.lifecycle.VALID_STATUSES` is exactly `{active, blocked, done, canceled}`;
  `STATUS_DISPLAY_ORDER` drops `draft`/`paused`; `MAIN_AGENT_REQUIRED_STATUSES`
  is removed (see main-agent rule below).
- [ ] `coga create` (with or without `--workflow`) writes `status: active`
  and logs `created (status=active)`. `create_task` no longer reads a
  configured default; its `status` parameter defaults to `"active"`.
- [ ] The `default_status` config key is removed. A `coga.toml` that still
  sets it fails `load_config` with a dedicated `ConfigError` telling the
  operator to delete the line (same style as the `[slack]` removal), not the
  generic unknown-key message. The packaged `coga.toml` template no longer
  carries it. This repo's `coga.toml` line is deleted in the same PR with the
  owner's approval (agents do not edit `coga.toml` unasked).
- [ ] `coga create --workflow X` writes `agent:` (the configured default when
  none is given) because it seeds `step:`; a workflow-less create leaves
  `agent:` absent.

Validation
- [ ] An `active` ticket with `workflow: null` validates with no error (the
  `active-no-workflow` issue is gone). An `active` ticket with a bare-string
  `workflow:` and no `step:` validates with no error.
- [ ] `missing-main-agent` fires only for a non-terminal ticket that has a
  `step:` and no `agent:`. A stepless `active` ticket without `agent:` is valid.
- [ ] `status: draft` or `status: paused` is an `invalid-status` error whose
  message names the migration in
  `simplify/11-migrate-draft-and-paused-tickets-to-the-new-sta` (the same
  pattern as the existing `in_progress` hint).
- [ ] The `unsynthesized-draft-blackboard` issue is gone, along with its
  `coga_edge.validate_drift` handling.
- [ ] `empty-description` stays a warning (a fresh `coga create` produces it).

No activation
- [ ] `coga mark active` and `coga mark paused` no longer exist.
  `coga mark done` and `coga mark canceled` are unchanged.
- [ ] `coga.mark.prepare_active`, `mark_active`, `mark_paused`,
  `BlackboardNeedsSynthesis` and `format_blackboard_synthesis_refusal` are
  gone. No caller anywhere sets `status: active` as an "activation" step,
  except `coga unblock` and megalaunch's dependency drain, which release a
  `blocked` ticket.
- [ ] The pre-launch blackboard-synthesis gate is removed everywhere: no
  launch, megalaunch, unblock or validate path refuses because of authoring
  notes on the blackboard. `blackboard.prelaunch_blackboard_synthesis_reason*`
  and `PRELAUNCH_AUTHORING_HEADINGS` / `PRELAUNCH_SYNTHESIS_TEXT_CHARS` are
  deleted if nothing else uses them.

Launch-time readiness
- [ ] `coga launch <active ticket>` with `workflow: null` exits non-zero
  before any status write, log line, enter script or agent spawn, with a
  message naming the fix (set `workflow:` or run `coga ticket <id>`).
- [ ] `coga launch` on an `active` ticket whose `## Description` is empty
  refuses the same way (fix: write the description or run `coga ticket <id>`).
- [ ] `coga launch` on an `active` ticket with a bare-string `workflow:` and
  no `step:` freezes the workflow, seeds `step: 1 (<name>)`, fills `agent:`
  when absent, and writes that once, before the agent spawns (or the first
  `ticket.py` phase runs), with one log line such as
  `prepared for launch (workflow frozen, step 1)`. A launch where nothing
  needed preparing writes nothing extra.
- [ ] A refused preparation (unknown workflow, unresolvable operator, empty
  required extension field, unavailable main agent) leaves the ticket bytes
  untouched, as today's prepare/commit split guarantees.
- [ ] Bootstrap targets are unaffected (they have no status, workflow or
  description requirement).

Paused removal
- [ ] No code path in `src/` reads or writes `paused`:
  `bump.REWINDABLE_STATUSES == {"active"}` and the paused-rewind guard in
  `commands/bump.py` is gone; `launch._harness_stop_reason`, the
  `launch_script` stop reasons, `coga_edge.blocker_reminders`,
  `recurring_runner._run_delegated_task` and megalaunch drop their `paused`
  branches; the stale `mark_paused` watchdog docstring goes with it.
- [ ] `coga block` still accepts `active` and `blocked` tickets; its refusal
  message no longer mentions `draft`.

Megalaunch
- [ ] A bare sweep silently skips an `active` ticket with no workflow or an
  empty description (no result row, like drafts today; owner decision
  2026-12-08). It still prepares and runs an `active` ticket that has a
  bare-string workflow and no step.
- [ ] An explicit `--pick` of such a ticket reports `skipped-unlaunchable`
  with the reason in the check phase, before any launch.
- [ ] The `--pick` prepare stage (`_confirm_author_drafts` / `_author_draft`)
  triggers on picked tickets with no workflow or an empty description instead
  of `status == "draft"`, and its prompt no longer says "draft".

Recurring, notifications, docs
- [ ] `recurring_runner._run_delegated_task` requires `active`; its
  `activate_if_needed` parameter and the `launch.py` caller argument are gone.
- [ ] `coga_edge.recurring_publication` creates its recovery ticket without
  `status="draft"` (it becomes `active`; the recorded exit failure already
  stops launch).
- [ ] Notification docstrings and the `coga/notifications` topics stop
  listing `draft`/`paused` churn.
- [ ] The `coga/lifecycle`, `coga/megalaunch`, `coga/tickets` and
  `coga/blackboard` topics, the ticket template guide
  (`src/coga/resources/ticket.md`), the `bootstrap/ticket` skill, the
  `coga/ticket/finalize` skill, the packaged `coga.toml` comments and the
  `coga init` quick reference describe the new model. `grep -rnw
  "draft\|paused" src/` hits only unrelated uses (e.g. drafting text, the
  `draft-for-human` workflow name), each confirmed by the implementer.
- [ ] Tests and the seeded fixtures (`tests/fixtures/seeded-repo/`) use only
  the four statuses; `python -m pytest` passes and `coga validate --json` on
  the seeded repo is clean.

### Proposed shape

1. **Vocabulary** (`src/coga/lifecycle.py`): shrink `VALID_STATUSES`,
   `STATUS_DISPLAY_ORDER`; delete `MAIN_AGENT_REQUIRED_STATUSES`.
   `CANCELABLE_STATUSES` stays as `VALID - TERMINAL`.

2. **Launch readiness replaces activation.** Move the reusable part of
   `coga.mark.prepare_active` into one pure function, e.g.
   `prepare_launch(cfg, ref, ticket) -> bool` (returns whether it changed
   anything), in a small core module such as `src/coga/readiness.py` (≥3
   consumers: launch, megalaunch, unblock, recurring; shared infra under the
   microkernel rule). It:
   - refuses `done`/`canceled` (existing `CancellationError`-style error);
   - raises `WorkflowMissing` when `_has_workflow` is false;
   - raises a new `DescriptionMissing` when `## Description` is empty — reuse
     the predicate `validate.py` uses for `empty-description`
     (`_extract_section(above, "Description")` plus `uncomposed_body_message`),
     extracted into a shared helper so validate and launch agree;
   - runs `_freeze_workflow_ref`, `_select_main_agent`,
     `_assert_operator_resolves` and `_missing_required_extensions` exactly as
     today;
   - never touches `status:`.
   Export `LAUNCH_PREP_ERRORS` (successor of `PREPARE_ACTIVE_ERRORS`, minus
   `BlackboardNeedsSynthesis`, plus `DescriptionMissing`). `coga.mark` keeps
   only `mark_done`, `mark_canceled`, `mark_blocked`.

3. **`coga launch`** (`src/coga/launch.py`):
   - Replace every `status in {"draft", "paused"}` test with "needs
     preparation": a `TaskRef` ticket that is `active` and either has no
     `step:` or a bare-string `workflow:`. Rename `_prepare_auto_activate` /
     `_commit_auto_activate` / `_auto_activate` /
     `_prospective_activation_identity` accordingly; the commit writes the
     prepared ticket and logs only when `prepare_launch` reported a change.
   - Run the readiness refusals (no workflow, empty description) for every
     `active` TaskRef launch in `_classify_target`, after the terminal and
     blocked checks and before `_prospective_*` routing, so they fail before
     any enter script, secret resolution or log write. The blocked-resume path
     keeps its current behavior.
   - `_classify_target`'s bare-ref `load_workflow` check becomes
     `status not in TERMINAL_STATUSES`.
   - `_harness_stop_reason` drops the `paused` branch.
   - The `_run_delegated_task(..., activate_if_needed=True)` argument goes.

4. **`launch_script.script_entry_point`**: its `step is None and status in
   {"draft","paused"}` branch becomes `step is None and status == "active"`
   (same "first step of the unfrozen workflow" logic). Drop the two `paused`
   stop-reason branches.

5. **`create`** (`src/coga/create.py`, `src/coga/commands/create.py`): default
   status `active`; `create_draft` may keep its name or become
   `create_stub` (implementer's call; update `coga_edge.authoring`'s caller and
   the `created (draft)` echo). `_select_main_agent` fills `agent:` when a
   workflow is given (keyed on "step seeded", not status).

6. **`config`** (`src/coga/config.py`): drop `Config.default_status`, the
   `default_status` read in `load_config` and its entry in
   `_ALLOWED_SHARED_SECTIONS`; add a dedicated removed-key `ConfigError`
   before `_reject_unknown_sections`. Update the packaged
   `src/coga/resources/templates/coga/coga.toml` and this repo's `coga.toml`.

7. **`validate`** (`src/coga/validate.py`): `_LIVE_WORKFLOW_STATUSES =
   {"active", "blocked"}`; delete the `active-no-workflow` branch in
   `_check_workflow_shape`; delete the `unsynthesized-draft-blackboard` check;
   key `_check_main_agent`'s requirement on `ticket.step` being present and
   status non-terminal; add the draft/paused migration hint to
   `invalid-status`. Remove the matching kind in
   `coga_edge/validate_drift.py`.

8. **`bump`** (`src/coga/bump.py`, `src/coga/commands/bump.py`):
   `REWINDABLE_STATUSES = {"active"}`, rewrite its docstring; delete the
   paused-rewind guard; update the `resolve_operator` comment about stepless
   drafts (a stepless non-terminal ticket still sits with its owner).

9. **`mark`** (`src/coga/commands/mark.py`, `src/coga/mark.py`): remove the
   `active` and `paused` subcommands and their helpers/exceptions.

10. **`coga unblock`** (`src/coga/resources/templates/coga/bootstrap/unblock/ticket.py`,
    `_apply_unblock`): call `prepare_launch` then set `status: active`
    explicitly; drop `BlackboardNeedsSynthesis` from its error mapping; add
    `DescriptionMissing`.

11. **Recurring**: `recurring_runner._run_delegated_task` requires `active`
    and calls `assert_task_valid` only (no `mark_active` in `start_period`);
    remove `PREPARE_ACTIVE_ERRORS` from its except tuples or swap in
    `LAUNCH_PREP_ERRORS` where preparation still runs. Docstring in
    `recurring.py` about direct launches of draft/paused periods.
    `coga_edge.blocker_reminders`: scan `blocked` only; `next_command` is
    always `coga unblock`.

12. **Megalaunch** (`src/coga_edge/megalaunch.py`, or its new location if
    `simplify/2` moved it):
    - `_candidate_result`: before the step gate, a ticket with no workflow or
      an empty description returns `skipped-unlaunchable` with the reason
      when `explicit`, and a new silent-skip signal (e.g. `None` plus a
      caller check, or a sentinel) in the sweep so `_run_sweep` drops it
      without a result row. Replace the `status == "draft"` /
      `{"draft","paused","blocked"} and not step` shortcuts with "needs
      preparation".
    - `_launch_chain`: `prior in {"draft","paused"}` → needs preparation;
      `mark_active` → write the prepared ticket and log
      (`prepared for launch via coga megalaunch`), keeping today's ordering
      (after `prepare_agent_launch`, or before the script phase).
    - `_run_selection`: check-phase `needs_activation` covers `blocked` and
      needs-preparation tickets; prepare stage trigger as in the criteria.
    - `_activation_refusal` → rename; drop the `BlackboardNeedsSynthesis`
      branch, add `DescriptionMissing`, drop `prior` from the no-workflow text.
    - `_activate_for_launch` (dependency drain) sets `active` explicitly as
      it releases a blocked ticket.
    - Update module and function docstrings that describe drafts/paused.

13. **Authoring** (`src/coga_edge/authoring.py`,
    `validate_authored_task`): the workflow-less gate applies to any ticket
    the interview just created (`created=True`) rather than to `status ==
    "draft"`.

14. **Docs and templates**, in the same PR: the topics and skills listed in
    the criteria, plus any other hit of `grep -rn "draft\|paused" src/coga/resources/`
    that refers to the status (launch, script-tickets, git, workflows,
    first-task, notifications, prompt-composition, pr-publication, secrets,
    edge-code-upgrades, recurring templates). The coga-dev topics that
    mention the statuses (`codebase`, `codebase/gotchas`, `testing`,
    `internals/*`, `current-direction`, `microkernel`) are updated where they
    state the old model.

15. **Tests and fixtures**: rewrite tests that exercise draft/paused
    activation as launch-readiness tests; flip the seeded fixtures
    (`blackboard-state-cleanup`, `recurring/watchdog-example`,
    `auto/triage-inbound-email`) to a valid status.
    `tests/fixtures/edge-migration/dream-old.md` is migration input; leave it
    unless its test needs otherwise.

Suggested order: 1, 6, 2, 7, 5, 3–4, 8–11, 12–13, 15, 14.

### Out of scope

- Migrating existing tickets in any repo (ticket 11). This PR must not
  rewrite tickets under `coga/tasks/` other than to keep its own tests green.
- Moving `coga_edge` code into tickets (`simplify/2`).
- Showing launch readiness in `coga status` or the megalaunch picker (e.g.
  a "no workflow" badge). Worth a follow-up ticket if stubs get confusing.
- A `coga workflow set` command (none exists today; freezing stays at create
  and launch, plus the existing in-place freeze in `coga bump`).
- Replacing the blackboard-synthesis gate with a warning or another check.
- Renaming `blocked`.

## Context

### Code map (verified 2026-12-08 against `main` at 3c9e1d1ca)

- `src/coga/lifecycle.py` defines `VALID_STATUSES`, `TERMINAL_STATUSES`,
  `MAIN_AGENT_REQUIRED_STATUSES`, `CANCELABLE_STATUSES`,
  `STATUS_DISPLAY_ORDER`.
- `src/coga/mark.py`: `prepare_active()` is the pure prepare half used by
  `coga launch` (`launch._prepare_auto_activate`), megalaunch
  (`_prepare_for_launch`), `coga unblock` (`_apply_unblock`) and indirectly
  `recurring_runner` (via `mark_active`). Its helpers `_has_workflow`,
  `_freeze_workflow_ref`, `_select_main_agent`, `_assert_operator_resolves`,
  `_missing_required_extensions` are what moves; `_refuse_unsynthesized_draft_blackboard`
  is what is dropped. `PREPARE_ACTIVE_ERRORS` is imported by `launch`,
  `recurring_runner` and `coga_edge.megalaunch`.
- `src/coga/launch.py`: `_LaunchRun._classify_target` (terminal refusal,
  blocked resume, `_prospective_activation_identity` routing),
  `_run_initial_script` (script tickets auto-activate before
  `run_script_chain`), `_prepare_agent_ticket` / `_prepare_agent` (agent
  path: prepare, then `_commit_auto_activate` after `prepare_agent_launch`
  succeeds), `_harness_stop_reason`. The prepare/commit split exists so a
  refused publication or agent preflight never leaves a written
  activation; keep that split for the preparation write.
- `src/coga/launch_script.py`, `script_entry_point()`: resolves the first
  step of an unfrozen workflow for stepless draft/paused tickets, so a
  `ticket.py` step script can be found before preparation.
- `src/coga/create.py`, `create_task()`: `status = status or
  cfg.default_status`; seeds `step` and resolves step-1's operator when a
  workflow is given and status is non-terminal; `_select_main_agent` keys
  on `MAIN_AGENT_REQUIRED_STATUSES`. `create_draft()` is the
  `coga create` / `coga ticket` entry. `recurring.py` (period creation) and
  `coga_edge.recurring_publication` pass `status` explicitly.
- `src/coga/config.py`: `load_config` reads `default_status`;
  `_ALLOWED_SHARED_SECTIONS` lists it; `_reject_unknown_sections` would
  reject it once delisted, so the dedicated error must run first.
- `src/coga/validate.py`: `_check_workflow_shape` (the `active-no-workflow`
  branch and `missing-step`), `_check_main_agent`, the
  `unsynthesized-draft-blackboard` and `empty-description` checks in the
  per-task pass, `_LIVE_WORKFLOW_STATUSES`, the `invalid-status` message.
- `src/coga/bump.py`: `REWINDABLE_STATUSES`, `rewind_status_error`,
  `resolve_operator` (stepless non-terminal → owner).
  `src/coga/commands/bump.py`: forward bump requires `active`, freezes a
  bare ref in place, and has the paused-rewind guard.
- `src/coga/commands/block.py`: block allowed from `{"active", "blocked"}`.
- `src/coga/recurring_runner.py`, `_run_delegated_task()`:
  `activate_if_needed` and `start_period` call `mark_active` for
  draft/paused periods. Periods are created `active` by
  `recurring.py` (`create_task(..., status="active")`), so in practice
  that branch only serves legacy tickets.
- `src/coga_edge/megalaunch.py`: `_run_sweep` (only `active`/`blocked`),
  `_run_selection` (prepare / check / launch phases), `_candidate_result`,
  `_launch_chain`, `_activation_refusal`, `_prepare_for_launch`,
  `_activate_for_launch`, `_confirm_author_drafts`, `_is_draft`,
  `_author_draft`, `launchable_candidates`.
- `src/coga_edge/blocker_reminders.py`: `scan_blocker_reminders` also scans
  `paused` `recurring/` runs; `BlockerReminder.next_command` special-cases
  them.
- `src/coga_edge/authoring.py`, `validate_authored_task()`: gates a
  workflow-less `draft` after the `coga ticket` interview.
- `src/coga/blackboard.py`: `prelaunch_blackboard_synthesis_reason_text`,
  `prelaunch_blackboard_synthesis_reason`, `PRELAUNCH_AUTHORING_HEADINGS`,
  `PRELAUNCH_SYNTHESIS_TEXT_CHARS`; consumers are `mark.py` and
  `validate.py` (and `validate_drift` reads the issue kind).

### Topics and guides to edit (cited, not attached)

These are left off `contexts:` because this ticket rewrites them.

- `coga/lifecycle`: `src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md`
  — status table, writers, blocking and resume, dependencies.
- `coga/megalaunch`: `.../contexts/coga/megalaunch/SKILL.md` — "Bare sweep"
  and "Explicit selection", including the `--pick` prepare stage.
- `coga/tickets`: `.../contexts/coga/tickets/SKILL.md` (and
  `tickets/authoring/SKILL.md`) — freezing a workflow ref and filling
  `agent:` at activation.
- `coga/blackboard`: `.../contexts/coga/blackboard/SKILL.md` — the
  pre-launch authoring-notes gate (now removed).
- Ticket template guide: `src/coga/resources/ticket.md` (status values,
  "A minimal draft", "activation supplies the default", "A workflow must be
  selected before activation").
- `bootstrap/ticket` skill:
  `src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md`.

### Owner decisions (2026-12-08)

- Keep the name `blocked`; it absorbs the human hold formerly spelled `paused`.
- No activation command of any kind.
- Drop the pre-launch blackboard-synthesis gate rather than re-key it.
- `default_status` removal is a loud `ConfigError`; the PR deletes the line
  from this repo's `coga.toml` with owner approval.
- A bare megalaunch sweep skips unlaunchable `active` stubs silently; only an
  explicit pick reports `skipped-unlaunchable`.
- Accepted: a ticket with a description and a workflow is runnable without
  review; "don't run this yet" for a designed ticket means `coga block`.

### Coordination

- `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code` (active) moves
  `coga_edge` code, including megalaunch and migrations, into tickets. Edit
  whichever location the code is in when implementing.
- `simplify/9-delete-the-one-shot-migrations-after-migrating-e` deletes
  migrations once every repo has run them.
- `simplify/11-migrate-draft-and-paused-tickets-to-the-new-sta` holds the
  ticket migration (draft → active; paused → blocked with a reason). Until it
  runs, this repo's own `draft`/`paused` tickets fail `invalid-status`; land
  11 right after this ticket.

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

## Design notes (2026-12-08)

- Spec written in `## Description` / `## Context`. Three choices were put to
  the owner in-session and recorded under "Owner decisions": drop the
  blackboard-synthesis gate, loud `ConfigError` for `default_status`, silent
  sweep skip for stubs.
- Main-agent invariant re-keyed from status to "has a `step:`": `create
  --workflow` and launch preparation both fill `agent:`, so the
  main → peer → main rotation stays stable without activation.

## Resolutions (owner, 2026-12-09, implement session)

These supersede the open questions and answer the evaluator's must-fix list.

- **Ticket 11 / #5:** owner chose to activate 11 with the pre-5 CLI. Done
  this session (`coga mark active simplify/11-…` → active, frozen
  `code/with-review`, step 1, agent). The agent backfill for drafts with a
  step and no agent is recorded as an obligation on 11's blackboard.
- **Unblock of a stub (#4b):** `coga unblock` resolves the asks and sets
  `active` *without* preparation; readiness is checked at launch. A bad
  workflow ref surfaces at launch, not at unblock.
- **Adopted defaults, unchallenged by the owner:**
  - #1/#6: every launch (direct, megalaunch both modes, delegated recurring
    before enter, #3) runs a read-only readiness check, which covers required
    extension fields and the composed `## Description` (an uncomposed section
    still counts as empty). Persist only when preparation changed something.
  - #2: the owner-handoff gate is applied to the prospective (prepared)
    ticket; agent preflight still runs before any write.
  - #4a: preparing a blocked megalaunch pick keeps `blocked` and its asks.
  - #7: whatever seeds `step:` also fills `agent:`, including `coga bump`
    freezing a bare ref.
  - #8: removal checks exclude diagnostics, rejection tests and migration
    inputs; seeded fixture `coga.toml` loses `default_status` too.
  - Q2: the description refusal applies to script tickets too. Q3: new core
    module `src/coga/readiness.py`.

## Evaluator review

The four-status change fits one PR and the frozen `code/design-then-implement` workflow. The required sections compose under Description and Context. The owner should resolve the following before implementation.

### Must fix

1. **Check required fields even when the workflow is already frozen.** In `src/coga/create.py`, `create_task` freezes the workflow, seeds the step, and can seed a required extension with an empty string. `validate._check_frontmatter_schema` permits that value. A described ticket from `coga create --workflow X` therefore bypasses the proposed “needs preparation” predicate and can run with a missing required value. Specify a read-only readiness check on each launch, including megalaunch, and use the change flag only to decide whether to persist preparation. Cover this create-to-launch path with a refusal, followed by a successful retry after filling the field.
2. **Route the first script from the prepared step.** In `src/coga/launch.py`, `_LaunchRun._run_initial_script` calls `_refuse_human_handoff_launch` on the original ticket. `bump.resolve_operator` returns its owner when it has no step. A bare workflow whose first step runs an agent-owned script would therefore refuse an ordinary launch before reaching preparation. Apply the handoff gate to the prospective ticket, then preserve the preflight-before-write order. Test an agent-owned first script seeing the persisted step and agent, and an owner-held first step still requiring the usual handoff.
3. **Cover delegated recurring launches.** `_LaunchRun._prepare_target` dispatches a frozen delegate before `_classify_target`. In `src/coga/recurring_runner.py`, `_run_delegated_task` calls the period’s enter script before `start_period`, where `assert_task_valid` permits an empty description. Put the period readiness check before enter on both direct and scheduled dispatch, or specify an explicit exception. Extend `tests/test_recurring.py::test_delegated_period_runs_its_step_scripts_around_the_delegate` with an empty-description case. Check the period’s event log, enter, and delegate spawn.
4. **Preserve blocked picks and define how an undesigned ticket is unblocked.** In `src/coga_edge/megalaunch.py`, `_run_selection` checks open asks, prepares a copy, then calls `_candidate_result(..., blockers=[])`. Once preparation preserves status, that second check rejects every still-blocked pick as ask-less. Test that a described, agent-held pick with a real ask reaches its resolution session and stays blocked until answered. Separately, the proposed `bootstrap/unblock/ticket.py::_apply_unblock` rejects an answer to a newly blockable workflow-less stub. Decide whether answering releases it to active for further authoring or requires the operator to finish authoring first. Give the block → answer → launch sequence an expected status and ask state in either case.
5. **Give ticket 11 a runnable starting point and a migration contract for existing steps.** Ticket 11 is a stepless draft, and its Context says to launch it only after this change lands. `_LaunchRun._prepare_target` rejects invalid statuses before preparation. One route within scope is for the owner to activate and publish ticket 11 using the old CLI before merging 5, then run it afterward. Record the chosen handoff. A read-only count in this checkout also found ten unparked drafts with a step and no main agent. Changing only their status as ticket 11 describes would leave all ten invalid and outside launch’s proposed defaulting path. Assign the agent backfill to 11 and require a fixture for that shape.
6. **Use the composed description to decide readiness.** `validate._check_one_task` suppresses `empty-description` when it reports `uncomposed-section`. An empty Description followed by prose under `## What broke` therefore passes the proposed reuse of the warning predicate. Share the section extraction, keep the validator’s relocation diagnostic, and require direct launch and both megalaunch modes to treat that ticket as missing a description. The existing validator behavior is pinned by `tests/test_validate.py::test_uncomposed_sections_replace_empty_description`.
7. **Specify the first owner bump without a recorded agent.** A hand-authored, stepless ticket can now be valid with a bare workflow and no agent. `src/coga/commands/bump.py::bump` freezes the workflow and seeds step one, then resolves the next operator without selecting a main agent. When the first step is owner-held and the next is agent-held, ordinary launch hands off to the owner and the owner’s bump can fail. Decide whether bump persists the default with the advance or gives the owner another supported action. Extend `tests/test_commands.py::test_bump_freezes_bare_string_workflow_then_advances`, whose fixture already supplies an agent.
8. **Make the removal checks satisfiable.** The required legacy-status diagnostic and its negative tests must recognize both removed spellings. Limit the source search and four-status fixture rule to operational uses, with explicit exceptions for diagnostics, rejection tests, and historical migration inputs. Include `tests/fixtures/seeded-repo/coga/coga.toml` in the config removal alongside `coga/coga.toml` and the package template. All three currently set `default_status`.

### Optional recommendations

- For authoring, carry the named target’s `created` flag through `src/coga_edge/authoring.py::_run_authoring_session` to `finalize_authored`. Its snapshot already includes a just-scaffolded named ticket. Use the snapshot difference for additional tickets created during an interview. Test both alongside editing an existing stub.
- Keep the shared readiness helper in core. Direct launch, unblock, and megalaunch are independent consumers under the microkernel rule. The packaged recurring templates checked here all have a Description.

Five existing test cases passed across description validation, required extensions, delegated enter ordering, and owner handoffs. Read-only probes also confirmed stepless owner routing and the blocked pick’s second-check refusal. These checks establish current behavior for the proposed regression cases.

## PR

```yaml
title: Shrink ticket statuses to active, blocked, done and canceled
author: claude
author_evidence: "Claude (Opus 5.5) implemented the change and delegated tests and documentation within its session.\
  \ Codex independently reviewed that implementation and authored the review corrections."
head: d2b8f571d660e2238a330f75b0f46627d58c6e6f
base: 330b1485d52e04cbe6f77d757b09e55abe3f9c23
depth: deep
rationale: "Review the lifecycle and launch changes closely. The four-status model affects every adopting repository,\
  \ and existing tickets and configuration require migration. The Linux suite, targeted regressions and seeded validation\
  \ passed on the reviewed commit."
implementation: "New tickets start active. Launch checks the composed description, workflow, required fields and\
  \ routing before preparing a bare workflow and seeding its first step and main agent. Megalaunch silently skips\
  \ stubs on a sweep and explains them on a pick. A blocked pick with a runnable first step retains its ask, and\
  \ an owner-held first step consumes no launch budget. Unblock accepts an answer when the workflow reference has\
  \ become stale."
deviations: "Unblock releases a ticket without preparing it. The repository configuration change was owner-approved.\
  \ Existing Dream and onboarding tickets with a description and a workflow become candidates for a bare sweep.\
  \ Ticket 11 was activated with the old CLI to carry the migration."
limitations: "Existing draft and paused tickets require simplify/11. The migration hint names that ticket pending\
  \ its implementation. The reviewer verified launch routing with controlled agent sessions. Native Windows and\
  \ macOS verification is deferred to release."
files:
  README.md: "Wording follows the four-status model."
  coga/coga.toml: "Remove the `default_status` setting."
  docs/README.md: "Wording follows the four-status model."
  docs/contexts/coga-dev/codebase/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  docs/contexts/coga-dev/internals/agent-config/SKILL.md: "Dev topic follows the readiness code layout and four\
    \ statuses."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  docs/contexts/coga-dev/internals/blackboard-io/SKILL.md: "Dev topic follows the readiness code layout and four\
    \ statuses."
  docs/contexts/coga-dev/internals/notifications/SKILL.md: "Dev topic follows the readiness code layout and four\
    \ statuses."
  docs/contexts/coga-dev/internals/spool-merge/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  docs/contexts/coga-dev/packaging/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  docs/contexts/coga-dev/testing/SKILL.md: "Dev topic follows the readiness code layout and four statuses."
  src/coga/authoring.py: "Comment and docstring wording for the four-status model."
  src/coga/blackboard.py: "Remove the pre-launch blackboard synthesis helpers."
  src/coga/bump.py: "Only `active` rewinds; operator wording for the new model."
  src/coga/commands/bump.py: "Freezing a bare ref also fills `agent:`; drop the paused-rewind guard."
  src/coga/commands/create.py: "Use `create_stub` and report `created (active)`."
  src/coga/commands/init.py: "Quick reference describes create/launch without activation."
  src/coga/commands/mark.py: "Remove the `mark active` and `mark paused` subcommands."
  src/coga/compose.py: "Use the shared Markdown comment and section parsers."
  src/coga/config.py: "Remove `default_status`; a leftover line raises a dedicated error."
  src/coga/create.py: "Default the status argument to active while preserving explicit None callers. Record the\
    \ main agent when creation seeds a step."
  src/coga/launch.py: "Refuse unlaunchable tickets before any effect; prepare in memory and write once after preflights\
    \ with one audit line."
  src/coga/launch_script.py: "Stepless active tickets get prepared; paused stop reasons removed."
  src/coga/lifecycle.py: "Four statuses; removed-status migration hints for draft and paused."
  src/coga/logfile.py: "Comment and docstring wording for the four-status model."
  src/coga/mark.py: "Drop activation and pause writers; keep blocked/done/canceled."
  src/coga/notification/__init__.py: "Comment and docstring wording for the four-status model."
  src/coga/readiness.py: "New core module: launch readiness checks and in-memory preparation shared by launch, recurring\
    \ and megalaunch."
  src/coga/recurring.py: "Comment and docstring wording for the four-status model."
  src/coga/recurring_autofix.py: "Comment and docstring wording for the four-status model."
  src/coga/recurring_runner.py: "Recurring periods and delegated runs use launch readiness before enter scripts\
    \ and write preparation once."
  src/coga/resources/prompt-attended.md: "Shipped doc or template follows the four-status model and links coga/lifecycle."
  src/coga/resources/prompt-ticket.md: "Shipped doc or template follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: "Shipped doc or template\
    \ follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Shipped doc or template follows the four-status\
    \ model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Shipped doc or template follows the\
    \ four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Owner topic: four statuses and\
    \ the new Launch readiness section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Shipped doc or template\
    \ follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: "Shipped doc or template\
    \ follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Shipped doc or template\
    \ follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md: "Shipped\
    \ doc or template follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/secrets/SKILL.md: "Shipped doc or template follows the\
    \ four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "Shipped doc or template follows the\
    \ four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: "Shipped doc or template\
    \ follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: "Use the prepared ticket for admission and execution.\
    \ Preserve blocked asks and count actual launch attempts when a bare workflow has an owner-held first step."
  src/coga/resources/templates/coga/bootstrap/retire/ticket.py: "Shipped doc or template follows the four-status\
    \ model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md: "Shipped doc\
    \ or template follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/scan-protocol/SKILL.md: "Shipped doc or\
    \ template follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: "Shipped doc\
    \ or template follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/run.py: "Drop removed\
    \ validator kinds; ticket wording."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/coga/blockers/remind/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/coga/calendar-reminder/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/coga/ticket/finalize/SKILL.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/direct/body/SKILL.md: "Shipped doc or template follows the\
    \ four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/skills/git/_lib/recurring_publication.py: "Shipped doc or template\
    \ follows the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.md: "Shipped doc or template follows the four-status\
    \ model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.py: "Create stubs; require a workflow only on a ticket\
    \ the session created."
  src/coga/resources/templates/coga/bootstrap/unblock/ticket.md: "Explain answering an ask on a ticket whose workflow\
    \ definition is missing."
  src/coga/resources/templates/coga/bootstrap/unblock/ticket.py: "Record blocker answers and release the ticket\
    \ in one write. Defer a missing workflow definition to launch."
  src/coga/resources/templates/coga/bootstrap/workflows/blocker-reminders/run.md: "Shipped doc or template follows\
    \ the four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/workflows/build/onboarding.md: "Shipped doc or template follows the\
    \ four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/bootstrap/workflows/direct/body.md: "Shipped doc or template follows the four-status\
    \ model and links coga/lifecycle."
  src/coga/resources/templates/coga/coga.toml: "Remove the `default_status` setting."
  src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md: "Shipped doc or template follows the\
    \ four-status model and links coga/lifecycle."
  src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.py: "Remind blocked tickets only."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Shipped doc or template follows the four-status\
    \ model and links coga/lifecycle."
  src/coga/resources/templates/coga/tasks/coga-build/ticket.md: "Shipped doc or template follows the four-status\
    \ model and links coga/lifecycle."
  src/coga/resources/ticket.md: "Shipped doc or template follows the four-status model and links coga/lifecycle."
  src/coga/taskfile.py: "Share section extraction and fence-aware HTML comment filtering with composition, validation\
    \ and readiness."
  src/coga/ticket.py: "Comment and docstring wording for the four-status model."
  src/coga/validate.py: "draft/paused become invalid-status with a hint; drop draft blackboard and active-no-workflow\
    \ checks; key missing-main-agent on step."
  src/coga/views.py: "Comment and docstring wording for the four-status model."
  src/coga/workflow.py: "Comment and docstring wording for the four-status model."
  tests/conftest.py: "Fixtures and assertions follow the four-status model."
  tests/fixtures/seeded-repo/coga/coga.toml: "Seeded fixture uses the four statuses."
  tests/fixtures/seeded-repo/coga/recurring/watchdog-example/ticket.md: "Document how to answer the seeded blocked\
    \ run."
  tests/fixtures/seeded-repo/coga/skills/direct/body/SKILL.md: "Describe how to launch the fixture workflow."
  tests/fixtures/seeded-repo/coga/tasks/auto/triage-inbound-email/ticket.md: "Use active and a frozen step-script\
    \ workflow so the live grouped fixture validates cleanly."
  tests/fixtures/seeded-repo/coga/tasks/blackboard-state-cleanup/ticket.md: "Seeded fixture uses the four statuses."
  tests/fixtures/seeded-repo/coga/tasks/recurring/watchdog-example/ticket.md: "Seeded fixture uses the four statuses."
  tests/fixtures/seeded-repo/coga/workflows/direct/body.md: "Describe the one-step fixture workflow without the\
    \ retired statuses."
  tests/test_authoring.py: "Workflow required only for a newly created ticket."
  tests/test_blackboard.py: "Pre-launch synthesis tests removed."
  tests/test_blackboard_size.py: "Fixtures and assertions follow the four-status model."
  tests/test_blocker_reminders.py: "Fixtures and assertions follow the four-status model."
  tests/test_bootstrap_ticket_skill_template.py: "Fixtures and assertions follow the four-status model."
  tests/test_cli.py: "Fixtures and assertions follow the four-status model."
  tests/test_commands.py: "Bump freezing fills agent; unblock releases a stub; paused cases removed."
  tests/test_compose.py: "Fixtures and assertions follow the four-status model."
  tests/test_config.py: "default_status raises its dedicated error."
  tests/test_create.py: "New tickets are active; agent only when a step is seeded."
  tests/test_done_marker_emission.py: "Fixtures and assertions follow the four-status model."
  tests/test_dream_skill_scripts.py: "Fixtures and assertions follow the four-status model."
  tests/test_dream_validate_drift.py: "Fixtures and assertions follow the four-status model."
  tests/test_dream_worker_templates.py: "Fixtures and assertions follow the four-status model."
  tests/test_init.py: "Fixtures and assertions follow the four-status model."
  tests/test_launch.py: "Readiness refusals before any effect, prepared write and log line, no-op launches write\
    \ nothing."
  tests/test_launch_auto.py: "Fixtures and assertions follow the four-status model."
  tests/test_launch_restart.py: "Fixtures and assertions follow the four-status model."
  tests/test_launch_script.py: "Stepless script ticket is prepared before its first step; fixtures carry descriptions."
  tests/test_layout_contexts.py: "Fixtures and assertions follow the four-status model."
  tests/test_log_retention.py: "Fixtures and assertions follow the four-status model."
  tests/test_logfile.py: "Fixtures and assertions follow the four-status model."
  tests/test_mark.py: "Activation and pause tests removed; mark active/paused are gone."
  tests/test_megalaunch.py: "Stub sweep skip, skipped-unlaunchable picks, blocked pick keeps its ask, preparation\
    \ replaces activation."
  tests/test_migrate.py: "Fixtures and assertions follow the four-status model."
  tests/test_notification.py: "Fixtures and assertions follow the four-status model."
  tests/test_notification_messages.py: "Fixtures and assertions follow the four-status model."
  tests/test_open_pr.py: "Fixtures and assertions follow the four-status model."
  tests/test_owner.py: "Fixtures and assertions follow the four-status model."
  tests/test_packaging.py: "Fixtures and assertions follow the four-status model."
  tests/test_period_state.py: "Fixtures and assertions follow the four-status model."
  tests/test_readiness.py: "New tests for readiness refusals and preparation."
  tests/test_recurring.py: "Delegated period refuses an empty description before enter; paused cases become blocked."
  tests/test_recurring_activity.py: "Fixtures and assertions follow the four-status model."
  tests/test_recurring_autofix.py: "Fixtures and assertions follow the four-status model."
  tests/test_recurring_enter_exit.py: "Fixtures and assertions follow the four-status model."
  tests/test_retire.py: "Fixtures and assertions follow the four-status model."
  tests/test_runner.py: "Fixtures and assertions follow the four-status model."
  tests/test_secret.py: "Fixtures and assertions follow the four-status model."
  tests/test_service_order.py: "Fixtures and assertions follow the four-status model."
  tests/test_session_exit.py: "Fixtures and assertions follow the four-status model."
  tests/test_smoke.py: "Fixtures and assertions follow the four-status model."
  tests/test_status.py: "Fixtures and assertions follow the four-status model."
  tests/test_step_scripts.py: "Fixtures and assertions follow the four-status model."
  tests/test_tasks.py: "Fixtures and assertions follow the four-status model."
  tests/test_ticket.py: "Fixtures and assertions follow the four-status model."
  tests/test_ticket_enter_exit.py: "Fixtures and assertions follow the four-status model."
  tests/test_ticket_logs.py: "Fixtures and assertions follow the four-status model."
  tests/test_upstream_coga.py: "Fixtures and assertions follow the four-status model."
  tests/test_validate.py: "Removed-status hints, stubs valid, missing-main-agent keyed on step."
  tests/test_views.py: "Fixtures and assertions follow the four-status model."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: d2b8f571d660e2238a330f75b0f46627d58c6e6f
  base: 330b1485d52e04cbe6f77d757b09e55abe3f9c23
  detail: "Codex reviewed the full diff against the recorded base, traced creation, validation, direct launch, recurring\
    \ delegates, megalaunch, authoring and unblock, and reproduced five failures. The owner approved the corrections.\
    \ Codex authored and verified those corrections in this review session. The final tree matches the verified\
    \ pre-rebase tree. No unresolved review findings."
checks:
- command: .venv/bin/python -m pytest -q -p no:cacheprovider
  status: passed
  head: d2b8f571d660e2238a330f75b0f46627d58c6e6f
  base: 330b1485d52e04cbe6f77d757b09e55abe3f9c23
  detail: "Linux, Python 3.12.12: 3150 passed, 27 skipped. Full suite on the final committed tree. An earlier run\
    \ overlapped branch reconciliation and was discarded."
- command: d=$(mktemp -d "$TMPDIR/seed-final-XXXXXX") && cp -r tests/fixtures/seeded-repo "$d/seeded" && cd "$d/seeded/coga"
    && env -u SLACK_WEBHOOK_URL /home/n/Code/coga/.venv/bin/coga validate --json
  status: passed
  head: d2b8f571d660e2238a330f75b0f46627d58c6e6f
  base: 330b1485d52e04cbe6f77d757b09e55abe3f9c23
  detail: "Exit 0, five valid tickets, zero issues, zero fixes. No live repository tickets were migrated."
- command: .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_readiness.py tests/test_create.py::test_create_minimal
    tests/test_launch.py::test_launch_refuses_an_unlaunchable_stub_before_any_effect tests/test_launch_script.py::test_stepless_script_ticket_is_prepared_then_runs_its_first_step
    tests/test_commands.py::test_unblock_releases_a_blocked_stub_without_preparing_it tests/test_megalaunch.py::test_megalaunch_selection_blocked_pick_keeps_status_and_ask
    tests/test_megalaunch.py::test_megalaunch_sweep_owner_first_bare_ref_preserves_launch_budget
  status: passed
  head: d2b8f571d660e2238a330f75b0f46627d58c6e6f
  base: 330b1485d52e04cbe6f77d757b09e55abe3f9c23
  detail: "24 passed. Covers the review regressions and first-step script preparation."
- command: PYTHONPATH="$PWD/tests" .venv/bin/python -m pytest -q -p no:cacheprovider "$TMPDIR/test_peer_launch_readiness.py"
  status: passed
  head: d2b8f571d660e2238a330f75b0f46627d58c6e6f
  base: 330b1485d52e04cbe6f77d757b09e55abe3f9c23
  detail: "Disposable reviewer probe, one passed. Created a frozen ticket via the CLI with a required field empty.\
    \ Launch refused with identical ticket and event bytes. Filling the field allowed one instrumented agent spawn\
    \ without a preparation write."
- command: git diff --check origin/main...HEAD
  status: passed
  head: d2b8f571d660e2238a330f75b0f46627d58c6e6f
  base: 330b1485d52e04cbe6f77d757b09e55abe3f9c23
  detail: "Clean. The feature diff contains no live tickets or logs."
```

## Dev

pr: https://github.com/FastJVM/coga/pull/1346
branch: coga/simplify-5-rethink-ticket-statuses
base: main
remote: origin
reviewed: d2b8f571d660e2238a330f75b0f46627d58c6e6f
