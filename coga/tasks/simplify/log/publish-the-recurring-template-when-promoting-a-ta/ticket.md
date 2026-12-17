---
title: Remove promote-recurring; author recurring templates by hand
status: active
owner: nicktoper
created: 2026-12-08 15:10
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
step: 2 (peer-review)
agent: claude
---

## Description

Remove the `coga promote-recurring` command (the `bootstrap/recurring-promote`
script ticket and its `promote-recurring` alias). From now on, recurring
templates are written by hand as `coga/recurring/<name>/ticket.md` and
committed like any other repo definition.

Why now: since simplify/log/4, the session publish pushes promotion's deletion
of the source task under `coga/tasks/`, but the new template under
`coga/recurring/` is outside its scope and stays local. The remote then has the
ticket gone and no template. Fixing that would need a second publish path that
mixes session state with repo definitions. The command has never been used in
this repo (no promotion event in `coga/log/` or in any template log), so
deleting it removes the bug along with an edge script, an alias and a contract.
The owner chose removal over a fix.

Hand-written templates lose promotion's guards, so this ticket also makes
`coga validate` fail loud on the two mistakes it currently misses (see
"Validate gaps to close" below).

Done when `bootstrap/recurring-promote/` and the alias are gone, and
`coga promote-recurring x` exits non-zero with "No such command". Its tests and
package-resource entries must be removed. Every live doc that describes
promotion must point at hand-authoring instead: write the template from the
field reference in `coga/recurring/templates`, then retire or delete the
source task with the normal commands. The `coga/git` "Session publish"
consequence about the unpublished template must be removed. `coga validate` must report a template that carries
`status`, `step` or `created`, and a `coga/recurring/` directory whose name
fails `valid_template_name`, each with a test. A release note must be added.
The full test suite and `coga validate --json` must pass.

## Context

### What to delete

- `src/coga/resources/templates/coga/bootstrap/recurring-promote/`
  (`ticket.md`, `ticket.py`, `promotion.py`; ignore `__pycache__`).
- The `"promote-recurring"` entry in `src/coga/aliases.py`.
- Tests:
  - `tests/test_recurring.py`: the contiguous block from the
    `# --- coga promote-recurring: task → template authoring` banner up to the
    next banner (`# --- the serviced period …`). It includes the test that
    path-loads `promotion` and calls `promotion.promote_task`.
  - `tests/test_packaging.py`: the promote chunk is part of the embedded
    script inside `test_installed_wheel_init_and_recurring_scripts_are_isolated`
    (it runs `promote-recurring`, then forks `bootstrap/recurring-promote` via
    `resolve_bootstrap`). Cut it without breaking the script. **Move**, rather
    than drop, its assertion that a complete local fork of a command ticket
    overrides the installed one: port it to another command ticket, such as
    `bootstrap/retire`, in the same embedded script.
  - The three `recurring-promote` paths in `tests/test_packaging.py`'s
    package-resource list and in `tests/required_package_resources.txt`.
  - `tests/test_ticket_logs.py` is one promote test (it imports
    `_run_promote` from `test_recurring`). **Keep its log-retirement
    coverage**: move the assertions (history moves to
    `coga/log/retired/<ref>.log` and is never copied) onto `coga delete`,
    either in this file or by extending an existing `coga delete` test that
    doesn't assert this yet. Then delete what only covers promotion.

### Live docs to update (edited, so not attached)

- `src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md`:
  its frontmatter `description` ("author or promote") and its `## Promotion`
  section. Replace the section with a short hand-authoring path: create
  `coga/recurring/<name>/ticket.md` with the fields in `## Fields`, run
  `coga validate`, commit, then `coga delete` / `coga retire` the source task
  if there was one. Move the rules that live only in the deleted
  `recurring-promote/ticket.md` and still apply to a hand-written template:
  the body above the fence is the template; the blackboard holds only
  cross-run state; no `status` / `step` / `created`; a workflow is given by
  name, not as a frozen snapshot; don't list `coga/period-task` in
  `contexts`; drop `.state-snapshot.json` from copied attachments.
- `.../contexts/coga/recurring/SKILL.md`: the paragraph that starts
  "`coga promote-recurring` creates a template from a task", and "promotion"
  in the topic-map entry for `coga/recurring/templates`.
