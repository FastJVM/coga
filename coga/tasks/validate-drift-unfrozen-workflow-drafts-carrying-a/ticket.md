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
step: 4 (review)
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

## Dev

pr: https://github.com/FastJVM/coga/pull/1354
branch: coga/validate-drift-unfrozen-workflow-drafts-carrying
base: main
remote: origin
reviewed: e153a580215813ed561ac641a1df151615e3b63b

## Peer review handoff

- Rebased onto `origin/main` and merged the previously published implementation commit to preserve branch history. The merge and the rebased commit have identical trees.
- The packaged `coga/workflows` topic already describes name resolution and validation of step refs before first launch.
- The owner can cancel `validate-drift-unfrozen-workflow-canceled-tickets` once this merges.

## PR

```yaml
title: Drop the unfrozen-workflow validate warning
author: claude
author_evidence: "Implement session ran on Claude Opus 5.5 (claude-opus-5-5)."
head: e153a580215813ed561ac641a1df151615e3b63b
base: 70c620413a5d4fcd2b66755cc348536d61c5bbe9
depth: merge
rationale: >-
  Independent review verified the warning removal, workflow lookup and step
  validation. The full Linux suite and repo-wide validation passed.
implementation: >-
  Removes the unfrozen-workflow Issue from validate._check_refs and from the
  Dream validate-drift human-needed set. It inverts
  test_unfrozen_workflow_string_does_not_crash and drops a now-vacuous assertion.
deviations: >-
  None. The regression test allows the fixture's unrelated empty-description
  warning and checks the workflow diagnostics and error severity explicitly.
limitations: "Verified on Linux with Python 3.12.12. Native Windows and macOS verification is deferred to release."
files:
  src/coga/validate.py: "Delete the unfrozen-workflow warning on string workflow refs."
  src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py: "Drop the kind from the human-needed classification set."
  tests/test_validate.py: "Invert the string-ref test and drop the vacuous unfrozen-workflow assertion."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: e153a580215813ed561ac641a1df151615e3b63b
  base: 70c620413a5d4fcd2b66755cc348536d61c5bbe9
  detail: >-
    Codex (GPT-6) reviewed the complete three-file diff independently of the
    Claude implementation session. Traced string workflow resolution, checked
    the errors for workflow groups, step attachments and stepped tickets, and
    verified a nonexistent name on a scratch ticket returned broken-workflow.
    Checked the packaged Dream classifier and the workflow topic. No findings.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: e153a580215813ed561ac641a1df151615e3b63b
    base: 70c620413a5d4fcd2b66755cc348536d61c5bbe9
    detail: "3138 passed, 27 skipped, 0 failed in 269.14s on Pop!_OS 24.04 LTS, Python 3.12.12."
  - command: PYTHONPATH=$PWD/src .venv/bin/coga validate --json
    status: passed
    head: e153a580215813ed561ac641a1df151615e3b63b
    base: 70c620413a5d4fcd2b66755cc348536d61c5bbe9
    detail: "Exit 0 in 0.49s on Pop!_OS 24.04 LTS, Python 3.12.12. Zero errors or unfrozen-workflow issues. Warnings comprised 55 obsolete-key, 3 empty-description and 2 large-blackboard."
```
