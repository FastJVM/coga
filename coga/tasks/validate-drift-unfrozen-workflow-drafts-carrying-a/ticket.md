---
title: 'validate-drift: unfrozen-workflow — stop warning on unlaunched tickets'
status: active
owner: nicktoper
created: 2026-12-07 13:29
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: implement
    assignee: agent
    requires: branch
    contexts:
    - coga/steps/code/implement
  - name: peer-review
    assignee: other-agent
    contexts:
    - coga/steps/code/peer-review
  - name: push-and-open-pr
    run: git/push-and-open-pr
    assignee: agent
    requires: pr
  - name: review
    assignee: owner
    contexts:
    - coga/steps/code/address-pr-comments
step: 2 (peer-review)
agent: claude
---

## Description

validate-drift: unfrozen-workflow

`coga validate` emits a `unfrozen-workflow` warning ("workflow '<name>' is not a frozen dict — likely a hand-authored ticket awaiting first launch") for every ticket whose `workflow:` is a bare workflow-name string. That is the documented, normal shape of an unlaunched ticket: authoring writes the name and `coga launch` freezes the snapshot on first launch. So the warning fires on every ordinary not-yet-launched ticket (10 on 2026-12-11), and the recurring Dream validate-drift phase files human-needed tickets about it each period — this ticket was one of them.

Delete the `unfrozen-workflow` warning. Keep the useful checks on a string ref: the named workflow must resolve (`broken-workflow`, error, including the workflow-group case) and its steps' context/skill refs must resolve.

Done when: `coga validate --json` reports no `unfrozen-workflow` issues on this repo; a string-workflow ticket still gets `broken-workflow` for an unresolvable name and the step-ref errors; the Dream validate-drift classifier no longer names the kind; tests cover the new behavior (invert `test_unfrozen_workflow_string_does_not_crash` and update its docstring, which still says "surface them as a warning"); and `python -m pytest` passes.

## Context

### Why delete rather than narrow

The only genuinely wrong bare-string case is a ticket that has a `step:` (already launched) but no frozen snapshot. `validate` already reports that as `unresolvable-operator` (error) — see `tests/test_validate.py::test_validate_reports_an_underivable_operator`. A status-based narrowing has nothing left to catch, and the old "skip `status: draft`" option is moot: `draft` is no longer a valid status (valid: `active`, `blocked`, `done`, `canceled`).

### Code pointers

- `validate._check_refs`, the `elif isinstance(wf, str)` branch: drop the `Issue(kind="unfrozen-workflow", ...)` append; keep the `load_workflow` → `broken-workflow` path and `_check_workflow_step_refs`.
- `tests/test_validate.py`: `test_unfrozen_workflow_string_does_not_crash` asserts the warning exists — invert it (no crash, no `unfrozen-workflow`). `test_unfrozen_workflow_group_name_is_a_broken_workflow` and `test_validate_checks_unfrozen_step_attachments` must keep passing.
- `src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py`: remove `"unfrozen-workflow"` from the human-needed classification set (the set that also holds `invalid-status`, `missing-main-agent`, …). `tests/test_dream_validate_drift.py` does not mention the kind, so no classifier test needs changing.
- Grep `src/`, `tests/`, and `docs/contexts/` plus packaged contexts under `src/coga/resources/templates/coga/bootstrap/contexts/` for `unfrozen-workflow` and fix any doc that describes the warning, in the same PR (AGENTS.md: update the owning topic with the behavior).

### Related tickets

`validate-drift-unfrozen-workflow-canceled-tickets` targets the canceled-ticket subset of the same warning. Once this merges its members vanish; note that on its blackboard or tell the owner it can be canceled. Do not edit it from this ticket's steps.

### Out of scope

Retiring the canceled tickets; changing how launch freezes workflows; refreshing the stale field guide comment below (it predates the current template and still mentions `draft`/`paused`).

### Verification

Follow `coga-dev/testing` (`docs/contexts/coga-dev/testing/SKILL.md`, cited not attached; "Verification tiers and receipts") for the Linux receipt. Run `python -m pytest` and `coga validate --json`.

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

branch: coga/validate-drift-unfrozen-workflow-drafts-carrying
base: main
remote: origin

## Implement handoff

- Deleted the `unfrozen-workflow` warning in `validate._check_refs`. A string ref still runs `load_workflow` (which reports `broken-workflow`, including for a group name) and `_check_workflow_step_refs`.
- Removed the kind from the Dream validate-drift human-needed set.
- No doc under `docs/contexts/` or the packaged contexts names the kind (grepped), so no topic change is needed.
- `coga validate --json` on this repo now reports `obsolete-key` 55, `empty-description` 3, `large-blackboard` 2, and no `unfrozen-workflow`.
- Related: `validate-drift-unfrozen-workflow-canceled-tickets` becomes moot once this merges. Tell the owner it can be canceled; per this ticket, it was not edited here.
- Env note: the system `python` lacks `tomlkit`, so checks ran with the repo `.venv/bin/python`.

## PR

```yaml
title: Drop the unfrozen-workflow validate warning
author: claude
author_evidence: Implement session ran on Claude Opus 5.5 (claude-opus-5-5).
head: d8c720a9aa565bea8a9ac577858034e8e3b80355
base: 0ec6cc595467b43820a1ba737e52ba3f62adaa9c
depth: skim
rationale: >-
  Small deletion of one warning plus its classifier entry. The checks that
  matter for string refs (broken-workflow, step refs) are unchanged and still
  covered. No independent review yet.
implementation: >-
  Removes the unfrozen-workflow Issue from validate._check_refs and from the
  Dream validate-drift human-needed set. It inverts
  test_unfrozen_workflow_string_does_not_crash and drops a now-vacuous assertion.
deviations: >-
  The inverted test asserts no workflow/context-kind or error issues rather
  than an empty list, because the fixture ticket also draws an unrelated
  empty-description warning.
limitations: "Linux only; native checks are release-only per coga-dev/testing."
files:
  src/coga/validate.py: "Delete the unfrozen-workflow warning on string workflow refs."
  src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py: "Drop the kind from the human-needed classification set."
  tests/test_validate.py: "Invert the string-ref test and drop the vacuous unfrozen-workflow assertion."
review:
  reviewer: none
  kind: none
  status: not-run
  detail: "Implement step; the review step follows."
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: d8c720a9aa565bea8a9ac577858034e8e3b80355
    base: 0ec6cc595467b43820a1ba737e52ba3f62adaa9c
    detail: "3138 passed, 27 skipped (Linux)."
  - command: .venv/bin/coga validate --json
    status: passed
    head: d8c720a9aa565bea8a9ac577858034e8e3b80355
    base: 0ec6cc595467b43820a1ba737e52ba3f62adaa9c
    detail: "Exit 0; no unfrozen-workflow issues (obsolete-key 55, empty-description 3, large-blackboard 2)."
```
