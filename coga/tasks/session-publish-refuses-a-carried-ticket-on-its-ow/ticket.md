---
title: Session publish refuses a carried ticket on its own branch
status: active
owner: nicktoper
created: 2026-12-09 14:10
contexts:
- coga/git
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
step: 2 (peer-review)
agent: claude
---

## Description

On a ticket branch, the session publisher (`git/session-exit`, `session_publish.conflicts`) refuses to publish the live ticket whenever the base has changed that ticket since the branch was cut, even when the live copy was carried from the current base and only extended. Its rule, "publish only when the tip still has HEAD's entry", uses the branch's HEAD copy as the merge base, but branch commits exclude `coga/tasks/**`, so that copy is frozen at branch creation and goes stale after every step exit or unblock published to the base. The result is a false conflict on the normal path, and a message ("bring `origin/main`'s version in, reapply the change on the base") that sends the human into a manual three-way reconciliation when nothing conflicts. Fix the base used for carried ticket paths on a ticket branch, and make the refusal say what to do.

### Observed (solarmonero, coga 0.4.1, 2026-12-09)

- Ticket `tolaunch/62-…` on `research/autonomous`, checkout on its
  branch `coga/tolaunch-62-…`. The branch HEAD's ticket copy was the step-3
  (finalize-design) version. `origin/main` had since moved it to step 4 and
  then recorded an unblock (`75290bb7`).
- `coga launch` carried `main`'s current ticket onto the branch, and the
  session only replaced its `## Implement progress` section. A diff of the
  live file against `origin/main` showed nothing else.
- Every outermost command then failed at session exit, including `coga sync`
  and `coga megalaunch`:
  `session-exit: nothing was pushed: coga/tasks/tolaunch/62-…/ticket.md
  (changed on the remote since this checkout's HEAD). Bring origin/main's
  version in, reapply the change on the base, then run coga sync`.
- `git merge-file` with base = HEAD's copy conflicts on the progress section,
  so following the message literally is a manual merge. The working fix: restore
  the tracked files, `git switch main`, fast-forward, copy the live ticket back,
  `coga sync`. That passes only because HEAD == tip there, which shows the
  refusal was spurious.
- Megalaunch then refused to start from the ticket branch ("switch to the
  base"), but Git would not switch because of the same unpublished ticket.
  Neither message points to the other.

### Cause

`session_publish.py` `conflicts()`: for a non-log path,
`if theirs != head.get(rel): refuse`. On a ticket branch, `head` for
`coga/tasks/**` is not the version the live file was derived from. Those
paths are excluded from branch commits (`git/ticket-exit` step 1), and the
base copy is carried in at enter and rebase, so HEAD's entry is stale by
design. The module docstring and `coga/git` "Session publish" state the
same rule, so the contract needs to change too, not just the code.

### Done when

- A ticket carried from the base onto its branch and edited there
  publishes cleanly at session exit when the base has not changed it since
  the carry. The reference copy is what was carried (for example, recorded at
  `ticket-enter`/rebase), or another sound base, not the branch HEAD's
  stale copy.
- A real conflict (the base changed the ticket after the carry) is still
  refused, and nothing is pushed.
- The refusal says what to do: when on a ticket branch, name the switch to
  the base (or `coga sync <ticket>`) instead of a bare manual reapply.
- Regression tests cover both cases on a ticket branch whose HEAD has an older
  ticket copy. The docstring and `coga/git` "Session publish" are updated to
  match.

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

### Recurrence evidence (solarmonero, coga 0.4.1, 2026-12-18/19)

Same false conflict via megalaunch: a `coga unblock` published from `main` (`61df3f44`), then `ticket-enter`
carried that copy onto `coga/randomx-49-…`, whose HEAD copy predated it; every later publish refused. Also
reproduced in this repo: a ticket created from a ticket branch could not be edited and published again (HEAD
has no entry, tip has the copy this checkout published). Both are covered by the fix below.

## Implementation (implement step, 2026-12-19)

Decision: record a per-path **publish base** (the remote version a working file extends) instead of
using HEAD's frozen copy. Rejected the `git merge-file` base=HEAD test from the recurrence notes: the
first observation's session edited the same section the base changed, so that merge conflicts too, and
it cannot cover the created-on-branch case.

- `git/_lib/publish_base.py` (new): `<git dir>/coga-publish-bases.json`, per worktree,
  `{path: {head, base}}`. `bases()` returns the record's base only while HEAD's entry equals the recorded
  `head`, else HEAD's entry (so a manual commit/switch/pull falls back to the old rule; a lost file is
  only stricter). `record()` prunes stale and redundant records.
