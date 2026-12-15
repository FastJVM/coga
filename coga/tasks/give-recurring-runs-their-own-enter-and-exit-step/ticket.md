---
title: Give recurring runs their own enter and exit step scripts
status: done
owner: nicktoper
created: 2026-11-25 22:40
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

pr: https://github.com/FastJVM/coga/pull/1298
branch: coga/give-recurring-runs-their-own-enter-and-exit-ste
base: main
remote: origin
reviewed: 27f413751f4533d597015769c5bdc4cb65608ac5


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

## Peer review

- The owner confirmed both review fixes. Codex checked the full Claude
  implementation, wrote the two corrections in a follow-up commit, and
  rebased onto `origin/main`. The range diff confirmed both code patches
  survived the rebase without changes.
- A real packaged `blackboard-size` launch against a bare remote published
  the done ticket and ledger. On the corrected head, a linked worktree
  published from a job branch without staging edits in the base's checkout.
  A rejected push left a done ticket, and both the next named launch and its
  `--rerun` returned nonzero with the original ticket byte-for-byte intact.
- The carrier for parent state stays local, as required by the ticket-and-log
  publication scope. The recurring templates topic now reflects that.

## PR

```yaml
title: Give recurring runs their own enter and exit step scripts
author: claude
author_evidence: "Claude Opus 5.5 implemented the feature in an attended Coga launch. Codex authored the\
  \ two review corrections with the owner's confirmation."
head: 27f413751f4533d597015769c5bdc4cb65608ac5
base: 02dadac8694446ca937e3145d5c1dff132c386c9
depth: deep
rationale: "Changes the default period workflow and adds Git publication to recurring step changes. Review\
  \ covered both scripts, workflow admission, delegated completion, Git working-tree isolation and recovery\
  \ after a rejected push."
implementation: "Adds recurring enter and exit scripts, used by recurring/body and five bundled script\
  \ workflows. The runner invokes the scripts around delegated periods. Exit publishes the period ticket\
  \ and ledger while respecting linked worktree ownership. A failed handoff keeps the period available\
  \ for recovery and refuses further runs of that period."
deviations: "Both scripts report and succeed outside a Git work tree or when the base has no remote. Repo-local\
  \ workflows such as usage-report/post use the step scripts they declare."
limitations: "Period publication covers the ticket and audit lines. Parent state carriers stay local.\
  \ Use a clone of the hosting remote or a linked worktree for publication. Native Windows and macOS verification\
  \ is deferred to release."
files:
  src/coga/recurring.py: "Select recurring/body by default and refuse admission while a period handoff\
    \ is pending."
  src/coga/recurring_runner.py: "Run step scripts around delegated periods."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Describe the recurring Git\
    \ handoff."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md: "Name the default period\
    \ workflow."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Explain disposable checkout\
    \ setup and period publication."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Document admission\
    \ and preservation after a failed handoff."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Describe workflow\
    \ selection and permitted step scripts."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Document the recurring\
    \ step scripts and default workflow."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/SKILL.md: "Explain the recurring\
    \ entry checks."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py: "Check the base and record\
    \ its branch and remote."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/SKILL.md: "Explain period publication."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/run.py: "Publish the period ticket\
    \ and its audit lines."
  src/coga/resources/templates/coga/bootstrap/workflows/blackboard-size/run.md: "Declare the recurring\
    \ step scripts."
  src/coga/resources/templates/coga/bootstrap/workflows/blocker-reminders/run.md: "Declare the recurring\
    \ step scripts."
  src/coga/resources/templates/coga/bootstrap/workflows/direct/body.md: "Clarify when direct/body applies."
  src/coga/resources/templates/coga/bootstrap/workflows/phone-home/run.md: "Declare the recurring step\
    \ scripts."
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/body.md: "Define the default recurring\
    \ workflow."
  src/coga/resources/templates/coga/bootstrap/workflows/skill-update/run.md: "Declare the recurring step\
    \ scripts."
  src/coga/resources/templates/coga/bootstrap/workflows/trim-log/run.md: "Declare the recurring step scripts."
  src/coga/resources/templates/coga/recurring/address-pr-comments/ticket.md: "Name the default period\
    \ workflow."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Name the default period workflow and preserve\
    \ periods with failed handoffs."
  src/coga/validate.py: "Use the same workflow guard as recurring admission."
  src/coga_edge/ticket_git.py: "Share Git helpers and avoid updating a branch held by another worktree."
  tests/required_package_resources.txt: "Require the new shipped files."
  tests/test_edge_distribution.py: "Update distribution checks for period publication."
  tests/test_packaging.py: "Include the recurring scripts in wheel coverage."
  tests/test_recurring.py: "Exercise delegated step scripts and updated publication expectations."
  tests/test_recurring_enter_exit.py: "Exercise publication, linked worktree isolation and failed-push\
    \ recovery in real repositories."
  tests/test_step_scripts.py: "Verify recurring admission allows the new pair and refuses the branch pair."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 27f413751f4533d597015769c5bdc4cb65608ac5
  base: 02dadac8694446ca937e3145d5c1dff132c386c9
  detail: "Codex reviewed the full committed diff and ran the packaged blackboard-size job from a disposable\
    \ clone against a bare remote. Codex was independent of Claude's implementation and authored the follow-up\
    \ fixes during review. The smoke probes confirmed ticket and ledger publication, companion worktree\
    \ isolation and byte-for-byte retention of a completed period after a rejected push and relaunch."
checks:
- command: TMPDIR="$review_tmp" PYTHONPATH="$PWD/src" TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider
  status: passed
  head: 27f413751f4533d597015769c5bdc4cb65608ac5
  base: 02dadac8694446ca937e3145d5c1dff132c386c9
  detail: "3,299 passed, 29 skipped in 182.24 seconds. Pop!_OS 24.04 LTS, Python 3.12.12. TMPDIR was a\
    \ dedicated directory under /tmp."
- command: TMPDIR="$floor_tmp" PYTHONPATH="$PWD/src" TERM=dumb "$floor_tmp/venv/bin/python" -m pytest
    -q -p no:cacheprovider tests/test_recurring_enter_exit.py tests/test_recurring.py tests/test_step_scripts.py
  status: passed
  head: 27f413751f4533d597015769c5bdc4cb65608ac5
  base: 02dadac8694446ca937e3145d5c1dff132c386c9
  detail: "335 passed in 23.79 seconds. Pop!_OS 24.04 LTS, Python 3.11.15 in a disposable venv."
- command: git diff --check origin/main...HEAD
  status: passed
  head: 27f413751f4533d597015769c5bdc4cb65608ac5
  base: 02dadac8694446ca937e3145d5c1dff132c386c9
  detail: "No whitespace errors in the committed diff."
```
