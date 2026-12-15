---
title: Add coga sync to run a ticket's exit script manually
status: done
owner: nicktoper
created: 2026-11-25 22:33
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

pr: https://github.com/FastJVM/coga/pull/1310
branch: coga/add-coga-sync-to-run-a-ticket-s-exit-script-manu
base: main
remote: origin
reviewed: 8e31847f7eb24fcd44147713a77c2682bbfe951d

## Implement notes

- `coga sync` is a built-in (`src/coga/commands/sync.py`, registered in `cli._LAZY_COMMANDS` and `aliases.BUILTIN_COMMANDS`). It calls the new `step_scripts.run_exit_script(after_transition=False)`; `run_exit_after_transition` now delegates to it, so both paths share the failure-record handling.
- Decision: sync records a failure and clears it on success, same as a step change (the workflows contract says "a successful `exit` clears the failure"). This makes it the recovery path for `step-exit-failed`. Failure message omits "The transition was written locally".
- Decision: sync ignores status (a done ticket whose final publish was rejected still needs it) and accepts a draft's string workflow ref (`workflow.step_script` loads it).
- Compat note: `sync` is now a built-in, so a repo `[aliases] sync = ...` becomes a built-in collision.

## Review notes

- Rebased onto `origin/main` with `git/ticket-enter`. Git range-diff confirmed Claude's implementation patch stayed identical.
- Reviewed dispatch, frozen and draft workflow resolution, the shared hook environment, and recovery after a rejected push. Updated exit-failure diagnostics to point to `coga sync` and documented the kernel recovery gate and reserved alias name.
- Exercised `python -m coga.cli sync` in a disposable fixture on Linux with Python 3.12.12. A done ticket ran its hook, propagated exit 7, then cleared the failure on exit 0. A legacy frozen workflow without `exit` returned 2. Ticket and audit bytes matched throughout, and the hook received no inherited supervisor identity or declared secret.
- The only Python 3.11 suite failure reproduced on the recorded base. A direct `pathlib` probe showed that Python 3.11.15 omits the broken `SKILL.md` symlink from `rglob("SKILL.md")`, while 3.12.12 includes it.

## PR

```yaml
title: Add coga sync to run a ticket's exit script manually
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the command in launch def0d994. Codex added
  the recovery diagnostics and documentation during peer review.
head: 8e31847f7eb24fcd44147713a77c2682bbfe951d
base: 04ddc8a3ddb39a1db07efbcc02ed6e75d8cdea62
depth: deep
rationale: >-
  Recovery after a rejected push passed against a real Git remote. The
  Python 3.11 full suite has one configuration failure reproduced on the base.
implementation: >-
  `coga sync <ticket>` runs the workflow's exit script through the same
  isolated runner as a step change and returns its exit code. It refuses
  with exit 2 when the workflow declares no exit script. Success clears the
  failure record. Failed exits and launches blocked by that record suggest
  the manual retry command.
deviations: "None."
limitations: >-
  A repo alias named `sync` must be renamed or removed. Native Windows and
  macOS verification is deferred to release.
files:
  src/coga/commands/sync.py: "Resolve the ticket and run its workflow exit script on demand."
  src/coga/step_scripts.py: "Share the lifecycle exit runner with sync and show the retry command in recovery diagnostics."
  src/coga/cli.py: "Register the lazy sync command."
  src/coga/aliases.py: "Reserve the built-in command name."
  tests/test_step_scripts.py: "Cover sync dispatch, failure record updates, refusals, and recovery diagnostics."
  tests/test_ticket_enter_exit.py: "Exercise a retry after a rejected push using the packaged exit script and a bare remote."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Record the 2026-11-25 owner amendment restoring coga sync."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Explain how sync reaches the kernel exit runner while the launch recovery gate is active."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Index the command and explain the alias collision."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Document manual publication."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Document sync as the exit-failure recovery path."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 8e31847f7eb24fcd44147713a77c2682bbfe951d
  base: 04ddc8a3ddb39a1db07efbcc02ed6e75d8cdea62
  detail: >-
    Codex manually reviewed the full diff in peer-review launch 0ba9078a,
    traced dispatch through the shared exit runner, and exercised refusal and
    recovery paths. The review session was independent of Claude's implementation
    session. Codex reviewed its own diagnostic and documentation amendments on
    the resulting head. No unresolved findings in the change.
checks:
  - command: TERM=dumb TMPDIR=/tmp/coga-sync-peer-review.LMiKwg/py312 PYTHONPATH=$PWD/src .venv/bin/python -m pytest
    status: passed
    head: 8e31847f7eb24fcd44147713a77c2682bbfe951d
    base: 04ddc8a3ddb39a1db07efbcc02ed6e75d8cdea62
    detail: "Pop!_OS 24.04 LTS (Linux), Python 3.12.12. 3308 passed, 29 skipped in 199.92s."
  - command: TERM=dumb TMPDIR=/tmp/coga-sync-peer-review.LMiKwg PYTHONPATH=$PWD/src .venv/peer-review.wT1qVC/venv/bin/python -m pytest
    status: failed
    head: 8e31847f7eb24fcd44147713a77c2682bbfe951d
    base: 04ddc8a3ddb39a1db07efbcc02ed6e75d8cdea62
    detail: >-
      Pop!_OS 24.04 LTS (Linux), Python 3.11.15. 3307 passed, 29 skipped, 1 failed
      in 199.20s. The unchanged test_layout_context_artifact_symlink_rejected
      also failed in 0.40s when run in isolation from an export of the recorded base.
  - command: TERM=dumb TMPDIR=/tmp/coga-sync-peer-review.LMiKwg/config PYTHONPATH=$PWD/src .venv/peer-review.wT1qVC/venv/bin/python -m pytest -q tests/test_step_scripts.py tests/test_ticket_enter_exit.py tests/test_aliases.py
    status: passed
    head: 8e31847f7eb24fcd44147713a77c2682bbfe951d
    base: 04ddc8a3ddb39a1db07efbcc02ed6e75d8cdea62
    detail: "Pop!_OS 24.04 LTS (Linux), Python 3.11.15. 89 passed in 14.31s."
  - command: TERM=dumb TMPDIR=/tmp/coga-sync-peer-review.LMiKwg PYTHONPATH=$PWD/src .venv/peer-review.wT1qVC/venv/bin/python -m coga.cli sync --help
    status: passed
    head: 8e31847f7eb24fcd44147713a77c2682bbfe951d
    base: 04ddc8a3ddb39a1db07efbcc02ed6e75d8cdea62
    detail: "Pop!_OS 24.04 LTS (Linux), Python 3.11.15. Help rendered with the ticket argument and failure-record behavior."
  - command: TERM=dumb TMPDIR=/tmp/coga-sync-peer-review.LMiKwg PYTHONPATH=$PWD/src .venv/peer-review.wT1qVC/venv/bin/python -m coga.cli validate --task add-coga-sync-to-run-a-ticket-s-exit-script-manual --json
    status: passed
    head: 8e31847f7eb24fcd44147713a77c2682bbfe951d
    base: 04ddc8a3ddb39a1db07efbcc02ed6e75d8cdea62
    detail: "Pop!_OS 24.04 LTS (Linux), Python 3.11.15. One valid ticket and zero issues."
```
