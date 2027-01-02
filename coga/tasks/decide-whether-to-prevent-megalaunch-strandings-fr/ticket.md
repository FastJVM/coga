---
title: Decide whether to prevent megalaunch strandings from the captured errors
status: done
owner: nicktoper
created: 2026-12-23 18:31
agent: claude
workflow:
  name: direct/body
  steps:
  - name: execute
    contexts:
    - coga/steps/direct/body
    assignee: agent
---

## Description

Read the exit-script errors captured since `megalaunch-strands-the-checkout-on-a-ticket-branch` shipped, and help the owner decide whether to fix the cause. That ticket made failures record Git's message in the ticket's `events.log`; it deliberately did not prevent them.

1. Gather every captured failure, in this repo and in the owner's other Coga repos (solarmonero is where it was first seen). Read `coga/tasks/**/events.log` and `coga/log/**`, including `coga/log/retired/`. Read other repos without changing them. Find them by looking for `coga/tasks` under the owner's code directory. The fix's PR and topics name the fixed prefix to search for.
2. For each one, record the date, ticket, Git error, blocking files, cause, and whether it stranded the checkout or stopped a queue.
3. Recommend one: do nothing, or prevent a specific cause that recurs. Put the table and recommendation on the blackboard.
4. Ask the owner to decide; if nobody is present, use `coga block` with the recommendation. If the answer is to build something, create a ticket for it with `coga create`.

Done means the owner has decided and the decision, with its evidence, is on the blackboard. Finding no failures is a valid result: recommend doing nothing. Do not implement a fix here.

## Context

- A repo captures errors only once it runs a Coga version that includes the fix. Check when each repo got it before reading an empty log as "no failures".
- The capture does not cover `enter` script failures or sessions that end without a handoff, so no log lines does not prove nothing was stranded. Ask the owner about strandings they remember.
- Known before the fix: one stranding by a background writer (solarmonero `core/46-memory-organization`, 2026-12-04). Launches there were also refused on leftover ticket branches on 2026-12-17 (uncommitted leftover copies of files already on `main`) and 2026-12-20 (cause not traced).
- Options set aside earlier: refusing the handoff when tracked files change during it, detecting background writers, and continuing the sweep from a separate worktree.
- The repo's rule is to fail loudly on rare cases, not add code to work around them, so prevention needs evidence that a cause recurs.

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

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

---

## Blockers

- [x] [2026-12-23 18:31] [agent:claude] id=20261223T183149 Wait until at least 3 weeks after the PR for megalaunch-strands-the-checkout-on-a-ticket-branch has merged (not before 2027-01-13). Checkable from the PR's merge date; no human decision needed.
  resolved: [2026-12-23 18:34] [human:nicktoper] Re-blocking with a corrected ask: the first wording named a ticket, which megalaunch would treat as a dependency and release too early.

- [x] [2026-12-23 18:34] [agent:claude] id=20261223T183414 Wait until at least 3 weeks after the fix PR described in this ticket's Context has merged, and not before 2027-01-13. Checkable from the PR merge date; no human decision needed.
  resolved: [2027-01-01 17:17] [human:nicktoper] Owner chose on 2027-01-01 to start now rather than wait until 2027-01-14: four failures were already captured since 2026-12-24, two of them blocked by files under coga/tasks/. Accepted tradeoff: a shorter sample.

- [x] [2026-12-24 17:30] [agent:claude] id=20261224T173054 Wait until 2027-01-14: 3 weeks after PR #1413 merged (91d991cab) and coga-installed was updated to it, both on 2026-12-24 about 17:30 PST. Exit-script errors are captured from then on in repos launched with that install. Checkable from the date; no human decision needed.
  resolved: [2027-01-01 17:17] [human:nicktoper] Owner chose on 2027-01-01 to start now rather than wait until 2027-01-14: four failures were already captured since 2026-12-24, two of them blocked by files under coga/tasks/. Accepted tradeoff: a shorter sample.


---

## Blocker reminders

- 79612b1e77e3 last_reminded: 2026-12-24 12:26

- bd41773df27b last_reminded: 2026-12-25 15:12

---

## Blocker checks

- bccddeabdc2dcfe7 last_checked: 2026-12-29 17:01

- 469d49ead4c4d8b9 last_checked: 2026-12-29 17:01

## Findings (2027-01-01, captures from 2026-12-24 17:30 on)

Searched `checkout-failure:` in every repo under `/home/n/Code` with a `coga/tasks`, tickets and logs, `retired/` included. Four lines, three incidents. The same magicator line also appears in its clone `codex/magicator2`. Only coga, magicator, solarmonero and their clones had commits after the install, so silence elsewhere means nothing.

| Date | Ticket | Error | Blocking files | Cause | Effect |
|---|---|---|---|---|---|
| 12-24 22:03 | magicator `core/1-tas/3c-new-tests` | `git switch main`: local changes would be overwritten | `2-slicer/4b-.../ticket.md` | A: session publish `0debc4cfe` had put this file on `main` 13 s earlier | Left on ticket branch; back on `main` by 22:04:00. Human bump, no queue |
| 12-26 12:25 | solarmonero `slices-native/3e-...` and `3c-47-...` (2 lines) | HEAD is on `exp/big-core`, neither ticket branch nor base | none | B: tickets canceled from an unrelated branch; the refusal is by design | Not stranded by Coga, no queue |
| 12-31 07:58 | solarmonero `core/78-...` | `git switch main`: tracked and untracked files would be overwritten | `coga/tasks/README.md`, tickets 79, 80, 81 | A: session publish `bcf095b6d` had put these files on `main` seconds earlier | Left on ticket branch until 08:00:34. Attended launch, no queue |

Cause A: a publish during or just after a session on a ticket branch (`coga sync`, or the session-end publish) sends other tickets' files to the base and advances local `main`. The ticket branch still shows them as changed, so `switch_carrying` in `git/_lib/ticket_git.py`, which carries only the current ticket, makes Git refuse the switch although `main` has the same bytes. `_leave_ticket_branch` in megalaunch and `coga sync` from a shell already drop such identical copies; `ticket-exit` does not.

- Reproduced on `319e40f0c` in a disposable clone: on the ticket branch, edit or create another ticket, run `coga sync`, then `coga bump`. Bump exits 1 both ways; without the sync it passes. In megalaunch that ticket is reported `failed`, the checkout returns to `main` and the queue continues.
- #1417 (merged 12-30, not yet in `coga-installed`) does not change this switch. It makes `ticket-exit` run in more cases.
- The 12-17 refusal (leftover copies of files already on `main`) fits cause A but was not traced. The 12-04 background writer has not recurred.

Recommendation: prevent cause A only. Before `ticket-exit` switches, drop other Coga state files whose bytes the local base already holds, reusing the existing rule; anything else still refuses. Do nothing for B or background writers.

## Decision (owner, 2027-01-01)

Prevent cause A; do nothing for cause B or background writers. The owner named no other strandings. Fix ticket: `bugs/ticket-exit-refuses-to-switch-over-files-the-base`.
