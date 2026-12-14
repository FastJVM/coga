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
step: 1 (implement)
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

- When the per-path table does not fit, coarsen grouping hierarchically: try the deepest useful prefix depth, then shallower ones, until the body fits (rows like `results/x/raw/**` with per-status counts). Keep the `git diff --name-status base...head` pointer.
- Only if even a top-level grouping does not fit, fail. The error must name the actual dominant part (snapshot size vs table size) instead of advising to shorten preparation prose, which is usually ~1.5 KB and irrelevant.
- Keep the managed markers and digests unchanged so refresh and adoption of the PR still work.
- Optional: consider whether a deterministic failure of this step should stop megalaunch from re-picking the ticket on each pass.

### Acceptance

- A unit test with ~2,000 paths under ~1,100 leaf directories plus a ~40 KB snapshot produces a body ≤ 65,536 characters with grouped rows.
- Existing small-diff and one-level-grouping cases render byte-for-byte as before.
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

The blackboard is a notepad to be written to often as the human and agent works through a task.