- `ticket_git.switch_carrying` (enter and exit carries) and `ticket-enter/run.py rebase` call
  `keep_publish_bases`: bases at the start HEAD, recorded against the new HEAD. Logs skipped.
- `session_publish`: `conflicts()` compares the tip against `bases`; after catch-up, records every
  published non-log path's snapshot as its new base. Refusal on a feature branch (`_refusal`) names
  `git restore`/`git clean`, `git switch <base> && git merge --ff-only <remote>/<base>`, and
  `coga sync <ticket>` (stated as overwriting the remote's change, since `publish_ticket` stages over the tip).
- Docs: `coga/git` "Session publish" (+ enter bullet), session-exit and ticket-enter READMEs,
  `coga-dev/microkernel` and `coga-dev/codebase` lib lists. `test_edge_distribution` treats
  `session_publish.py` as a Git-lib consumer.
- Tests (`tests/test_session_exit.py`, new section "carried tickets on a ticket branch"): carried ticket
  publishes (then publishes again from the recorded base); base changed after the carry refuses with the
  new message and pushes nothing; ticket created on a feature branch edits and syncs; a HEAD move drops
  the record. Verified the first and third fail when `bases()` ignores records.

Limitations: no dedicated test for the rebase path (same `keep_publish_bases` as the switch path).
Megalaunch's "switch to the base" refusal text is unchanged; the publisher's refusal now gives the switch
commands. Native Windows/macOS runs deferred to release per `coga-dev/testing`.

## PR

```yaml
title: Compare carried tickets with their publish base at session exit
author: claude
author_evidence: Implement session ran on Claude Opus 5.5 (claude-opus-5-5) under coga launch.
head: 52f01f7b44d8501f4b0e6dab7f146b725a27b9d3
base: 983704353f789d47ab43b390b50aa9baa935d975
depth: deep
rationale: Changes the session publisher's conflict rule (what may overwrite remote ticket state) and adds machine-local state in the Git dir; inspect the soundness argument and the HEAD guard.
implementation: Records a per-path publish base on carries, rebases and publishes; the publisher compares the remote tip against it instead of the ticket branch HEAD's frozen copy, and the feature-branch refusal names the way back to the base.
deviations: The base is recorded by switch_carrying (enter and exit) and by every successful session publish, not only at enter/rebase, so tickets created on a branch are covered too.
limitations: No dedicated rebase-path test; megalaunch refusal text unchanged; native Windows and macOS runs deferred to release.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: List publish_base.py among the Git library modules.
  docs/contexts/coga-dev/microkernel/SKILL.md: Name publish_base.py and its session-exit consumer.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: Session publish contract now uses the publish base; refusal guidance on a feature branch.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/publish_base.py: New per-worktree publish-base record.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/ticket_git.py: switch_carrying keeps carried files' publish bases.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/README.md: Describe the base check and recording.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/session_publish.py: Compare against publish bases, record them after publishing, branch-aware refusal.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: Carry and rebase keep the publish base.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/run.py: Rebase keeps the carried files' publish bases.
  tests/required_package_resources.txt: Require the packaged publish_base.py.
  tests/test_edge_distribution.py: Allow publish_base imports and treat session_publish.py as a Git-lib consumer.
  tests/test_session_exit.py: Regression tests for carried, conflicting, branch-created and HEAD-moved tickets.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Implement step; peer review follows in the workflow.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 52f01f7b44d8501f4b0e6dab7f146b725a27b9d3
    base: 983704353f789d47ab43b390b50aa9baa935d975
    detail: 3189 passed, 27 skipped (Linux), run on the committed tree before the no-op rebase.
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_session_exit.py -k "carried or created_on_a_feature or head_move"
    status: passed
    head: 52f01f7b44d8501f4b0e6dab7f146b725a27b9d3
    base: 983704353f789d47ab43b390b50aa9baa935d975
    detail: 4 passed; with bases() forced to HEAD's entry the carried and branch-created tests fail.
```

## Dev

branch: coga/session-publish-refuses-a-carried-ticket-on-its-
base: main
remote: origin
