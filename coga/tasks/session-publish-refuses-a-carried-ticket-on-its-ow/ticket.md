---
title: Session publish refuses a carried ticket on its own branch
status: active
owner: nicktoper
created: 2026-12-09 14:10
contexts:
- coga/git
- coga/git/session-publish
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
step: 4 (review)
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

## Implementation and peer review

The publish base is the version a working file extends. Using the branch's
frozen copy for a three-way merge fails when successive steps edit the same
section. It also misses a ticket created and published from a branch. See
`coga/git` under “Session publish” for the contract.

Claude implemented the initial change at `52f01f7b4`. Codex reproduced and
fixed three problems in `9a3ba2b15`. Switching away and back without a carry
could revive an old record, manual recovery after completing a conflicted
rebase lost the original base, and a carried executable lost its mode when
Git ignored filemode. Regression tests cover all three. The refusal gives
the safe switch and reconciliation steps. Ticket-specific sync can overwrite
remote edits, so the refusal omits that shortcut.

The published branch and `origin/main` were reconciled at `ab98cfe46`.
The ticket-enter rebase produced the same tree as this merge. Keeping the
merge preserves published ancestry. Only this ticket and its log remain
unstaged. Both Git test modules passed under Python 3.11.15. A separate
packaged enter and nested sync smoke test published an edit, then refused
a competing change with a second pending file and left the remote tip intact.
Repo validation fails on `idle-repo-issue` with the identical five errors on
the base. This ticket validates cleanly. Native Windows and macOS checks are deferred to release.

## PR

```yaml
title: Compare carried tickets with their publish base at session exit
author: claude
author_evidence: "Claude Opus 5.5 implemented 52f01f7b4. Codex made review corrections in 9a3ba2b15."
head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
depth: deep
rationale: "This rule determines when local edits may overwrite remote state. Inspect the lifetime of the saved comparison entry and how rebase recovery preserves it."
implementation: "Compare the remote with the version carried or last published. Keep log prefix checks. On conflict, explain how to save edits, switch to the updated base, reconcile and sync."
deviations: "Successful session publishes also refresh the comparison entry, covering tickets created on a branch. The refusal avoids suggesting a ticket-specific sync that could overwrite remote edits."
limitations: "The checkout guard uses the Git HEAD file identity and modification time. Discarding a file by hand within one checkout is indistinguishable from editing it. Carry it again before editing. Native Windows and macOS testing is deferred to release."
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "List publish_base.py among the Git library modules."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Name publish_base.py and its session-exit consumer."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Explain when a publish base applies and how to reconcile a conflict."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/publish_base.py: "Keep comparison entries per worktree and check checkout identity and each path at HEAD."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/_lib/ticket_git.py: "switch_carrying keeps carried files' publish bases."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/README.md: "Describe the base check and recording."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/session_publish.py: "Use the publish base for conflicts and ignored executable bits. Record successful snapshots and explain recovery."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: "Carry and rebase keep the publish base."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/run.py: "Preserve publish bases in the rebase recovery commit."
  tests/required_package_resources.txt: "Require the packaged publish_base.py."
  tests/test_edge_distribution.py: "Allow publish_base imports and treat session_publish.py as a Git-lib consumer."
  tests/test_session_exit.py: "Cover repeated edits, genuine conflicts, new tickets, branch changes and executable attachments."
  tests/test_ticket_enter_exit.py: "Check that a remote change still blocks publication after a clean rebase or manual recovery."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
  base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
  detail: "Codex (GPT-6) reviewed the full diff against origin/main independently of the Claude session. Traced carry, conflict, retry, recovery and packaging paths, reproduced three regressions and reviewed my own corrections on the final head. No outstanding findings on this diff."
checks:
  - command: "PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider"
    status: passed
    head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
    base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12, 0 failures. 3193 passed, 27 skipped in 254.19s (0:04:14)"
  - command: "PYTHONPATH=$PWD/src \"$TMPDIR/py311/bin/python\" -m pytest -q -p no:cacheprovider tests/test_session_exit.py tests/test_ticket_enter_exit.py --tb=short"
    status: passed
    head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
    base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.11.15 with frozen test dependencies in launch scratch. 93 passed, 0 skipped, 0 failed in 43.30s."
  - command: "PYTHONPATH=$PWD/src:$PWD/tests .venv/bin/python \"$TMPDIR/check-carry.py\""
    status: passed
    head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
    base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
    detail: "Temporary CLI smoke test on Linux Pop!_OS 24.04 LTS, Python 3.12.12. 1 passed, 0 skipped, 0 failed in 1.027s. Packaged enter and nested sync published the carried edit, then refused a competing edit without pushing another pending file."
  - command: "PYTHONPATH=$PWD/src COGA_SESSION_ROOT=$PWD/coga .venv/bin/python -m coga.cli validate --task \"$COGA_TASK_SLUG\" --json"
    status: passed
    head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
    base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12. 1 passed, 0 skipped, 0 failed in 0.153s."
  - command: "PYTHONPATH=$PWD/src COGA_SESSION_ROOT=$PWD/coga .venv/bin/python -m coga.cli validate --json"
    status: failed
    head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
    base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12. Exit 1 in 0.583s. 153 OK, 57 warnings and 5 errors. The same five errors reproduced on the base in idle-repo-issue (four legacy skills keys and missing step instructions). No changes to that ticket."
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: ab98cfe4643303b0313f661f429f99c7e0e17b1f
    base: 415d787b6f1070e9788a5f60497fa3fd5aad656f
    detail: "Clean. No ticket or log paths in the branch diff."
```

## Dev

pr: https://github.com/FastJVM/coga/pull/1383
branch: coga/session-publish-refuses-a-carried-ticket-on-its-
base: main
remote: origin
reviewed: ab98cfe4643303b0313f661f429f99c7e0e17b1f
