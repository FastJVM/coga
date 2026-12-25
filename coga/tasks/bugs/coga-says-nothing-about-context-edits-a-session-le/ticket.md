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
step: 2 (peer-review)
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

### Required behavior

`coga sync` with no argument, run from a shell, handles every uncommitted change in the checkout and reports what it did. In order:

1. Publish Coga state (`<coga root>/tasks/`, `<coga root>/log/`) to the base, as today. If it fails, or succeeds with a warning that makes sync exit 1 today, stop before committing anything.
2. Find every other uncommitted change anywhere in the repository: modified, deleted, staged, and untracked files Git does not ignore. This includes code, contexts and a contexts directory relocated by `[layout] contexts`.
3. Commit them on the current branch in one commit. Never include Coga state paths, even staged ones: a ticket branch must not carry ticket state. Commit every tracked change, even when the base holds the same bytes: dropping one could undo a deletion, a revert or a mode change. Only published Coga state, and untracked files identical to the base's copy, may be dropped for the switch.
4. On a feature branch, do not push the commit. Switch to the base. Check that the switch is possible (the local base exists and no other worktree has it checked out) before committing.
5. On the base, there is no switch. Fetch and fast-forward the local base first, then commit and push to `<remote>/<base>`. Stop before committing if local edits block the fast-forward (name the files) or the local base already has unpushed commits (name them), so sync never pushes commits it did not make. If the push is rejected, keep the commit and print the commands to recover: `git pull --rebase`, then `git push`.
6. Print a report: Coga state paths published and the commit, files committed (every path), the branch and commit, whether it was pushed, and the branch the checkout is on now. When there was nothing to do, say so. After a failure, report the steps that did complete, the cause and what is left, and exit 1.

Refuse before committing, naming the paths, when a file's staged version differs from both `HEAD` and the working file, or when Coga state is staged. On a detached `HEAD`, with no remote or with no commit yet, commit nothing, say why in the report and keep today's exit status.

A failed commit (a hook, an unfinished merge) or a rejected push stops the run. Edits stay in the working tree or in the local commit; nothing is discarded, forced or retried around.

Unchanged: the automatic publish at session end and a `coga sync` nested in a launch still publish only Coga state, and never commit other files or switch branches. `coga sync <ticket>` is also unchanged.

When the switch to the ticket branch fails in `git/ticket-enter`, keep Git's error, which names the files, and add one line: if local changes block the switch, run `coga sync`, then launch again. The conditional wording avoids having to detect the cause.

Tradeoff: sync can commit unfinished work and stray untracked files, and on the base it pushes them without a PR. The single commit and the full path list make that visible, but a secret pushed to the base cannot be taken back by a revert. A sync from a second terminal while an agent works in the same checkout also commits the agent's unfinished work and switches its branch. On a feature branch, the base still lacks the context edits until that branch merges.

Added by the owner during implementation (2026-12-24): when a `coga launch` session ends without a step change (Ctrl+C, `/exit`, a crash or a time limit), run the workflow's `exit` script, so `git/ticket-exit` commits and pushes the ticket branch, publishes the ticket and returns to the base. Coga cannot tell Ctrl+C from another quit, because the agent CLI handles it and exits normally. Tradeoff: unfinished work is pushed to the ticket branch. Recurring runs and megalaunch are unchanged.

### Done when

- Tests in `tests/test_session_exit.py` cover sync from a shell on a feature branch (code, context, deleted, staged and untracked files committed there, unpushed, checkout on the base) and on the base (committed and pushed), with a default and a relocated contexts directory, and with and without Coga state to publish.
- Tests show that the commit holds no Coga state path, ignored files stay out, and a clean checkout makes no commit.
- Tests cover a failed commit, a rejected push and existing unpushed commits on the base: exit 1, no edit lost, and the report names what completed and what did not.
- Tests cover a deletion, a revert to the base's version and a mode change on a feature branch (all committed), a partially staged file, staged Coga state, and a base behind its remote.
- Tests check the report's contents, and that session end and nested sync commit nothing beyond Coga state.
- A test in `tests/test_ticket_enter_exit.py` covers the added `git/ticket-enter` line and shows that the checkout stays on its starting branch with local edits and the live ticket intact.
- A test in `tests/test_ticket_enter_exit.py` covers a session that quits, crashes or is interrupted mid-step: branch pushed, checkout on the base, ticket published at the same step, and the next launch resumes.
- `coga/git/session-publish`, `coga/git/step-scripts` (`Manual publish: coga sync`), the `coga sync` help text and the script docstrings and README describe the new behavior.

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

### Implementation pointers

