---
title: Preflight the sweep checkout before creating recurring period tasks
status: done
owner: nicktoper
created: 2026-12-02 11:13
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
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
---

## Description

### What broke

A bare `coga recurring` sweep on 2026-12-02 11:12 launched two due templates and both failed. The cause was the same for both: the step-start script `git/recurring-enter` refused to run. Neither period did any work, and both period tickets are now stuck in `active`.

- `recurring/blocker-reminders` exited 1. The run record says: "enter script 'git/recurring-enter' failed (exit 1); the step did not run."
- `recurring/address-pr-comments` exited 2 with no note. This is a delegated period. In `_run_delegated_task` (`src/coga/recurring_runner.py`), the enter failure becomes a `RecurringError` and the result is `DelegatedRunResult(2, "refused")`. The reason is only printed to stderr, so the run record lost it.
- Both blackboards contain only the placeholder text. `recurring-enter` never got as far as writing `## Dev`.
- Creating the new blocker-reminders period also deleted the prior period's completed task. That task's blackboard was the one recording `base: main` / `remote: origin`.

### Why it failed

The sweep ran in the operator's main checkout, not in a fresh checkout of the base branch. That checkout was on the ticket branch `coga/drop-the-lease-and-publication-promise-from-the-`. The local tip `5ed8211f1` and `origin/<same branch>` at `ab683faa0` have diverged (2 commits ahead, 1 behind), most likely from an amend or rebase.

`src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py` runs on the first step of the fresh period ticket. That ticket has no `## Dev` record, so the script treats the current branch as the period's base (`base = base or start`). It then fetches that branch and fails with "local … and origin/… have diverged".

Two things are wrong here:

1. **No preflight before tasks are created.** The sweep creates period tickets, marks them `active`, and deletes the prior period's done task. Only after that does it find out, once per task, that the checkout isn't usable. In a bad checkout, every due template fails one by one and leaves a stuck `active` ticket behind.
2. **`recurring-enter` accepts any current branch as the base on step 1.** It only caught this case because the branch had diverged. If a ticket branch matched its remote, the script would have recorded the ticket branch as the period's `base:` and run the recurring work there. That contradicts the "Checkout policy" in `coga/recurring`, which expects the operator to prepare a checkout on the base branch.

### Where to look

- `src/coga/recurring_runner.py`: where the sweep creates and launches due tasks (`_launch_created`, `_run_delegated_task`).
- `src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py` and its `SKILL.md`.
- The `coga/git` context ("Recurring step scripts") and the "Checkout policy" in `coga/recurring`, which define the contract.
- Tests: `tests/test_recurring_enter_exit.py`, `tests/test_recurring.py`.

### What a fix needs to do

- Check the checkout once per sweep, before any period task is created or any prior-period task is deleted. It must be on the configured base branch (e.g. `main`, or a configured setting), with no detached HEAD and no divergence from `<remote>/<base>`. If the check fails, stop the sweep with one clear message and create nothing, so no tickets are left `active`.
- Make `recurring-enter` refuse a first step whose current branch is not the expected base, instead of adopting whatever branch HEAD is on.
- Put the step-script refusal text in the delegated failure's run-record note, the way the non-delegated path already does ("Cannot start … enter script … failed"). Then an exit 2 says why it failed.
- Add tests for: a sweep started from a ticket branch, a diverged base, and a delegated period whose enter script fails. Each should create no period tickets and leave no stuck `active` tickets.

### Also refuse a base that is only *ahead* (merged from fastci autofix, 2026-12-02)

A second failure from the same day shows that a divergence check alone is not enough. The fastci sweep at 2026-12-02 11:13 ran on `main`, which had 8 unpushed commits. It was ahead of `origin/main` but had not diverged, so `recurring-enter` accepted it.

1. `recurring/address-pr-comments` finished. Its exit ran `publish_ticket` (`src/coga_edge/ticket_git.py`), which pushed `<slug>: ticket state` on top of the old `origin/main`.
2. `fast_forward_base` then refused to move local `main` ("local `main` has commits not on the published base; left it where it is"). Local `main` was now ahead 8 and behind 1, a real divergence.
3. `recurring/blocker-reminders` ran next. `recurring-enter` raised "have diverged" and the period was left stuck `active` at step 1.

So the sweep breaks itself: in any checkout with unpushed base commits, the first period that publishes makes every later period fail. Owner decision (nicktoper, 2026-12-02): fix this with the **sweep preflight**, not by having `recurring-enter` tolerate ticket-state-only divergence, and not only by failing at exit. Concretely:

- The preflight must also refuse when local `<base>` is **ahead** of `<remote>/<base>`. Use the same up-front, create-nothing refusal, and have the message tell the operator to push, or to run from a fresh checkout or worktree of the base.
- Document this in the `coga/git` "Recurring step scripts" contract and in the `coga/recurring` "Checkout policy": the sweep requires local base == `<remote>/<base>`, or behind it, because every period publish builds on the remote tip.
- Regression test: a sweep with two due periods, run in a checkout whose base is ahead of the remote. Today the second period fails on the divergence the first one's publish created. After the fix, the sweep must refuse up front and create no period tickets.
- Optional, for defense in depth: when `fast_forward_base` returns False inside `recurring-exit`, put that in the run record, so a divergence never surfaces first as a later period's failure.

