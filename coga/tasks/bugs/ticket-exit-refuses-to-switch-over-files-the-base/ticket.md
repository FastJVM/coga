---
title: Ticket exit refuses to switch over files the base already has
status: active
owner: nicktoper
created: 2027-01-01 17:22
agent: claude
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
    assignee: owner
step: 2 (peer-review)
---

## Description

Let `git/ticket-exit` return to the base when other tickets' files are already published there.

On a ticket branch, a session edits or creates other tickets and a publish (`coga sync`, or the session-end publish) puts them on the base and advances local `main`. The branch still shows them as changed. `switch_carrying` in `_scripts/git/_lib/ticket_git.py` carries only the current ticket, so Git refuses `git switch main` although `main` holds the same bytes. The step change then exits 1 and the checkout stays on the ticket branch.

Reproduce (on `319e40f0c`, in the `te` fixture of `tests/test_ticket_enter_exit.py`): on the ticket branch, edit another ticket or add a new one, run `coga sync` with the session's environment, then `coga bump`. Bump exits 1 both ways; without the sync it passes.

Fix: before `ticket-exit` switches to the base, drop Coga state files outside the current ticket when the local base holds the same bytes. Reuse the rule in megalaunch's `_leave_ticket_branch` and `_droppable` in `session-exit/sync_checkout.py` instead of writing a third copy.

Done means:

- Both cases (tracked edit, new untracked ticket) bump cleanly and end on the base with the files intact, covered by tests.
- A file that differs from the base is never dropped: an unpublished edit survives, and where Git refuses the switch today it still does.
- `coga/git/step-scripts` describes the behavior.

Out of scope: background writers, and the refusal when HEAD is on an unrelated branch.

Evidence and the owner's decision of 2027-01-01: `coga/tasks/decide-whether-to-prevent-megalaunch-strandings-fr`.

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, stale notes, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal stub has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: active                         # CLI state: active, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; launch supplies the default if absent.
    contexts:                              # Optional knowledge to include in every launch; attach only what is needed.
      - service/retries
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow and a non-empty Description must be in place before launch.
Creation with --workflow, or launching with a bare reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          contexts:                        # Optional procedure contexts for this step; else its inline section.
            - coga/steps/code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents launch while it is empty. Actual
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

Optional ## Blockers, ## Blocker reminders and ## Blocker checks are
CLI-maintained. Preserve blocker IDs, timestamps, actor names, resolved
answers, reminder fingerprints with last_reminded timestamps, and ask keys
with last_checked timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/bugs-ticket-exit-refuses-to-switch-over-files-th
base: main
remote: origin

## Handoff (implement)

- Owner approved on 2027-01-01: `ticket-exit` imports the rule from `git/session-exit` (`published_state` in `sync_checkout.py`, sharing `_compare` with `_droppable`). Megalaunch's `_leave_ticket_branch` stays unchanged: it ignores file mode and refuses on any difference, so converging it would change behavior outside this ticket.
- Consequence: a repo with its own older copy of `git/session-exit` fails the exit with an import error until that copy is updated.
- Rebased onto `b3e3a4c71`; the full suite passed again. The rebase was first refused over an untracked ticket identical to the base's copy; the owner approved deleting that copy and the rebase brought it back. `git/ticket-enter rebase` still has this limitation (outside this ticket, no follow-up filed).
- The installed Coga lacks this fix, so until it is updated a publish during a later step can still block that step's exit.
- With the fix switched off, the tracked-edit and new-ticket tests fail; the deletion and unpublished-edit tests pass either way.

## PR

```yaml
title: Let ticket-exit return to the base over Coga state it already holds
author: claude
author_evidence: Implement session ran in Claude Code; see the implement handoff.
head: b3f11e44d0f217e156742d20e4f06d159042f278
base: b3e3a4c71fd79a202493543e786d24a372289151
depth: deep
rationale: >-
  The exit script now clears other tickets' working files before a switch, and no independent review has run yet.
implementation: >-
  Before switching to the base, ticket-exit drops unstaged Coga state outside the current ticket whose content and mode the local base holds exactly. It backs the files up and puts them back if the switch fails. The comparison is shared with coga sync.
deviations: >-
  Megalaunch keeps its own stricter check; the owner approved leaving it unchanged.
limitations: >-
  A repo-local copy of git/session-exit without published_state makes ticket-exit fail on import. git/ticket-enter rebase can still be refused by the same kind of identical untracked file. Native Windows and macOS checks are deferred to release. Python 3.11 was not tested.
files:
  docs/contexts/coga-dev/microkernel/SKILL.md: Record that ticket-exit imports from git/session-exit.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md: Describe which files the exit drops and when Git still refuses.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/ticket_git.py: Let switch_carrying drop published files and restore them on failure.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/sync_checkout.py: Share the comparison and add published_state.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md: Describe the drop.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py: Pass the published files to the switch.
  tests/test_edge_distribution.py: Allow and check ticket-exit's import from git/session-exit.
  tests/test_ticket_enter_exit.py: Cover edited, new and deleted files, and an unpublished edit that must survive.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Independent review belongs to a later workflow step.
checks:
  - command: PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider @<shard>
    status: passed
    head: b3f11e44d0f217e156742d20e4f06d159042f278
    base: b3e3a4c71fd79a202493543e786d24a372289151
    detail: >-
      Full suite, 3703 collected tests in 42 shards, 8 at a time: 3676 passed, 27 skipped, 0 failed in 343s. Pop!_OS 24.04, Python 3.12.12.
```