- `src/coga/commands/sync.py` passes `--leave` to the `[session] exit` script only when `owns_session()` is true, which is what separates a shell sync from a nested one. The Git work belongs in `git/session-exit` (`run.py`, `session_publish.py` under the packaged `bootstrap/workflows/_scripts/`), not in the kernel.
- `session_publish.leave_branch` does today's switch. It refuses staged changes and any change the base lacks; those two refusals are what the commit replaces. `test_sync_refuses_to_leave_over_a_change_the_base_lacks`, `test_sync_on_the_base_does_not_switch` and `test_sync_leaves_a_stranded_ticket_branch_for_the_base` (its untracked file travels with the switch) pin the current behavior.
- `commit_code` in `git/ticket-exit/run.py` already commits everything except Coga state.
- `publish_session` returns before any fetch when no Coga state changed, so the base path needs its own fetch.
- `session_publish.publish_session` publishes from a temporary index and never pushes local commits. An unpushed commit on the base stops the local base from fast-forwarding once the remote moves, and one that touches Coga state makes later publishes refuse. That is why sync pushes its base commit.
- Read, not attached because this ticket edits them: `coga/git/session-publish` and `coga/git/step-scripts` under `src/coga/resources/templates/coga/bootstrap/contexts/`; start with `Leaving a feature branch`, `Catch-up` and `Manual publish: coga sync`. Grep the packaged contexts and `docs/contexts/` for other descriptions of `coga sync`.

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/bugs-coga-says-nothing-about-context-edits-a-ses
base: main
remote: origin

## Superseded designs

### 2026-12-24 — Warn about context edits, never commit them

Superseded by: `coga sync` commits everything on the current branch, switches to the base and reports what it did.
Reason: the owner wants sync to handle the edits, not ask for a manual commit.

#### Suggested fix

- After a publish, and when there is nothing to publish, have `git/session-exit` warn about modified, deleted or untracked files under the configured contexts directory (`[layout] contexts` can place it outside the Coga root). Name the paths and say they need a commit. Keep the exit status unchanged.
- When the switch in `git/ticket-enter` is blocked by local changes, name the files, say that Coga does not publish them, and tell the owner to commit them on the current branch or stash them, then launch again.

Do not auto-commit context edits: they can be unfinished, and they belong to the repository's normal Git workflow. The tradeoff is that the owner still commits by hand, and work in progress on contexts triggers the warning at every session end.

#### Done when

- Tests cover the `git/session-exit` warning with a default and a relocated contexts directory, with and without Coga state to publish, and no warning when contexts are clean.
- A test covers the `git/ticket-enter` refusal message, and shows that the checkout stays on its starting branch with the local edits and live ticket intact.
- `coga/git/session-publish` and `coga/git/step-scripts` describe both messages.

## Handoff

Implement (Claude, 2026-12-24) is done and committed. The owner approved the sync plan, including refusing untracked nested Git repositories, and added the Ctrl+C requirement in session.

- Launch runs `exit` for every session that ends without a step change (`_exit_unfinished_step` in `src/coga/launch.py`): Ctrl+C in an agent CLI looks like a normal quit.
- `git commit --only` is deliberate: Git then refuses during an unfinished merge instead of completing it.
- Review closely: `_droppable` in `sync_checkout.py` (what may be deleted before the switch) and the new launch exit.

## PR

```yaml
title: Make coga sync handle every change and return to the base when a session quits
author: claude
author_evidence: >-
  Implement session ran Claude Opus 5.6 in Claude Code.
head: a430401ca2415044fd01fd97efce0c4e15c8ed37
base: f4774cebf966f714014ff1e73a46cc1336cbf29e
depth: deep
rationale: >-
  Sync now commits arbitrary files and pushes them on the base, and quitting a
  launch now pushes the ticket branch. No independent review yet.
implementation: >-
  A shell coga sync publishes Coga state, then commits every other change. On a
  feature branch the commit stays local and the checkout switches to the base;
  on the base it is pushed. A launch session that ends without a step change
  runs the workflow exit script. ticket-enter suggests coga sync when a switch fails.
deviations: >-
  Two additions agreed with the owner in session: running exit when a session
  ends mid-step, and refusing untracked nested Git repositories.
limitations: >-
  Ctrl+C was tested with simulated session endings, not a real agent CLI. A
  failed push on quit records a step exit failure that blocks the next launch
  until coga sync <ticket>. Quitting before any work still pushes an empty
  ticket branch. Megalaunch and recurring runs are unchanged. Python 3.11 was
  not run; native Windows and macOS checks are deferred to release.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Documents the new behavior."
  src/coga/commands/sync.py: "Help text for the new behavior."
  src/coga/launch.py: "Runs the exit script when a session ends without a step change."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Documents the new behavior."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md: "Documents the new behavior."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md: "Documents the new behavior."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Documents the new behavior."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/README.md: "Documents the new behavior."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/run.py: "Runs the sync after a clean publish and prints the report."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/session_publish.py: "Drops leave_branch, replaced by sync_checkout."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/sync_checkout.py: "New module that commits other changes, then switches or pushes."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: "Documents the new behavior."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/run.py: "Suggests coga sync when the switch fails."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py: "Docstring names the new caller."
  tests/required_package_resources.txt: "Lists the new packaged module."
  tests/test_session_exit.py: "Covers sync from a shell, refusals, failures and unchanged automatic publishes."
  tests/test_ticket_enter_exit.py: "Covers the ticket-enter hint and sessions ending mid-step."
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Independent review belongs to a later workflow step.
checks:
  - command: PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider --basetemp <per chunk> <node ids>
    status: passed
    head: a430401ca2415044fd01fd97efce0c4e15c8ed37
    base: f4774cebf966f714014ff1e73a46cc1336cbf29e
    detail: >-
      Full suite, 3395 passed, 27 skipped, 0 failed in 83s; all 3422 collected
      tests ran, split by node id across 12 parallel processes. Pop!_OS 24.04,
      Python 3.12.12.
```
