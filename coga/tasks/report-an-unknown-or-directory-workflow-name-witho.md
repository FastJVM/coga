---
title: Report an unknown or directory workflow name without a traceback
status: in_progress
owner: nicktoper
workflow:
  name: code/with-review
  steps:
  - name: open-branch
    skills: []
    assignee: agent
    requires: branch
    run: git/open-branch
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
step: 5 (review)
agent: claude
---

## Description

`coga create --workflow code` crashes with an uncaught `WorkflowNotFoundError` and a full Rich traceback (`create_task` in `src/coga/create.py` calls `Workflow.load(resolve_workflow_path(...))`, and `create_draft` in `src/coga/commands/create.py` does not catch it). `code` is a directory of workflows (`code/with-review`, `code/with-self-review`, `code/design-then-implement`, `code/agent-merge`), not a workflow, so this is an easy mistake to make.

Observed 2026-11-23 while creating a ticket from `coga chat`.

### Requirements

- An unknown workflow name exits non-zero with a one-line error and no traceback, from `coga create` and every other command that resolves a workflow name (check `coga ticket` and any frontmatter `workflow:` resolution at launch or validate).
- When the name is a workflow directory, the error lists the workflows inside it, for example "`code` is a workflow group; use one of: code/agent-merge, code/design-then-implement, code/with-review, code/with-self-review".
- Otherwise, suggest close matches when there are any. Resolution stays local-first, then bundled, and suggestions cover both.
- Add tests for a directory name, an unknown name, and a typo with a close match.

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

pr: https://github.com/FastJVM/coga/pull/1296
branch: coga/report-an-unknown-or-directory-workflow-name-wit-cd7b48
base: main
remote: origin
reviewed: 1b207c10ba53d513fc0760a1e5ca40e276605179


## Implementation notes

- `coga.paths.load_workflow` supplies group members or up to three close
  matches from local and bundled paths. The error escapes line breaks.
  Frozen tickets retain the existing compose fallback for a deleted definition.
- `coga ticket` creates drafts without a workflow and opens existing drafts for
  repair. Workflow resolution happens on activation, launch, or validation.
- Codex peer review found a separate Git-mode lookup in launch and megalaunch,
  a redundant validation warning, and missing coverage at recurring admission.
  Commit `1b207c10b` addresses these paths and adds regression tests. A recurring
  sweep continues other work and exits nonzero when it encountered an unknown workflow.
- The fetched recorded base `2c3dc34bf` is an ancestor of HEAD. The
  `origin/main` comparison includes the stacked Dream and Retro changes.
- The full Linux suite passed on Python 3.12. The Python 3.11 run had one
  context-symlink failure, reproduced on the recorded base. Native checks
  are deferred to release.

## PR

