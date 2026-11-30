---
title: Give recurring runs their own enter and exit step scripts
status: in_progress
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

Owner decision (2026-11-25, while revising run-a-workflow-step-script-that-publishes-only-the): recurring runs work in a disposable clone or linked worktree (`coga/recurring` checkout policy), so they cannot use the `git/ticket-enter` / `git/ticket-exit` pair, which switches the invoking checkout. Design a recurring-specific enter/exit pair on the same kernel contract (workflow-declared `enter:`/`exit:` skill refs run at step start and step change) that prepares the clone or worktree and publishes the period ticket's state to the base. Recurring templates must keep working on `main` until this lands. Depends on run-a-workflow-step-script-that-publishes-only-the landing the step-script contract.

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

branch: coga/give-recurring-runs-their-own-enter-and-exit-ste
base: main
remote: origin


The blackboard is a notepad to be written to often as the human and agent works through a task.

## Decisions (owner, 2026-11-29)

- New packaged pair `git/recurring-enter` / `git/recurring-exit`. Enter: refuse
  detached HEAD, record `base:`/`remote:` under `## Dev`, fetch, refuse a base
  diverged from `<remote>/<base>`; never creates/switches branches; later steps
  require HEAD back on `base:`. Exit: publish only the period ticket + its log
  lines (ledger included) via `coga_edge.ticket_git.publish_ticket` +
  `fast_forward_base`; never commits/pushes code.
- Guard (`recurring.assert_template_step_scripts`): refuse only the branch
  pair `git/ticket-enter` / `git/ticket-exit`; any other enter/exit allowed.
- Adoption: declare the pair on recurring-only `*/run` workflows, add
  `recurring/body` as the agent-template default (leave `direct/body` alone:
  retire/Dream tasks use it), and run `exit` on runner-driven completion
  (delegated periods, script bumps) where the CLI command path is bypassed.
- Why: today period tickets/ledger lines are never published (see manual
  commit 8dc4a86b4); ticket-exit's no-branch path already is the right publish.

## PR

```yaml
title: Give recurring runs their own enter and exit step scripts
author: claude
author_evidence: Attended implement session run by Claude (Opus 5.5) via coga launch.
head: a52804964362a73f18fead279140ff9de2dc41f0
base: 599023f1523e4a5ee8276316fb20eda8c6ef58a8
depth: full
rationale: Changes the default period workflow, lifts a kernel guard and adds Git publication to every recurring step change; review the scripts, the guard and the delegated-runner wiring line by line.
implementation: Adds git/recurring-enter (checks base, records base/remote, refuses diverged/off-base/branch records) and git/recurring-exit (publish_ticket + fast_forward_base, no code); new default recurring/body; declares the pair on the five recurring-only */run workflows; guard and validate refuse only the branch pair; the runner runs enter/exit around delegated periods and refuses one with a step-exit-failed record.
deviations: Both scripts succeed with a note outside a Git work tree or when the base has no remote (Coga supports non-Git dirs; keeps tests and remote-less repos working). direct/body left without scripts (retire/Dream-created tasks use it).
limitations: Offline runs with a configured remote now fail at exit and leave a step-exit-failed record that blocks that period until cleared. A local-repo clone as the disposable checkout cannot push to its checked-out base (documented). This repo's local coga/workflows/usage-report/post was not given the pair. Native Windows/macOS verification deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/: New enter script and skill.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/: New exit script and skill.
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/body.md: New default period workflow.
  src/coga/resources/templates/coga/bootstrap/workflows/*/run.md: Declare the recurring pair.
  src/coga/recurring.py: Default recurring/body; branch_step_script_violation guard.
  src/coga/validate.py: Same guard for coga validate.
  src/coga/recurring_runner.py: enter/exit around delegated periods.
  src/coga_edge/ticket_git.py: inside_work_tree, branch_remote, fast_forward_base prefix.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/: git (Recurring step scripts), workflows, recurring, templates, period-task docs.
  tests/test_recurring_enter_exit.py: Real-repo coverage of both scripts and shipped declarations.
  tests/test_recurring.py, tests/test_step_scripts.py, tests/test_edge_distribution.py, tests/test_packaging.py, tests/required_package_resources.txt: Updated expectations.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/coga-rec-tests.*/bt
    status: passed
    head: a52804964362a73f18fead279140ff9de2dc41f0
    base: 599023f1523e4a5ee8276316fb20eda8c6ef58a8
    detail: 3297 passed, 29 skipped (Linux).
  - command: .venv/bin/python -m pyflakes on changed modules
    status: passed
    head: a52804964362a73f18fead279140ff9de2dc41f0
    base: 599023f1523e4a5ee8276316fb20eda8c6ef58a8
    detail: No new warnings; existing ones are pre-existing.
```
