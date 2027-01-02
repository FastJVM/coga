---
title: Apply Dream 2026-W53 step-scripts corrections after PR 1405
status: active
owner: nicktoper
created: 2027-01-01 08:53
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
step: 4 (review)
---

## Description

Items 1 and 2 of `apply-dream-2026-w53-doc-corrections-that-overlap`, split out because https://github.com/FastJVM/coga/pull/1405 was still an open draft when the other 28 items were applied. It edits the same section of `coga/git/step-scripts`, plus the `git/ticket-exit` README and `ticket_git.py`.

Start after #1405 merges or closes. Recheck each item against the merged text and code, then apply it or record that it is no longer true. Line numbers below refer to commit 9489095eb. Done when both items are settled; verify with `coga validate --json` and `python -m pytest`.

### 1. `coga sync <ticket>` and step exit can overwrite a remote ticket edit without a conflict check

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1405, https://github.com/FastJVM/coga/pull/1417

- shard: ks-17
- class: extract
- target: session-publish-refuses-a-carried-ticket-on-its-ow
- area: coga/git
- source: done+checkout
Target file: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`, section "Manual publish: coga sync" (lines 134-140), with a pointer from item 2 of `git/ticket-exit` if useful. The ticket's blackboard records that "Ticket-specific sync can overwrite remote edits, so the refusal omits that shortcut" (ticket.md:191, and `deviations:` at 214), but no topic says so. The two publishers differ: the session publish (plain `coga sync`) compares every path with its publish base and merges or refuses when the remote changed it (`coga/git/session-publish`, "The remote is the truth"). `git/ticket-exit`, which `coga sync <ticket>` runs for `code/*` workflows, checks only event logs. In `_scripts/git/_lib/ticket_git.py`, `publish_ticket` (line 521) fetches the base and `_stage_ticket_tree` (line 496) stages this checkout's `ticket.md` and attachments over the base's copies; `_ticket_log_plan` (line 447) is its only divergence check. So a body or blackboard edit published from another checkout with no new event in that ticket's `events.log` is silently replaced. Step-scripts currently recommends `coga sync <ticket>` "to publish blackboard and body edits" with no such caution. Proposed addition: "`coga sync <ticket>` replaces the base's copy of the ticket's non-log files with this checkout's; only the event logs are checked for divergence. If a session publish refused this ticket because the remote changed it, do not use `coga sync <ticket>` to get past the refusal. Reconcile on the base and run plain `coga sync`."

### 2. `git/ticket-exit` pushes code to the base when `branch:` equals `base:`, and the owner declined a guard

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1405, https://github.com/FastJVM/coga/pull/1417

- shard: ks-18
- class: extract
- target: v1/close-tickets-whose-pr-merged
- area: coga/git
- source: done+checkout
Target file: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`, "Branch step scripts", step 1 of `git/ticket-exit`. The topic (lines 64-65) and the script README (line 31) say "On the base, or with no branch recorded, it only publishes." That is false when `## Dev` records the same name for `branch:` and `base:`. In `_scripts/git/ticket-exit/run.py:104-121` the `start == branch` arm is tested before the base case, so on that checkout the exit runs `commit_code` (every non-Coga-state change in the tree) and pushes it to `<remote>/<base>` with no PR. `git/ticket-enter` does not catch it: `enter()` returns early when HEAD is the recorded branch (`ticket-enter/run.py:127-135`). Only `git/push-and-open-pr` refuses (`run.py:464`, "The recorded ticket branch and base must be different"), which is after the implement and peer-review exits have already pushed. `ticket-enter` never writes such a record itself; it takes a hand-written `## Dev`. The ticket's evaluator raised this as a must-fix for `coga close-merged`, and the owner declined the guard there (blackboard Decision 2: "push as often as possible (remote branch is truth: local branches are transient)", so "no guard keeps `git/ticket-exit` from committing or pushing"; the PR receipt repeats it under `limitations:`). No topic states the behavior or the decision. Add after the "only publishes" sentence, for example: "If `branch:` and `base:` name the same branch, the exit treats it as the ticket branch and commits and pushes code straight to the base. No guard checks for this, by owner decision (2026-12-16), so never record the base as `branch:`." Qualify the README sentence the same way.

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
      exit: git/ticket-exit                #   and after each step change or unfinished session.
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

## Dev

pr: https://github.com/FastJVM/coga/pull/1441
branch: coga/apply-dream-2026-w53-step-scripts-corrections-af
base: main
remote: origin
reviewed: 0f0a67373a7d9d04a5314b1ef16bbe25491ff591

## Handoff

- The owner approved proceeding before PR 1405 merged in the implement
  session. It still edits adjacent lines. Keep both warnings if resolving
  an overlap with its branch-switch instructions.
- Codex rebased onto db0d4a67c and pushed with an explicit lease. The
  patch and live ticket bytes survived unchanged. No corrections needed.

## PR

```yaml
title: Document unchecked overwrites and base pushes in ticket-exit
author: claude
author_evidence: >-
  Implement session ran Claude Code (Claude Opus 5.6).
head: 0f0a67373a7d9d04a5314b1ef16bbe25491ff591
base: db0d4a67cabb2908b6deba96587256907ec5d8fa
depth: skim
rationale: >-
  Review the two warnings and the overlap with PR 1405. The change is
  confined to documentation. Six Git cases confirmed the wording and
  the full Linux suite passed.
implementation: >-
  The step-scripts topic warns that ticket sync and step exit check only
  event logs for divergence and can overwrite remote edits. It explains
  how to recover from a session publish refusal. Both documents warn that
  recording the base as the ticket branch can push code directly to it.
deviations: >-
  The owner approved proceeding while PR 1405 was still a draft.
limitations: >-
  PR 1405 edits adjacent lines and may require conflict resolution.
  Python 3.11 was not tested. Native Windows and macOS checks are
  deferred to release. The six review cases ran in disposable scratch.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md: >-
    Documents both risks and the recovery path after a session refusal.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md: >-
    Qualifies the publication-only rule when branch and base coincide.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 0f0a67373a7d9d04a5314b1ef16bbe25491ff591
  base: db0d4a67cabb2908b6deba96587256907ec5d8fa
  detail: >-
    Codex independently reviewed the full rebased diff with no involvement
    in Claude's implementation. Traced sync dispatch, ticket enter and exit,
    log checks, staging and the later PR guard. Checked the 2026-12-16
    decision and PR 1405's branch-switch changes. Reproduced both hazards
    and their controls against disposable Git remotes. No findings or
    runtime or data format changes.
checks:
  - command: >-
      unset ${!COGA_@}; TERM=dumb PYTHONPATH=$PWD/src:$PWD/tests .venv/bin/python -m pytest -q -p no:cacheprovider -p conftest "$TMPDIR/test_step_warnings.py"
    status: passed
    head: 0f0a67373a7d9d04a5314b1ef16bbe25491ff591
    base: db0d4a67cabb2908b6deba96587256907ec5d8fa
    detail: >-
      Four temporary cases passed in 6.97s with zero skips or failures on
      Pop!_OS 24.04 LTS, Python 3.12.12. Plain sync refused conflicting
      notes. Ticket sync replaced the remote note. On main, only the
      equal branch and base record sent pending code to main.
  - command: >-
      unset ${!COGA_@}; TERM=dumb PYTHONPATH=$PWD/src:$PWD/tests .venv/bin/python -m pytest -q -p no:cacheprovider -p conftest "$TMPDIR/test_step_warnings.py" -k transition
    status: passed
    head: 0f0a67373a7d9d04a5314b1ef16bbe25491ff591
    base: db0d4a67cabb2908b6deba96587256907ec5d8fa
    detail: >-
      Two temporary cases passed in 9.40s with four deselected and zero
      skips or failures on Pop!_OS 24.04 LTS, Python 3.12.12. Step exit
      overwrote a remote note and attachment with an unchanged event log.
      A new remote event stopped the code push and preserved both edits.
  - command: >-
      unset ${!COGA_@}; TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 0f0a67373a7d9d04a5314b1ef16bbe25491ff591
    base: db0d4a67cabb2908b6deba96587256907ec5d8fa
    detail: >-
      3671 passed, 27 skipped, 0 failed in 406.58s on Linux
      (Pop!_OS 24.04 LTS, Python 3.12.12).
  - command: >-
      PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json
    status: passed
    head: 0f0a67373a7d9d04a5314b1ef16bbe25491ff591
    base: db0d4a67cabb2908b6deba96587256907ec5d8fa
    detail: >-
      Exit 0 on Pop!_OS 24.04 LTS, Python 3.12.12. No errors. One
      unrelated empty-description warning for add-a-default-agent-in-toml.
```