Evidence: the fastci ticket `autofix/stop-recurring-exit-s-publish-from-failing-the-swe` (its `run-log.md`), and fastci `origin/main` commit `8690aa2 recurring/address-pr-comments: ticket state`, whose parent is `729a947`.

---

Written by the `coga recurring` autofix loop from the sweep this
ticket's `run-log.md` records. The finding is an agent's
reading of that run, not a verified diagnosis: confirm it against
`run-log.md` before changing anything, and close the ticket
through the workflow's already-satisfied path if the problem was
transient or already fixed.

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

<!-- coga:blackboard -->
## Dev

pr: https://github.com/FastJVM/coga/pull/1321
reviewed: 75844b9877d7a8ccb5d3e78030eadd004ad3066b
branch: coga/autofix-preflight-the-sweep-checkout-before-crea
base: main
remote: origin

## Peer review notes

The run log confirms two active periods, with an enter-failure note only on
the ordinary period. The initial implementation passed 315 focused tests
but accepted arbitrary feature branches whenever the clone lacked a cached
remote HEAD. Review corrections ask the remote for its default in that
case, explicitly fetch the branch into its tracking ref, and share the Git
checks with recurring-enter. A later delegated enter failure pauses the
already materialized period for retry and records the refusal. Reconciled
the branch with origin/main and retained the previously published feature
commit as an ancestor for fast-forward handoff.

## PR

```yaml
title: >-
  Preflight the sweep checkout before creating recurring period tasks
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the initial branch in a separate launch. Codex GPT-6 applied the
  review corrections.
head: 75844b9877d7a8ccb5d3e78030eadd004ad3066b
base: 547060d42636c7dd84738d71a5805be660a7395c
depth: deep
rationale: >-
  This changes admission and recovery for unattended sweeps. Review the base selection rule and
  the pause on delegated enter failure.
implementation: >-
  Before creating or replacing any period, the sweep checks the expected branch and fetches its
  remote tip. An ahead or diverged base refuses the run. First-step recurring-enter checks the
  same base. A delegated enter failure after creation records the reason and pauses the period
  for retry.
deviations: >-
  Named repo-scoped launches share the check because they can replace completed periods. The local
  remote HEAD selects the publication base when set. Otherwise the remote supplies its default.
  With no publication remote, Git's init.defaultBranch or main supplies the local base.
limitations: >-
  The checkout check runs at sweep start. An enter script can still fail after a ticket exists,
  in which case its delegated period is retained for retry. The optional recurring-exit fast-forward
  run-record note was omitted. Native Windows and macOS verification is deferred to release.
files:
  src/coga/recurring_checkout.py: >-
    Shared base-branch and ahead/behind checks plus the sweep preflight message.
  src/coga/recurring_runner.py: >-
    Guard period creation, pause an active delegated period if its enter fails, and include the
    refusal in its outcome.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    Document the base rule and the local-base-not-ahead requirement.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: >-
    Checkout policy states the sweep's own check.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: >-
    Failures section covers the up-front refusal and delegated notes.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/SKILL.md: >-
    Describe the step-1 base-branch refusal.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py: >-
    Refuse adopting a non-base branch on step 1.
  tests/conftest.py: >-
    Set the fixture remote's default branch to the main branch it serves.
  tests/test_recurring.py: >-
    Verify the delegated exit code, run-record reason, paused status and absence of a delegate
    launch.
  tests/test_recurring_enter_exit.py: >-
    Exercise sweep and named refusal before replacement, missing or non-main remote HEAD, narrow
    fetch mappings, damaged and detached checkouts, and equal, behind, ahead and diverged histories.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 75844b9877d7a8ccb5d3e78030eadd004ad3066b
  base: 547060d42636c7dd84738d71a5805be660a7395c
  detail: >-
    Codex GPT-6 independently reviewed Claude's base-to-head diff against the run log. This reviewer
    authored and self-checked the corrections for missing remote HEAD, stale tracking refs, Git
    discovery errors and delegated pause. Re-read the resulting diff, verified prior-period preservation
    and ran the focused and full Linux suites. No outstanding finding.
checks:
- command: >-
    PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
  status: passed
  head: 75844b9877d7a8ccb5d3e78030eadd004ad3066b
  base: 547060d42636c7dd84738d71a5805be660a7395c
  detail: >-
    Pop!_OS 24.04 LTS, Python 3.12.12. 3413 passed, 29 skipped in 357.57s (0:05:57).
- command: >-
    PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_recurring_enter_exit.py
    tests/test_recurring.py
  status: passed
  head: 75844b9877d7a8ccb5d3e78030eadd004ad3066b
  base: 547060d42636c7dd84738d71a5805be660a7395c
  detail: >-
    Pop!_OS 24.04 LTS, Python 3.12.12. 321 passed in 36.11s.
```
