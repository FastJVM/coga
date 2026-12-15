---
title: Say in coga git that coga tasks deliverables have no PR diff
status: done
owner: nicktoper
created: 2026-11-30 09:55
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

Filed by Dream recurring/dream 2026-W49 (run 20261130T173331Z), Phase 2 knowledge scan shard ks-04, finding F1 (class extract, source: done+checkout).

Source ticket: refresh-the-v1-microkernel-task-readmes-after-the (done; its branch refresh-v1-microkernel-readmes-after-retro is still local, so it is retirement debt). Its only deliverable was project READMEs under coga/tasks/v1/microkernel/. The branch commit was skipped on rebase because the same change had already reached main through a task-state commit. That left the branch with no diff, and the requires: pr workflow had nothing to open.

Target: src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md, section "Branch to merge". It says implementation commits exclude coga/tasks/**, but not what follows: work whose only deliverable is a non-ticket file under coga/tasks/** lands through ticket-state commits, not a code-with-review PR. Add one sentence. First check that this still holds once the enter/exit step scripts land.

Overlap: open PR https://github.com/FastJVM/coga/pull/1298 edits coga/git and does not carry this fact. Apply after #1298 merges or is closed. The source ticket's coga retire should wait until this lands, or until the fact is copied here.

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

pr: https://github.com/FastJVM/coga/pull/1311
branch: coga/say-in-coga-git-that-coga-tasks-deliverables-hav
base: main
remote: origin
reviewed: 0e96a1147e9c4d11d646e2af9035d6ae5ed540dc

## Handoff notes

- #1298 merged in `7ee5a2f62`, clearing the overlap gate.
- `git/ticket-exit` excludes `<coga root>/tasks/**` from branch commits.
  `publish_ticket` selects the current ticket and its tracked or non-ignored
  attachments, excluding nested tickets. The review wording links to that
  attachment rule. Project files such as `coga/tasks/v1/microkernel/README.md`
  need a separate commit on the base.
- This ticket records the source finding, so
  `refresh-the-v1-microkernel-task-readmes-after-the` can be retired.
- Python 3.11.15 on Pop!_OS 24.04 reproduced the dangling-symlink test
  failure on base `115b58965ec91fed55479af15c0d52e0261019f3`.
  In an exported copy of the base, with its source and the scratch virtual
  environment on the import and command paths, `python -m pytest -q -p
  no:cacheprovider tests/test_config.py::test_layout_context_artifact_symlink_rejected`
  reported 1 failed in 0.45s. `Path.rglob("SKILL.md")` skips a dangling
  symlink under Python 3.11.15 and yields it under Python 3.12.12.

## PR

```yaml
title: Say in coga/git that coga/tasks deliverables have no PR diff
author: claude
author_evidence: >-
  Claude Opus 5.5 in Claude Code wrote the original sentence. Codex tightened
  the wording during review.
head: 0e96a1147e9c4d11d646e2af9035d6ae5ed540dc
base: 115b58965ec91fed55479af15c0d52e0261019f3
depth: deep
rationale: >-
  The diff adds one sentence and the full Python 3.12 suite passed. The
  Python 3.11 suite hit a dangling-symlink failure reproduced on the base.
implementation: >-
  Explains in coga/git "Branch to merge" why deliverables confined to
  coga/tasks/** produce no PR diff, how exit publishes the current ticket and
  attachments, and when a project file needs a separate commit on the base.
deviations: >-
  The requested routing through ticket-state commits applies to the current
  ticket and eligible attachments. Project files outside that task need a
  separate commit on the base because exit publishes state for one ticket.
limitations: >-
  Native Windows and macOS checks are deferred to release. The Python 3.11
  failure is a base issue in context discovery.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    Document how the branch workflow handles deliverables under coga/tasks/.
review:
  reviewer: codex
  kind: self
  status: passed
  head: 0e96a1147e9c4d11d646e2af9035d6ae5ed540dc
  base: 115b58965ec91fed55479af15c0d52e0261019f3
  detail: >-
    Codex independently reviewed Claude's change, then edited the sentence to
    link to the attachment selection rule. Codex checked the final diff against
    commit_code, publish_ticket, and the Git integration tests. There were no
    unresolved findings in the documentation change.
checks:
  - command: >-
      TERM=dumb PATH="$PWD/.venv/bin:$PATH" PYTHONPATH="$PWD/src"
      .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 0e96a1147e9c4d11d646e2af9035d6ae5ed540dc
    base: 115b58965ec91fed55479af15c0d52e0261019f3
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12, with TMPDIR in a disposable directory
      under /tmp. 3303 passed, 29 skipped, 0 failed in 191.71s.
  - command: >-
      TERM=dumb PATH="/tmp/coga-peer-review.ujOI6k/venv/bin:$PATH"
      PYTHONPATH="$PWD/src" /tmp/coga-peer-review.ujOI6k/venv/bin/python
      -m pytest -q -p no:cacheprovider
    status: failed
    head: 0e96a1147e9c4d11d646e2af9035d6ae5ed540dc
    base: 115b58965ec91fed55479af15c0d52e0261019f3
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.11.15, with TMPDIR in a disposable directory
      under /tmp. 3302 passed, 29 skipped, 1 failed in 191.32s.
      test_layout_context_artifact_symlink_rejected also failed against the
      base revision on the same interpreter.
```