```yaml
title: Report unknown or group workflow names without a traceback
author: claude
author_evidence: >-
  Claude (claude-opus-5-5) wrote the implementation. Codex worked in a
  separate peer-review session and authored the follow-up commit.
head: 1b207c10ba53d513fc0760a1e5ca40e276605179
base: 9460fd8aa33f9f8a2fc2d25658ed86f909c6f27c
depth: deep
rationale: >-
  The Python 3.11 suite has a failure also present on the recorded base.
  The comparison against origin/main includes the stacked Dream and Retro
  changes.
implementation: >-
  Resolves names local-first through a shared loader. Missing names get a
  one-line error with group members or close matches when available.
  Validation flags missing workflow references in tickets and recurring
  templates. Recurring sweeps report missing workflow names and exit nonzero
  after processing the remaining due work.
deviations: >-
  No deviations from the requested behavior. Ticket authoring still opens
  drafts for repair and leaves workflow resolution to activation, launch,
  and validation.
limitations: >-
  Native Windows and macOS verification is deferred to release. Invalid
  launch paths were exercised through CLI tests. They stop before starting
  an interactive agent.
files:
  src/coga/paths.py: Add a shared loader and discover local and bundled suggestions.
  src/coga/commands/create.py: Render WorkflowError as a one-line error.
  src/coga/create.py: Resolve the workflow through load_workflow.
  src/coga/mark.py: Resolve the workflow through load_workflow.
  src/coga/commands/bump.py: Resolve the workflow through load_workflow.
  src/coga/launch.py: Refuse missing workflow names before classification.
  src/coga/launch_script.py: Resolve the workflow through load_workflow.
  src/coga/workflow.py: Use the shared loader for Git-mode resolution.
  src/coga/recurring.py: Report missing template and paused-ticket workflow names in scans.
  src/coga/recurring_runner.py: Return nonzero on unresolved workflow names.
  src/coga/validate.py: Report an unknown ticket or template workflow as broken-workflow.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: Resolve the workflow through load_workflow.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: Document the not-found diagnosis.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: Document the sweep exit code for an unresolved workflow.
  tests/test_create.py: CLI tests for a group name, an unknown name and a typo.
  tests/test_launch_auto.py: Cover group errors in draft, prompt-report, and live launches.
  tests/test_paths.py: load_workflow group, local suggestion, unknown and local-first tests.
  tests/test_recurring.py: Verify missing workflows fail named and scheduled resumes.
  tests/test_ticket_branch.py: Verify the Git-mode lookup offers a typo suggestion.
  tests/test_validate.py: Cover unresolved workflow names in drafts and recurring templates.
  src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md: Stacked base branch change (dream retro period tickets).
  src/coga/resources/templates/coga/recurring/dream/ticket.md: Stacked base branch change (dream retro period tickets).
  tests/test_dream_worker_templates.py: Stacked base branch change (dream retro period tickets).
  tests/test_retro_skill_template.py: Stacked base branch change (dream retro period tickets).
  coga/log.md: Coga-managed audit log updates.
  coga/tasks/let-dream-retro-handle-period-tickets-that-were-ne.md: Stacked base branch ticket state.
  coga/tasks/recurring/address-pr-comments/ticket.md: Coga-managed recurring state.
  coga/tasks/recurring/blocker-reminders/ticket.md: Coga-managed recurring state.
  coga/tasks/recurring/blocker-reminders/ticket.py: Coga-managed recurring state.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 1b207c10ba53d513fc0760a1e5ca40e276605179
  base: 9460fd8aa33f9f8a2fc2d25658ed86f909c6f27c
  detail: >-
    Codex manually reviewed Claude's implementation against the full recorded
    branch base 2c3dc34bf6640cef7b76dda28347558f1d21674a. Codex also authored
    and self-reviewed the follow-up and tested the combined head.
    No unresolved findings in this ticket's workflow-resolution changes.
checks:
  - command: >-
      TMPDIR=/tmp/coga-workflow-review.JLqvzC/pytest312
      UV_CACHE_DIR=/tmp/coga-workflow-review.JLqvzC/uv-cache
      PIP_CACHE_DIR=/tmp/coga-workflow-review.JLqvzC/pip-cache
      TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: 1b207c10ba53d513fc0760a1e5ca40e276605179
    base: 9460fd8aa33f9f8a2fc2d25658ed86f909c6f27c
    detail: >-
      3256 passed, 29 skipped in 187.15s on Pop!_OS 24.04 LTS, Linux,
      Python 3.12.12.
  - command: >-
      TMPDIR=/tmp/coga-workflow-review.JLqvzC/pytest311
      UV_CACHE_DIR=/tmp/coga-workflow-review.JLqvzC/uv-cache
      PIP_CACHE_DIR=/tmp/coga-workflow-review.JLqvzC/pip-cache
      TERM=dumb PYTHONPATH=$PWD/src
      /tmp/coga-workflow-review.JLqvzC/venv/bin/python -m pytest -q
    status: failed
    head: 1b207c10ba53d513fc0760a1e5ca40e276605179
    base: 9460fd8aa33f9f8a2fc2d25658ed86f909c6f27c
    detail: >-
      3255 passed, 29 skipped, 1 failed in 189.65s on Pop!_OS 24.04 LTS,
      Linux, Python 3.11.15. The only failure was
      tests/test_config.py::test_layout_context_artifact_symlink_rejected.
      The targeted test reproduced the same failure from an archived copy of
      the recorded base 2c3dc34bf6640cef7b76dda28347558f1d21674a.
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/coga validate --json
    status: passed
    head: 1b207c10ba53d513fc0760a1e5ca40e276605179
    base: 9460fd8aa33f9f8a2fc2d25658ed86f909c6f27c
    detail: >-
      Workspace validation exited 0 with 96 tasks checked and 82 warnings.
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 1b207c10ba53d513fc0760a1e5ca40e276605179
    base: 9460fd8aa33f9f8a2fc2d25658ed86f909c6f27c
    detail: >-
      No whitespace errors across the comparison.
```
