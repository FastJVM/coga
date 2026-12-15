---
title: A ticket held by a dead session can be taken over silently from another clone
status: active
owner: nicktoper
created: 2026-12-15 15:21
agent: claude
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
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
step: 1 (design)
---

## Description

**Problem.** The log redesign (simplify/log README, owner decisions 2026-12-04) rests on 'one writer per ticket log: only one checkout holds a ticket at a time', with a prefix check in session publish as a backstop that only detects (no lock, no merge; simplify/log/3 'Out of scope'). Nothing enforces or even surfaces who holds a ticket. When a launch dies without publishing, its clone keeps uncommitted ticket state and an open launch line, while every other clone sees the last published state and can launch, bump and finish the ticket. The rule is broken silently; the breakage surfaces only when the dead clone next tries to publish, possibly days later, as a refusal that blocks both 'git pull' and 'coga sync' and must be reconciled by hand.

**Observed case (magicator2, 2026-12-11 to 12-15), ticket core/0-gate/bring-the-weekly-full-suite-live-on-aws, workflow brief-for-human.**
1. 12-11 15:37, clone A: Codex brief step ends normally, publishes (commit bb545d84a), bumps to step 2 (human-executes).
2. 12-11 15:45, clone A: owner launches step 2 with Codex (operator=nick). The session works at least six hours: creates two GitHub deploy keys (IDs 172950824, 172950827), stores their private keys in Secrets Manager, deploys a CloudFormation stack (created 12-12 05:59 UTC), and writes all this on the blackboard. Then the supervising coga process is killed: no [system] session-end line, no session log under coga/log/, no 'coga: session state' commit. Clone A is left with modified ticket.md and events.log, uncommitted.
3. 12-14 09:18 to 12-15 10:20, clone B (human:nicktoper): ticket authoring, then a Claude launch on the same step 2, which finds the keys and stack already there and records step 2 as 'done by the owner, before this session' (wrong: the dead Codex session did it), runs steps 4-5, bumps, verifies, marks done. Nothing in clone B indicated the ticket had an open launch elsewhere.
4. 12-15, clone A: 'git pull' refuses (local changes to both files). 'coga sync' refuses both: events.log 'the remote log has lines this checkout lacks' (session_publish.conflicts, prefix rule) and ticket.md 'changed on the remote since this checkout's HEAD'. Both refusals are correct per the design.
5. Manual reconciliation: stash, fast-forward, re-append the orphan launch line at the end of events.log (the prefix rule forbids inserting it in order, so the log is now out of chronological order), add a 'Reconciled' note to the blackboard carrying the facts only clone A had (who created the keys, key IDs), coga sync (published as d63de25fc). Stash 'stale codex step-2/3 ticket state (2026-12-11)' kept in clone A.

**Costs.** Facts recorded only in the dead clone were invisible for four days and the ticket closed with a wrong attribution; a second agent redid discovery work; a non-expert owner had to diagnose a two-file refusal; the ticket log lost chronological order.

**What the migration does not change.** simplify/log 3, 5, 6 make per-ticket events.log the only ticket log and remove merge=union; this case already ran on that format. The prefix backstop is working as designed; the gap is upstream of it.

**Questions to settle in design (with the owner).** Where should 'this ticket is held elsewhere' become visible: at launch/bump/mark in another clone (needs published holder state, e.g. the launch line already in events.log once published at launch start, or a holder field), at the next command in the dead clone (see sibling ticket surface-ticket-state-stranded-by-a-killed-launch), or both? Should a launch publish its 'launched' line (and maybe a holder marker) immediately so other clones can see an open session, and what clears a stale one (heartbeat, pid+host, explicit 'coga release', timeout)? Should taking over a ticket with an open session elsewhere be refused, warned, or allowed with an explicit flag that records the takeover? When the dead clone later publishes, should it get a guided recovery (a 'coga sync --reconcile' that rebases its blackboard additions and appends orphan log lines) instead of a raw refusal? Does the answer keep the fail-loud and no-line-merge decisions, or revisit them?

Done when the owner has chosen a design and it is implemented with a test reproducing this case: launch in clone A killed before session-exit, ticket advanced from clone B, then the chosen detection or refusal fires at the chosen point.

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