- `.../contexts/coga/period-task/SKILL.md`: "promotion strips it back out"
  (the creator attaches this context to every run ticket).
- `.../contexts/coga/git/SKILL.md`, "Session publish": the consequence bullet
  that starts "`coga promote-recurring` deletes the task and writes
  `coga/recurring/<name>/`… Commit the new template promptly." Remove it.
  "What it publishes" (never `recurring/`) stays as it is. Also, under
  "Logs", in the "Retired log" bullet, change "recurring cleanup and promotion"
  to drop promotion.
- `.../contexts/coga/cli/SKILL.md`: the `promote-recurring` row in the alias
  table.
- `.../contexts/coga/tickets/discovery/SKILL.md`, "Live-link warning": drop
  `coga promote-recurring` from the list of commands that warn.
- `src/coga/inbound_refs.py` module docstring: drop promote from its list of
  callers. `coga delete` and `coga retire` remain, so it keeps two consumers
  and stays in core.
- `docs/contexts/coga-dev/codebase/SKILL.md`: the two mentions (the
  `ticket.py` list and the command-ticket list).
- Release note: add `docs/release-notes/<name>.md` and link it from
  `docs/release-notes/README.md` ("upgrade notes for adopting repos, one
  file per change"). Say the command is gone and give the hand-authoring
  path. Leave `docs/release-notes/command-tickets.md` alone (it is history).
- Mentions of "promot…" in other senses stay: `coga/compose` SKILL,
  `README.md`, `bootstrap/ticket/ticket.py`, `tests/test_dream_validate_drift.py`.
- Leave the other tickets under `coga/tasks/` that mention promotion alone;
  they are history.

### Validate gaps to close (in this ticket)

The evaluator ran `coga validate --json` on a seeded-fixture copy to see what
it catches in a hand-written template (`validate._check_recurring_templates`):

- Bad cron `schedule`: caught (`invalid-recurring-schedule`).
- Unresolvable workflow: caught (`broken-workflow`).
- Leftover `status` / `step` / `created`: **not caught**.
  `ticket.REJECTED_TICKET_KEYS` only covers slug/human/assignee/watchers/skills,
  and the per-task key checks never look at templates. Add a validate issue
  for these keys on a template. Their meaning on a template is owned by
  `coga/recurring/templates` `## Fields`; update that section if it doesn't
  already say they are rejected.
- Invalid directory name: **silently skipped**. `recurring._job_names` drops
  directories that fail `recurring.valid_template_name` (for example
  `coga/recurring/bad name/`, `-dash/`) without saying anything. Make
  `coga validate` report them. Whether the sweep should also refuse is the
  implementer's call; keep it minimal and fail loud.
- An existing destination or a name clashing with a bundled job needs no check:
  by hand, a same-name local copy is a deliberate override.

Don't add a hand-authoring helper or a replacement command.

### Out of scope

- Any new authoring command or `coga create --recurring` replacement.
- Changes to session publish or recurring publication.
- Template checks beyond the two gaps above.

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
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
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

The recurring runner writes delegate on recurring run tickets. It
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

branch: coga/simplify-log-publish-the-recurring-template-when
base: main
remote: origin

## Implement handoff

Decisions (owner confirmed both in the attended session):
- `status`/`step`/`created` are rejected in `recurring.Template.load`
  (`RUN_TICKET_KEYS`), so validate reports `bad-recurring-template` and the
  sweep refuses too; no current local/bundled/fixture template carries them.
- Invalid `coga/recurring/` directory names: validate-only check
  (`invalid-recurring-name` in `validate._check_recurring_templates`); the
  sweep (`recurring._job_names`) still skips them silently.
- The new kind is classified in Dream's validate-drift `run.py` alongside the
  other recurring-template PR proposals (the every-kind classifier test
  requires it).
- Installed-wheel fork assertion ported to `bootstrap/retire` (done-ticket
  path, fork edits `ticket.py`'s "Retire: target task" line).
- `tests/test_ticket_logs.py` now covers `coga delete` via the CLI: logs go
  to `coga/log/retired/<ref>.log` (child under `<ref>/child.log`), a nested
  `notes/events.log` attachment is not treated as a log.

Known pre-existing: `coga validate --json` exits 1 on both HEAD and this
branch, only for task `idle-repo-issue` (stale frozen workflow with
`skills:`); no recurring issues. `tests/test_repl_supervisor.py::
test_terminal_ticket_backstop_waits_for_a_live_pending_command` is flaky
(failed in the full run and 1 of 3 isolated reruns; its file passes 41/41).

## PR

```yaml
title: Remove promote-recurring; author recurring templates by hand
author: claude
author_evidence: Implement session ran Claude Code (claude-opus-5-5), attended by the owner.
head: ef37d9ee8f76d5d4c44470653a161bf611aef7ad
base: 835c1142bde8d707ca9845d6d31a58c9f33406c9
depth: deep
rationale: >-
  Removes a shipped command and its contract and adds two validate checks,
  one of which also makes the sweep refuse a template; no independent review yet.
implementation: >-
  Deletes bootstrap/recurring-promote and its alias, tests and package-resource
  entries; rejects status/step/created in Template.load; reports invalid
  coga/recurring/ directory names as invalid-recurring-name; replaces the
  Promotion section with hand authoring and adds a release note.
deviations: >-
  Also edits Dream's validate-drift run.py to classify the new issue kind,
  which the classifier coverage test requires.
limitations: >-
  The sweep still skips an invalid directory name silently (validate-only, by
  owner choice). coga validate exits 1 for the pre-existing idle-repo-issue
  task, unrelated to this change. The full suite ran at the pre-rebase head
  404fbb883; the rebase only brought in coga/recurring state, so src/tests/docs
  are byte-identical, and focused suites plus validate were rerun at this head.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: Drop the two promote-recurring mentions.
  docs/release-notes/README.md: Link the new release note.
  docs/release-notes/promote-recurring-removed.md: Release note with the hand-authoring path and new validate checks.
  src/coga/aliases.py: Remove the promote-recurring alias.
  src/coga/inbound_refs.py: Docstring no longer lists promote as a caller.
  src/coga/recurring.py: Reject run-ticket keys status/step/created in Template.load.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: Remove the alias table row.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: Drop the session-publish consequence and promotion from the retired-log bullet.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md: Replace the promotion remark.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: Point at hand authoring instead of promote-recurring.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: New Authoring section, rejected keys, description.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: Drop promote from the live-link warning list.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: Deleted with the command ticket.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.md: Deleted with the command ticket.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.py: Deleted with the command ticket.
  src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py: Classify invalid-recurring-name as a recurring-template PR proposal.
  src/coga/validate.py: Report coga/recurring/ directories whose name cannot be a job.
  tests/required_package_resources.txt: Drop the recurring-promote entries.
  tests/test_packaging.py: Drop promote resources; port the installed-wheel fork assertion to bootstrap/retire.
  tests/test_recurring.py: Remove the promote-recurring test block and now-unused imports.
  tests/test_ticket_logs.py: Move log-retirement coverage onto coga delete.
  tests/test_validate.py: Tests for run-ticket keys and invalid directory names.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: No independent review in the implement step; the workflow's review step follows.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: failed
    head: 404fbb8836147d5692dc002490da7143d9a6cf0c
    base: 4c54e1a92f521c4df569526e297077cfc864743d
    detail: >-
      1 failed, 3179 passed, 27 skipped (748s). The failure is the flaky
      test_repl_supervisor backstop test, which passed in 2 of 3 isolated
      reruns; its file passes 41/41. Pre-rebase head.
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_dream_validate_drift.py tests/test_validate.py tests/test_ticket_logs.py tests/test_packaging.py tests/test_recurring.py tests/test_commands.py
    status: passed
    head: ef37d9ee8f76d5d4c44470653a161bf611aef7ad
    base: 835c1142bde8d707ca9845d6d31a58c9f33406c9
    detail: 592 passed.
  - command: .venv/bin/coga validate --json
    status: failed
    head: ef37d9ee8f76d5d4c44470653a161bf611aef7ad
    base: 835c1142bde8d707ca9845d6d31a58c9f33406c9
    detail: >-
      Exit 1 only for pre-existing task idle-repo-issue (bad-shape,
      missing-step-instructions), identical on HEAD before this change; no
      recurring issues.
  - command: .venv/bin/coga promote-recurring x
    status: passed
    head: ef37d9ee8f76d5d4c44470653a161bf611aef7ad
    base: 835c1142bde8d707ca9845d6d31a58c9f33406c9
    detail: Exit 2 with "No such command 'promote-recurring'".
```
