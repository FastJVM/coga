---
title: Make push-and-open-pr fit large diffs under GitHub's PR body limit
status: active
owner: nicktoper
created: 2026-12-14 09:39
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
step: 4 (review)
---

## Description

`git/push-and-open-pr/run.py` refuses to open a PR when its body exceeds GitHub's 65,536-character limit, even with its fallback, and the step then fails the same way on every rerun, including from megalaunch. Upstream issue: https://github.com/FastJVM/coga/issues/1345.

### Problem

The fallback `_grouped_file_rows` groups changed files by **immediate parent directory** only. A results tree shaped like `results/<campaign>/<run>/<file>` still yields one row per run directory, so the table barely shrinks. The ticket snapshot (`## Description` + `## Context`) is never shortened.

Occurrences in FastJVM/solarmonero (all hand-opened with the script's own `_pr_presentation`, changing only the grouping):

| Ticket | Body | Cause | Workaround body |
| --- | --- | --- | --- |
| 03 interpreter-specialization (PR #17) | >65,536 | ~47k snapshot + 300-path table | snapshot replaced by link |
| 17 a53 screen (PR #20) | 88,503 | 655-path table | per-directory counts |
| core/06b2 | 105,833 | ~1,100 `fork-*` dirs | 4-level grouping, 33 rows, 15.6k |
| core/06c (PR #101) | 94,378 | 38k snapshot + 537 rows | `<run>/**` collapsed, 40 rows, 47.6k |
| tolaunch/62 (PR #113) | 137,444 | 39k snapshot + 1,107 rows | `raw/**` collapsed, 10 rows, 45.6k |

### Fix

Owner decision (2026-12-18), replacing hierarchical coarsening: cap the file table at 50 rows.

- Up to 50 paths, keep the per-path table and the existing directory grouping fallback if the full body exceeds 65,536 characters.
- More: group by parent directory (the existing per-status rows); if that still exceeds 50 rows, omit the table and keep only the path/directory counts. Both forms keep the `git diff --name-status base...head` pointer.
- If the body still exceeds 65,536 characters, fail and name the sizes of the snapshot, the file section and the preparation prose with receipts, advising to shorten the largest.
- Keep the managed markers and digests unchanged so refresh and adoption of the PR still work.
- Optional (not done): stopping megalaunch from re-picking a deterministically failing step.

### Acceptance

- A unit test with ~2,000 paths under ~1,100 leaf directories plus a ~40 KB snapshot produces a body ≤ 65,536 characters with the table omitted and the pointer kept.
- Bodies with at most 50 paths render byte-for-byte as before.
- A test for the fit-impossible case asserts the improved error message.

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

## Dev

pr: https://github.com/FastJVM/coga/pull/1376
branch: coga/v1-make-push-and-open-pr-fit-large-diffs-under-g
base: main
remote: origin
reviewed: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133

## Decisions

- 2026-12-18, owner (attended): instead of hierarchical coarsening, cap the
  file table at 50 rows: per-path table up to 50 paths, else one-level
  directory grouping if that is at most 50 rows, else omit the table (counts
  plus the `git diff --name-status` pointer). Ticket Fix/Acceptance updated
  to match. Optional megalaunch re-pick change not done.
- In peer review the owner confirmed that up to 50 paths must retain the
  old overflow fallback. A 50-path body at 65,537 characters previously
  fit by grouping to 64,239. The strict row rule broke that case.
  Commit 5717fdcc3 restores the original output and adds a regression test.

## Peer review

The base advanced only for ticket state. Merge 90f646049 keeps the
published branch history and matches the tree from ticket-enter rebase.
The original diff passed the Linux suite (3,188 passed, 27 skipped), but
the new regression test failed before the correction. Current receipts
below cover the corrected head.

## PR

```yaml
title: Cap the PR file table at 50 rows so large diffs fit GitHub's body limit
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the cap in session
  4d088809-f8ab-4ef1-a5cf-2c9c70487780. Codex restored the small-diff
  overflow fallback and added the boundary test during peer review.
head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
depth: skim
rationale: >-
  The change affects presentation only. Check the tradeoff for larger
  diffs and the small-diff fallback. Boundary tests and comparisons
  against the base cover both, including the managed digests.
implementation: >-
  Up to 50 paths retain the original table and directory grouping fallback
  on overflow. Larger diffs group by parent directory with per-status
  counts. Above 50 directories, the table gives way to path and directory
  counts. Both shortened forms include the git diff command. If the body
  still exceeds 65,536 characters, the error reports three section sizes
  and suggests shortening the largest. The ticket snapshot stays literal.
deviations: >-
  The owner chose one level of grouping and a row cap over hierarchical
  grouping. Diffs above 50 paths lose individual rows even if they would fit.
limitations: >-
  Large snapshots or evidence gaps can still overflow the limit. Megalaunch
  retry behavior is unchanged. Native Windows and macOS verification is
  deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/run.py: >-
    Limit the table and report which part of an oversized body is largest.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/pr-publication/preparation/SKILL.md: >-
    Document the row cap, overflow fallback and size diagnostics.
  tests/test_open_pr.py: >-
    Exercise the three presentations, the exact body limit and the error.
review:
  reviewer: codex
  kind: self
  status: passed
  head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
  base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
  detail: >-
    Codex (GPT-6) independently reviewed Claude's implementation, then
    wrote and self-reviewed the compatibility correction. Reviewed the
    full diff against origin/main and traced Git path and rename handling,
    preparation coverage, PR creation and reuse, snapshot extraction,
    digests and refusal before gh. The 50-path regression is fixed.
    Approved the corrected head with no unresolved findings.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
    base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
    detail: "Linux (Pop!_OS 24.04 LTS), Python 3.12.12. 3,189 passed, 27 skipped, 0 failed in 232.34s."
  - command: COGA_SESSION_ROOT=$PWD/coga PYTHONPATH=$PWD/src .venv/bin/coga validate --task "$COGA_TASK_SLUG" --json
    status: passed
    head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
    base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
    detail: "One ticket validated with no issues."
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_open_pr.py
    status: passed
    head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
    base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
    detail: "Linux (Pop!_OS 24.04 LTS), Python 3.12.12. 29 passed, 0 skipped, 0 failed in 4.73s."
  - command: PYTHONPATH=$PWD/src "$TMPDIR/review311/bin/python" -m pytest -q -p no:cacheprovider tests/test_open_pr.py
    status: passed
    head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
    base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
    detail: "Linux (Pop!_OS 24.04 LTS), Python 3.11.15. 29 passed, 0 skipped, 0 failed in 5.70s."
  - command: PYTHONPATH=$PWD/src .venv/bin/python "$TMPDIR/peer_presentation.py"
    status: passed
    head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
    base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
    detail: >-
      Disposable comparison on Linux (Pop!_OS 24.04 LTS), Python 3.12.12.
      109 passed, 0 skipped, 0 failed in 0.71s. Matched origin/main byte
      for byte at 0 through 50 paths with and without preparation and for
      the 64,239-character overflow fallback. Checked digests, 50 and 51
      directories, the large example and all three largest-part diagnostics.
  - command: PYTHONPATH=$PWD/src .venv/bin/python "$TMPDIR/peer_create.py"
    status: passed
    head: 5717fdcc358bccfba9d4ddda0d25b45eacf8e133
    base: afd0e6c1b142a33c19c6be0f9f08c2b7eb7ff64a
    detail: >-
      Disposable local Git repo with a stub for gh pr create on Linux
      (Pop!_OS 24.04 LTS), Python 3.12.12. 2 passed, 0 skipped, 0 failed
      in 0.95s. 2,000 paths under 1,100 directories with 40,000 description
      characters produced a 40,873-character body with the diff command.
      A 70,000-character description failed before calling gh.
```
