---
title: Megalaunch strands the checkout on a ticket branch when a step leaves non-ticket
  files dirty
status: active
owner: nicktoper
created: 2026-12-04 21:05
workflow: null
---

## Description

When a ticket step ends with tracked non-ticket files modified on its `coga/*` branch, megalaunch cannot return to the start branch. The queue stops after that one ticket, and the checkout stays on the ticket branch. Every later `coga megalaunch` then refuses at `capture_start_branch` ("The checkout is on the ticket branch …"), so the owner sees megalaunch launch nothing while about 18 tickets are launchable. The first failure leaves no line in `coga/log.md`, and the later refusal does not say why the checkout is there or how to recover. The owner had to debug the queue to find the cause.

### Observed (solarmonero, 2026-12-04)

1. A megalaunch sweep ran 44, 45, then `core/46-memory-organization` (implement step, workflow branch `coga/core-46-memory-organization`).
2. The 46 agent started a long benchmark campaign as a detached process (pid 909210, `harness/memory/timing.py all …`, about 6 h) writing under `results/`, then ran `coga block` ("campaign still running detached").
3. The workflow's `exit: git/ticket-exit` ran on the block. Its `git add -A` (everything but ticket state) committed the campaign's half-written output as `handoff at implement` (`0ad9e434`) and pushed the branch.
4. The campaign kept rewriting those now-tracked files (jmh.json modified, gc.log gzipped and deleted). `switch_carrying` back to `main` then failed (`error: Your local changes to the following files would be overwritten by checkout: results/…/jmh.json`; I reproduced it in a scratch clone). The exit script exited 1, recorded a `## Step exit failure` section on the ticket, and left the checkout on the ticket branch. Megalaunch treated that as a queue-stopping failure.
5. The next `coga megalaunch` refused outright at `capture_start_branch` because the checkout was on `coga/*`. The owner reported: "why megalaunch doesn't launch anything?"
6. After the owner switched back to `main` and unblocked 46, the next megalaunch reached 46 and reported `failed` without launching it, because the stale `## Step exit failure` section was still on the ticket. That stopped the whole queue again: `launched: 0`, and no ticket after 46 was tried. The recovery was to push the branch and run `coga sync core/46-memory-organization`, which cleared the section.

The original failure left no `[megalaunch]` or exit-failure line in `coga/log.md`. The only record was the exit-1 terminal summary and the section on the ticket.

### Possible directions (owner to choose)

- A ticket carrying a recorded `## Step exit failure` should be skipped (reported, like a blocker), not counted as a queue-stopping `failed`: nothing about it endangers the checkout once the run is back on its start branch.
- `git/ticket-exit` sweeps every non-ticket change with `git add -A`, so a step that leaves a live process writing into the tree commits partial output. Consider refusing the handoff (or warning) when tracked files change between staging and the switch, or documenting that long-running output must stay outside the tracked tree until done.
- Record a queue-stopping failure in `coga/log.md` (task ref, the git error, the files that blocked the switch), so it survives the terminal session.
- When megalaunch refuses on a `coga/*` branch, name the dirty non-ticket files and the git error behind the earlier stop, and give a concrete recovery (commit or stash on the ticket branch, then switch).
- Before a step's handoff completes (block or bump on a branch workflow), detect tracked non-ticket changes, or a background writer, and refuse or warn. A blocked step that leaves a live process writing into tracked paths is a legitimate research pattern, so it needs an answer either way (for example: write campaign output outside the tracked tree until it finishes, or allow running from a separate worktree).
- Consider continuing the sweep from a fresh worktree of the start branch instead of stopping the whole queue, when the only obstacle is non-ticket dirt on the stopped ticket's branch.

Code: `src/coga_edge/megalaunch.py`: `capture_start_branch` (~1285), `return_to_start_branch` (~1308), `_launch_until_stop` (~1438).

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

The blackboard is a notepad to be written to often as the human and agent works through a task.
