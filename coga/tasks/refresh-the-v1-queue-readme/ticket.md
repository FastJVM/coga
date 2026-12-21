---
title: Refresh the v1 queue README
status: done
owner: nicktoper
created: 2026-12-07 13:29
workflow:
  name: brief-for-human
  steps:
  - name: brief-and-hand-off
    assignee: agent
  - name: human-executes
    assignee: owner
  - name: verify-read-only
    assignee: agent
agent: claude
---

## Description

Filed by Dream run recurring/dream, period 2026-W50, Phase 2 knowledge scan (shard ks-02), class stale. Target: coga/tasks/v1/README.md ("## Execution order"). The README says "Only open tickets are listed", but the table still lists 05-launch-on-a-stale-feature-branch-leaves-projected and 06-handle-gh-not-being-installed-by-default, both now `status: canceled`. It omits the unnumbered open drafts v1/bug-in-recurring-compile-problem and v1/close-tickets-whose-pr-merged. Row 04 and "Dependencies" still say 03 precedes 04, but v1/03 was deleted (commit 1a90dded7). The file lives under coga/tasks/, so it is ticket state that coga/git keeps out of PRs. The owner edits it on the base. Confirm the current queue with `coga status v1 --order-by slug`, drop or mark rows 05 and 06, place the two drafts, and restate the 03 dependency as satisfied.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Brief (step 1, 2026-12-20)

Queue checked with `coga status v1 --order-by slug` plus ticket frontmatter. The ticket's premise has drifted since W50:

- 05 and 06 are `canceled` (as the ticket says). Drop both rows.
- The two drafts are no longer open: `bug-in-recurring-compile-problem` is `canceled` and `close-tickets-whose-pr-merged` is `done`. Neither gets placed.
- The open unnumbered ticket is `v1/make-push-and-open-pr-fit-large-diffs-under-github` (active, step 4 review). It is missing from the table. Suggested placement: the Architecture section, unnumbered `—` row.
- The microkernel group has no open tickets (6 done, 2 canceled), so the "remaining placements 12–17, re-scoped against 03" row is stale.
- Row 11's link text is stale: the ticket is now titled "44-Make Zach's Mac the macOS test machine and retire the EC2 Mac harness".
- 03 was deleted (1a90dded7): remove "(after 03)" from row 04, and restate the first Dependencies bullet as satisfied.

Goal: `coga/tasks/v1/README.md` lists exactly the open v1 tickets, with accurate dependency notes.

Steps for the owner, working on `main` (this is ticket state under coga/tasks/ and stays out of PRs):
1. Delete rows 05 and 06.
2. Row 04: drop "(after 03)".
3. Add a row `| — | [Make push-and-open-pr fit large diffs under GitHub's PR body limit](make-push-and-open-pr-fit-large-diffs-under-github/ticket.md) |`.
4. Microkernel row: either drop it or mark the group as complete. Before 14, confirm the `coga-dev/microkernel` "Open command placements" table is actually empty.
5. Row 11: update the link text to the current title.
6. Dependencies: rewrite the "03 precedes 04…" bullet as "03 is done (deleted in 1a90dded7); 04 and the microkernel placements are no longer gated on it". In the 14 bullet, change "03/04" to "04".
7. Commit on main.

Irreversible action: none really. It is one commit to tracked ticket state on main, and `git revert` undoes it. If the commit is pushed, that publishes it.

Done check (step 3 verifies this read-only): every link in the Execution order table resolves to a ticket whose status is not done or canceled. Every open ticket from `coga status v1 --order-by slug` appears in the table. The README no longer says "after 03" or claims 03 is still pending.

### Verify (step 3, 2026-12-21)

Read back `coga/tasks/v1/README.md` at 21ff4d06e (on main, clean). Matches the task:
- All 11 table links resolve to open tickets (active or blocked). None are done or canceled.
- The table lists all 11 open tickets from `coga status v1 --order-by slug`, including the unnumbered `make-push-and-open-pr-fit-large-diffs-under-github`.
- Rows 05 and 06 are gone. The two W50 drafts are correctly absent: they are now canceled or done.
- The README no longer has "after 03" or "03/04". The 03 dependency is restated as satisfied (1a90dded7).
- Row 11 uses the current title, without the legacy "44-" prefix.
