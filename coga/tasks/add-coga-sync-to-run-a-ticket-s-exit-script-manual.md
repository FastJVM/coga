---
title: Add coga sync to run a ticket's exit script manually
status: active
owner: nicktoper
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
step: 2 (peer-review)
agent: claude
---

## Description

Owner decision (2026-11-25, while revising run-a-workflow-step-script-that-publishes-only-the): `coga sync <ticket>` is the manual publish path. It runs the ticket's workflow-declared `exit` step script (`git/ticket-exit` for `code/*`) on demand, for example after a rejected push or offline work, with the same environment the kernel gives it on a step change. It writes no lifecycle state itself. A ticket whose workflow declares no `exit` script refuses with a clear message. This reintroduces a `coga sync` name that v1/03 removed, as a thin caller of an edge script rather than kernel publication: record the amendment in `coga-dev/current-direction` and document the command in `coga/cli` and `coga/git`. Depends on run-a-workflow-step-script-that-publishes-only-the landing the `exit` script contract.

## Context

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
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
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
      steps:
        - name: open-branch
          run: git/open-branch               # Local-first skill directory containing run.py.
          assignee: agent
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (open-branch)                    # One-based position plus name; CLI removes this on completion.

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

branch: coga/add-coga-sync-to-run-a-ticket-s-exit-script-manu
base: main
remote: origin


## Implement notes

- `coga sync` is a built-in (`src/coga/commands/sync.py`, registered in `cli._LAZY_COMMANDS` and `aliases.BUILTIN_COMMANDS`). It calls the new `step_scripts.run_exit_script(after_transition=False)`; `run_exit_after_transition` now delegates to it, so both paths share the failure-record handling.
- Decision: sync records a failure and clears it on success, same as a step change (the workflows contract says "a successful `exit` clears the failure"). This makes it the recovery path for `step-exit-failed`. Failure message omits "The transition was written locally".
- Decision: sync ignores status (a done ticket whose final publish was rejected still needs it) and accepts a draft's string workflow ref (`workflow.step_script` loads it).
- Compat note: `sync` is now a built-in, so a repo `[aliases] sync = ...` becomes a built-in collision.
- Next (peer-review): independent review of the diff dbd0705ed.

## PR

```yaml
title: Add coga sync to run a ticket's exit script manually
author: claude
author_evidence: Implement step session ran Claude (Opus 5.5) under coga launch def0d994.
head: dbd0705ed9e1d34827ad1e606a50372615969f40
base: ab5a82dfe019a3abe6857de3e6969ed44318660c
depth: skim
rationale: >-
  Bounded new command that reuses the existing exit-script runner; no change to
  lifecycle writes. Read the description for the failure-record decision.
implementation: >-
  New built-in `coga sync <ticket>` resolves the ticket, refuses (exit 2) when its
  workflow names no `exit` script, and otherwise runs it via the new
  step_scripts.run_exit_script, returning the script's exit code. Success clears
  the step-exit-failed record; failure writes it.
deviations: None.
limitations: >-
  A repo alias named `sync` now collides with the built-in. No Windows/macOS run
  (release-only per coga-dev/testing).
files:
  src/coga/commands/sync.py: The new command.
  src/coga/step_scripts.py: Extract run_exit_script with an after_transition flag for the failure message.
  src/coga/cli.py: Register the lazy `sync` command.
  src/coga/aliases.py: Add `sync` to BUILTIN_COMMANDS.
  tests/test_step_scripts.py: Cover sync running exit without a lifecycle write, failure record set/clear, refusal without exit, unknown task.
  tests/test_ticket_enter_exit.py: End-to-end sync republishing after a rejected publish with real git/ticket-exit.
  docs/contexts/coga-dev/current-direction/SKILL.md: Record the 2026-11-25 owner amendment reintroducing `coga sync`.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: Index the command.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: Document the manual publish path.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: Name sync as the exit-failure recovery path.
review:
  reviewer: none
  kind: none
  status: pending
  detail: Independent review is the next workflow step (peer-review).
checks:
  - command: .venv/bin/python -m pytest
    status: passed
    head: dbd0705ed9e1d34827ad1e606a50372615969f40
    base: ab5a82dfe019a3abe6857de3e6969ed44318660c
    detail: 3308 passed, 29 skipped in 185.72s (Linux).
  - command: .venv/bin/python -m coga.cli sync --help
    status: passed
    head: dbd0705ed9e1d34827ad1e606a50372615969f40
    base: ab5a82dfe019a3abe6857de3e6969ed44318660c
    detail: Help renders; `sync` listed in top-level help.
```
