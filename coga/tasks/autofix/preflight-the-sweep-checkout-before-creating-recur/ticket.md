---
title: Preflight the sweep checkout before creating recurring period tasks
status: active
owner: nicktoper
agent: claude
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

branch: coga/autofix-preflight-the-sweep-checkout-before-crea
base: main
remote: origin

## Implementation notes

Confirmed against `run-log.md`: both failures are the enter refusal; the
delegated one lost its reason because `_run_delegated_task` returned
`DelegatedRunResult(2, "refused")` with no detail.

- New `src/coga/recurring_checkout.py`: `require_base_branch` (base =
  `<remote>/HEAD` target when the clone records it, else any branch except a
  `coga/` ticket branch; detached refused), `fetch_and_compare` (ahead,
  behind), `sweep_preflight(cwd)` returning one refusal message or None.
  Decision: no config key for the base. `[git]` in coga.toml is obsolete
  (`config.obsolete_git_config`) and `coga.toml` is out of bounds for this
  agent; `<remote>/HEAD` is the existing repo-level signal. A repo whose
  recurring base is not the remote default would be refused; none known.
- `recurring_runner._refuse_unpublishable_checkout` runs the preflight in
  `run_recurring_scan` (not `clone_only`) before `scan_due`, and in
  `run_recurring_named` after the clone-scope branch, before `create_named`.
  A refusal echoes, sends one `recurring-error` alert, returns 2, and runs
  no autofix (no run record exists yet). Clone-scope templates in the same
  sweep are skipped too: the whole sweep stops, as the ticket asks.
- `recurring-enter` step 1 calls `require_base_branch` before adopting HEAD
  as `base:`. Enter still only refuses divergence (not ahead); "ahead" is the
  preflight's job, per the owner decision.
- `DelegatedRunResult.detail` carries the refusal into the run-record note;
  enter failure reads `Cannot start <slug> step <n>: enter script … failed
  (exit 1); the delegate did not start.`
- Optional defense-in-depth (record `fast_forward_base` False from
  `recurring-exit` in the run record) NOT done: script stderr does not reach
  the run record today, and the preflight removes the trigger. Left for a
  follow-up if wanted.
- Test change: `test_recurring_rerun_honors_primary_checkout_legacy_marker`
  used a detached linked worktree; it now detaches the primary and gives
  `main` to the linked worktree, since the preflight correctly refuses a
  detached HEAD first.


## PR

```yaml
title: Preflight the sweep checkout before creating recurring period tasks
author: claude
author_evidence: Implement session ran on Claude Opus 5.5 (claude-opus-5-5) under coga launch.
head: 50c2d160f29f4c6ab2d419133e26370d30f7e5e8
base: 78729d066797089c307bb0b4ea72001c8dfd34cd
depth: deep
rationale: >-
  Changes when recurring sweeps and named launches refuse to run, and what
  recurring-enter accepts as a period's base. The base-branch rule
  (`<remote>/HEAD`, else non-`coga/`) is a judgment call with no config key.
  No independent review yet.
implementation: >-
  New coga.recurring_checkout holds the shared checks. The runner's
  _refuse_unpublishable_checkout runs sweep_preflight before scan_due in a
  sweep and before create_named in a named launch, and refuses with one
  message and one alert when the checkout is detached, on a ticket branch or
  off `<remote>/HEAD`, or has a base ahead of or diverged from the remote.
  recurring-enter step 1 now calls require_base_branch. DelegatedRunResult
  gains a detail field that reaches the run-record note.
deviations: >-
  The preflight also guards `coga recurring launch <name>` (it creates and
  deletes period tasks the same way). There is no config setting for the base;
  `<remote>/HEAD` is used instead because `[git]` in coga.toml is obsolete.
limitations: >-
  The optional fast_forward_base run-record note in recurring-exit was not
  done. A delegated period whose enter fails for some other reason after the
  preflight still stays active, as an ordinary period does.
files:
  src/coga/recurring_checkout.py: Shared base-branch and ahead/behind checks plus the sweep preflight message.
  src/coga/recurring_runner.py: Run the preflight before creation; carry delegated refusal detail into the run record.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: Document the base rule and the local-base-not-ahead requirement.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: Checkout policy states the sweep's own check.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: Failures section covers the up-front refusal and delegated notes.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/SKILL.md: Describe the step-1 base-branch refusal.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py: Refuse adopting a non-base branch on step 1.
  tests/test_recurring.py: Delegated enter-failure note test; DelegatedRunResult comparisons account for detail.
  tests/test_recurring_enter_exit.py: Sweep refusals (ticket branch, delegated, diverged, ahead), the ahead-regression control, behind still runs, enter step-1 refusals; legacy-marker test uses an attached worktree.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: No independent reviewer ran in this implement session; a later review step owns it.
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider -x
    status: passed
    head: 50c2d160f29f4c6ab2d419133e26370d30f7e5e8
    base: 78729d066797089c307bb0b4ea72001c8dfd34cd
    detail: 3407 passed, 29 skipped in 315s (run on the identical working tree just before the commit).
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_recurring_enter_exit.py tests/test_recurring.py -p no:cacheprovider
    status: passed
    head: 50c2d160f29f4c6ab2d419133e26370d30f7e5e8
    base: 78729d066797089c307bb0b4ea72001c8dfd34cd
    detail: Focused recurring suites green, including the 8 new git-backed tests.
```
