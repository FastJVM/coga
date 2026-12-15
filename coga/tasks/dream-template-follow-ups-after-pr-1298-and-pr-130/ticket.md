---
title: Dream template follow-ups after PR 1298 and PR 1302
status: done
owner: nicktoper
created: 2026-11-30 09:56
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

Filed by Dream recurring/dream 2026-W49 (run 20261130T173331Z), Phase 6. The target is src/coga/resources/templates/coga/recurring/dream/ticket.md, which open PRs https://github.com/FastJVM/coga/pull/1298 and https://github.com/FastJVM/coga/pull/1302 both edit. Neither carries the two findings below. The unpushed branch of the owner ticket fix-stale-doc-references-left-by-the-plain-git-mig (item B14) also edits this file.

1. F2 (Phase 2, ks-05, extract, source: done+checkout from let-dream-retro-handle-period-tickets-that-were-ne; PR #1294 branch still live). Under #### Untracked period tickets, record the owner's 2026-11-27 rationale for deleting untracked period tickets locally. Leaving them to the recurring scanner's prior-period fallback was rejected because the scanner deletes without Retro, which loses any ## Gotchas. Having the sweep commit period tickets was rejected because it would make every sweep a Git writer on the operator's branch.
2. F43 (Phase 3, ca-08, drift). Phase 1 says the validate-drift safe-repair pass applies only the blackboard-fence repair. coga_edge.validate_drift runs coga validate --json --fix repo-wide (validate_drift.py L68-75), and --fix also calls run_state.sweep_orphans, which deletes orphan launch tmp areas reported as orphan-tmp machine-local direct fixes (validate.py L248-258). State that scope. Also check the validate-drift skill's May change line.

Apply after #1298 and #1302 land, so this does not conflict with them.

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

pr: https://github.com/FastJVM/coga/pull/1312
branch: coga/dream-template-follow-ups-after-pr-1298-and-pr-1
base: main
remote: origin
reviewed: 89cbbc9d0d2d1a85db396ca93d82431607ce8b16

## Implement notes

- Gate: PR #1298 and #1302 both merged 2026-12-01 and are in origin/main; branch was current with base.
- F43 citations drifted: the fix call is now `coga.validate` L245-258 (`apply_safe_fixes` emits only `blackboard-fence`; `run_state.sweep_orphans` emits `orphan-tmp`). The worker builds `python -m coga.validate --json --fix` in `coga_edge.validate_drift.build_validate_command`. `MACHINE_LOCAL_FIX_KINDS` and `commit_and_push_fixes` skip committing `orphan-tmp`.
- The owner-ticket branch `fix-stale-doc-references-left-by-the-plain-git-mig` (B14) also edits the Dream template and may need a rebase.
- Claude's implementation check at `9530ec64b66a1b608489456231dbd1efcd985927` reported 3303 passed and 29 skipped with `.venv/bin/python -m pytest -q`.

## Peer-review notes

- Codex matched the local deletion rationale to the source ticket's `## Decision` and checked the default worker, validator, orphan sweep and Git publication paths.
- The branch rebased cleanly onto `origin/main`, which contains both prerequisite merges. Codex committed a wording correction covering standalone Markdown tickets, lock-held orphan cleanup and failed-deletion warnings.
- A disposable repo probe ran `.venv/bin/python -m coga_edge.validate_drift` twice. The first run repaired both ticket forms without changing their frontmatter or body and removed one orphan. The second reported no fixes.

## PR

```yaml
title: Record Dream's untracked-period rationale and the real validate-drift fix scope
author: claude
author_evidence: >-
  Implement step run by Claude Opus 5.5 under coga launch 406e8e68.
  Codex contributed a wording correction during peer review.
head: 89cbbc9d0d2d1a85db396ca93d82431607ce8b16
base: 60e2e3c2b89b6381db8208f7a51cb0991c4651ec
depth: skim
rationale: >-
  Two prompt-template updates document an owner decision and the live
  validator's repair scope. Independent source review and the full Linux
  suite passed. The owner branch also edits the Dream template.
implementation: >-
  The Dream template's Untracked period tickets section now records the
  owner's 2026-11-27 reasons for the local deletion route (F2). Phase 1 and
  the validate-drift skill describe the repo-wide
  `coga validate --json --fix` pass (F43). It repairs missing blackboard
  fences in both ticket forms and deletes orphan launch tmp areas.
  Successful deletions are machine-local `orphan-tmp` fixes excluded from
  commits. Failed deletions produce warnings.
deviations: >-
  Ticket line citations (validate_drift.py L68-75, validate.py L248-258) had
  drifted; the current code was used instead.
limitations: >-
  The unpushed B14 owner branch also edits the Dream template and may need a
  rebase over this change. Linux review used Python 3.12.12.
  Native Windows and macOS checks are deferred to release.
files:
  src/coga/resources/templates/coga/recurring/dream/ticket.md: >-
    F2 rationale under Untracked period tickets; F43 Phase 1 repair scope.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: >-
    F43 May change, Idempotency and safe-repair text include orphan-tmp.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 89cbbc9d0d2d1a85db396ca93d82431607ce8b16
  base: 60e2e3c2b89b6381db8208f7a51cb0991c4651ec
  detail: >-
    Codex reviewed the complete diff in a separate session from Claude's
    implementation. Checked the owner decision, the worker entry point,
    validator repairs for both ticket forms, orphan sweep failure reporting
    and filtering of machine-local fixes from Git publication. Codex made a
    follow-up wording correction, then reviewed the resulting diff, exercised
    the default worker and its rerun in a disposable repo, and ran the full
    Linux suite. No unresolved findings.
checks:
  - command: >-
      TERM=dumb TMPDIR=/tmp/coga-dream-peer-review.uAOdw6
      PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
      --basetemp /tmp/coga-dream-peer-review.uAOdw6/pytest
    status: passed
    head: 89cbbc9d0d2d1a85db396ca93d82431607ce8b16
    base: 60e2e3c2b89b6381db8208f7a51cb0991c4651ec
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. 3303 passed, 29 skipped,
      zero failures in 201.80 seconds.
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 89cbbc9d0d2d1a85db396ca93d82431607ce8b16
    base: 60e2e3c2b89b6381db8208f7a51cb0991c4651ec
    detail: >-
      No whitespace errors in the committed diff.
```
