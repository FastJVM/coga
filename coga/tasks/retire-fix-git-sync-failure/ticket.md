---
title: Retire fix-git-sync-failure
status: active
owner: nicktoper
created: 2026-12-16 15:42
agent: claude
workflow:
  name: direct/body
  steps:
  - name: execute
    contexts:
    - coga/steps/direct/body
    assignee: agent
step: 1 (execute)
---

## Description

Review the canceled ticket `fix-git-sync-failure` before retiring it. Read its cancellation
reason in its `events.log` and inspect its original request, current notes and any
changes it produced. Move lasting knowledge to its canonical topic or file
follow-ups for work that remains. Record the disposition, then remove the
source ticket with `coga delete fix-git-sync-failure` when its retained work is accounted
for. Commit the resulting files as appropriate.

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

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

The source predates per-ticket event logs. Its owner recorded the cancellation
in the old shared log. Read it with
`git show 8a3b20f8a^:coga/log.md | grep -F '[fix-git-sync-failure]' | grep 'canceled ('`.

## Disposition (2026-12-16)

Source canceled 2026-09-20 as superseded by `simplify-git-sync`. That ticket is
done and merged as #848 (`1210b7c39`). No branch, commits or notes were produced
by the source; its blackboard was empty.

- Lasting knowledge: none to move. The ticket targeted the old core
  `git.refresh_coga_state_from_control` / `_sync_paths_on_control_branch_strict`
  in `src/coga/git.py`, which no longer exists. Git sync is now edge code
  (`bootstrap/workflows/_scripts/git/`), and `coga/git` ("Session publish",
  "Catch-up", "Fail loud") owns the current contract. The publisher no longer
  makes the local-first commit that left an ahead or diverged control branch.
- Residuals checked: `recurring_runner._rebase_checked_out_branch_onto` (the
  "third integrate routine" note) no longer exists. The orphaned stashes in
  `~/Code/multiply` are leftovers in another repo, outside Coga's
  scope, and the stash-based sync that made them is gone.
- Follow-ups filed: none.
