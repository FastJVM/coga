---
title: 4 Publish session logs and ticket state at session end
status: draft
owner: nicktoper
contexts:
- coga-dev/principles
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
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
step: 1 (design)
---

## Description

At the end of every Coga session, publish everything the session left unpublished as one commit on `<remote>/<base>`, without touching code, `HEAD` or the current branch. This absorbs the deleted `simplify/9`. "Everything" means:
- the session log `coga/log/<session-id>.log`, which holds events with no ticket (`coga chat` and other bootstrap launches, `coga create` before its ticket exists, init, recurring sweeps). It is tracked, not ignored, because a recurring job analyzes it for bugs;
- ticket-log lines written after a ticket's final exit (usage, `script exited`, slack, owner, unblock, lines on `done`/`canceled` tickets);
- other unpublished ticket state under `coga/tasks/`: `coga create` drafts and hand edits.

The publisher is the outermost `coga` process for the repo. Nested `coga` calls inside a launched agent never publish; megalaunch publishes after each queue item. Read-only commands that wrote nothing publish nothing and make no network call. Session log names are unique, so they never conflict; ticket logs use ticket 3's prefix backstop. Done when, after a representative session (create a draft, `coga ticket`, `coga chat`, a launch whose step exits, usage recording, and a run from a feature branch), `git status` shows nothing under `coga/` and `<remote>/<base>` has it all. A failed push must fail loud, keep the state for the next session, and be retryable with `coga sync` (no argument). `coga/git`, `coga/cli`, `coga/megalaunch` and `coga/configuration` must be updated in the same PR.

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

### Group

Read `coga/tasks/simplify/log/README.md` first. It records the owner's decisions, the reader inventory and the ticket order. Cite code by module and symbol, not line numbers.

### Carried from simplify/9 (its design was evaluated; reuse what still applies)

- **Hook.** `coga.cli.main` runs a session-exit script once after dispatch (normal return, `SystemExit`, or exception) when a config loaded; the command is not help/version, not a read-only launch (`_read_only_launch_requested`), not `uninstall` and not `coga sync`; and the process is outermost. The outermost process sets `COGA_SESSION_ROOT=<resolved repo root>`. A child with the same value skips; a different value (`coga recurring --all` in other repos) does not.
- **Script.** `[session] exit` in `coga.toml` defaults to `"git/session-exit"`, and `exit = ""` disables it. It resolves local-first and ships at `src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/{SKILL.md,run.py}`, listed in `tests/required_package_resources.txt`. The kernel only runs it, so the kernel stays Git-free. Factor a ticket-free runner out of `launch_script.run_launch_hook`.
- **Commit.** Fetch with the explicit refspec of `recurring_checkout.fetch_and_compare`, build in a temporary index from `<remote>/<base>`, commit `coga: session state` with parent the tip, and push `<oid>:refs/heads/<base>`. Base and remote follow `recurring_checkout._expected_base`. With no remote or outside a work tree, report and exit 0.
- **Conflicts.** A ticket file whose remote blob differs from both the last-published blob and the working blob is refused by name, with nothing pushed.
- **Concurrency.** Serialize publishers with an OS lock in `git rev-parse --git-common-dir` (`coga.oscompat.lock_fd`, polled for at most 60 s). Rebuild on a non-fast-forward, at most 3 attempts.
- **Cheap no-op.** Compare against local `refs/remotes/<remote>/<base>` before any fetch.
- **Fail loud.** On failure print `session-exit: <cause>; state left unpublished — run \`coga sync\` to retry`. The command exits with the script's code unless it already failed.
- **Local catch-up.** Fast-forward the local base when on it; otherwise `update-ref` it when it is an ancestor and not checked out elsewhere; otherwise warn.
- Retrieve the full criteria and test list from 9's deleted body (recipe in `coga/tickets/discovery`). Drop its log line-merge rules: there is no shared log to merge.
- `coga/git` is edited here (cited, not attached).

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.
