---
title: Say in coga git that coga tasks deliverables have no PR diff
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

branch: coga/say-in-coga-git-that-coga-tasks-deliverables-hav
base: main
remote: origin

## Implement notes

- #1298 merged 2026-12-01, so the overlap gate is cleared; the branch was
  rebased on origin/main at cd8a2a9cd.
- Checked the fact against the enter/exit scripts, and it changed.
  `git/ticket-exit` `commit_code` excludes `<coga root>/tasks/**` from the
  branch. `publish_ticket` (src/coga_edge/ticket_git.py) publishes only
  `TicketPaths.task_rel`, which is the ticket file or its task directory.
  A deliverable in the task's own directory therefore reaches the base
  through `exit`. Any other file under coga/tasks/**, such as the source
  ticket's project README coga/tasks/v1/microkernel/README.md, is no longer
  published automatically and needs its own commit on the base. The added
  sentence, after "Branch to merge" ¶1, says both.
- Source ticket refresh-the-v1-microkernel-task-readmes-after-the can now be
  retired, because the fact has landed here.


## PR

```yaml
title: Say in coga/git that coga/tasks deliverables have no PR diff
author: claude
author_evidence: Implement session ran on Claude Opus 5.5 (Claude Code).
head: ae8a6c15e27e0028f13a8c114903c1d9528db0a9
base: cd8a2a9cda6bc0510a57c26f30eb661e8290a6d9
depth: skim
rationale: >-
  One doc sentence, no code change. Read it to check the claim about which
  files `exit` publishes.
implementation: >-
  Adds a sentence to coga/git "Branch to merge". Work whose only deliverable is
  under coga/tasks/** has no PR diff. A file in the task's own directory reaches
  the base through `exit`; any other file there needs its own commit on the base.
deviations: >-
  The ticket proposed "lands through ticket-state commits". Under the enter/exit
  scripts, that holds only for files in the task's own directory, because
  publish_ticket publishes only TicketPaths.task_rel. The sentence states
  both cases.
limitations: Native Windows/macOS checks are deferred to release, and the change is docs only.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: Add the no-PR-diff sentence to Branch to merge.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Review is pending at the workflow's review step.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: ae8a6c15e27e0028f13a8c114903c1d9528db0a9
    base: cd8a2a9cda6bc0510a57c26f30eb661e8290a6d9
    detail: 3303 passed, 29 skipped in 183.78s.
```
