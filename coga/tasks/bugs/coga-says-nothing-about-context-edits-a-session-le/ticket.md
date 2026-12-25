---
title: Coga says nothing about context edits a session leaves uncommitted
status: active
owner: nicktoper
created: 2026-12-24 21:53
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
step: 1 (implement)
---

## Description

When a session edits context files along with a ticket, Coga publishes the ticket half and says nothing about the context half. The leftover edits stay uncommitted in the checkout. The base then has the ticket change without its matching docs, and a later `coga launch` of an unrelated ticket can fail with a raw Git error that names neither the cause nor a fix.

### Observed (2026-12-24, installed coga at 91d991cab)

1. A ticket's directory was moved to another group during a session. Three context files that link to it were updated to the new path in the same checkout, on `main`.
2. The session publish pushed the move to `main`. It did not publish the three context edits, which is its contract, and `main` was left with links to the old path.
3. A launch of another ticket, whose recorded branch has different versions of two of those files, stopped at `git/ticket-enter`:

```
error: Your local changes to the following files would be overwritten by checkout:
    <contexts>/a/SKILL.md
    <contexts>/a/b/SKILL.md
Please commit your changes or stash them before you switch branches.
Aborting
```

The owner expected `coga sync` to have handled the edits. Committing them by hand on `main` cleared the local changes.

### Steps to reproduce

Derived from the incident and the scripts; not yet run in a throwaway repo.

1. On the base, have a ticket with a recorded branch whose copy of a context file differs from the base's.
2. On the base, edit that context file and any file under `coga/tasks/`, and leave both uncommitted.
3. Run `coga sync`. It publishes the ticket file and does not mention the context file.
4. Run `coga launch` on the ticket from step 1. The switch fails as above.

### Cause

- `git/session-exit` selects only paths under `<coga root>/tasks/` and `<coga root>/log/`. `coga/git/session-publish` documents that contexts are never published, but the script does not report the ones it leaves behind.
- `git/ticket-enter` calls `switch_carrying`, which carries the ticket and pending logs. Any other modified file that differs on the target branch makes `git switch` refuse, and the script passes Git's error through.

### Suggested fix

- After a publish, and when there is nothing to publish, have `git/session-exit` warn about modified, deleted or untracked files under the configured contexts directory (`[layout] contexts` can place it outside the Coga root). Name the paths and say they need a commit. Keep the exit status unchanged.
- When the switch in `git/ticket-enter` is blocked by local changes, name the files, say that Coga does not publish them, and tell the owner to commit them on the current branch or stash them, then launch again.

Do not auto-commit context edits: they can be unfinished, and they belong to the repository's normal Git workflow. The tradeoff is that the owner still commits by hand, and work in progress on contexts triggers the warning at every session end.

### Done when

- Tests cover the `git/session-exit` warning with a default and a relocated contexts directory, with and without Coga state to publish, and no warning when contexts are clean.
- A test covers the `git/ticket-enter` refusal message, and shows that the checkout stays on its starting branch with the local edits and live ticket intact.
- `coga/git/session-publish` and `coga/git/step-scripts` describe both messages.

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
