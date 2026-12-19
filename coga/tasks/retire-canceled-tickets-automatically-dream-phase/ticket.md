---
title: Retire canceled tickets automatically (Dream Phase 4 or bulk retire)
status: active
owner: nicktoper
created: 2026-12-18 21:14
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

Nothing retires canceled tickets, so they pile up. Dream's Phase 4 deletes eligible done tickets on its weekly run, but it deliberately leaves every canceled ticket on disk as "retirement debt" for a human to clear with `coga retire <slug>`. Nobody does that. That path takes one launched review session per ticket and no command does it in bulk. In magicator2 on 2026-12-18 there were 38 canceled tickets in `coga/tasks/` and nothing scheduled that would ever remove them. The same debt builds up in every repo that uses Coga.

### Current behaviour (origin/main)

- `src/coga/resources/templates/coga/recurring/dream/ticket.md` around l.309–314: Phase 4 "also leaves canceled tickets for retirement" and lists them as deferred retirement debt. Around l.648: Phase 6 opens no PR for a `canceled` finding, because "retirement is its consumer".
- `src/coga/resources/templates/coga/bootstrap/retire/ticket.py` `retire()`: for a canceled ticket it creates one `direct/body` task from `src/coga/resources/retire.md` and launches it (or skips the launch with `--no-launch`). It takes one slug at a time.
- `src/coga/resources/retire.md`: the review prompt. It reads the cancellation reason, moves lasting knowledge to its canonical topic or files follow-ups, records the disposition, then runs `coga delete`.
- Background, now done: `decide-whether-coga-retire-runs-retro-on-canceled` settled that canceled tickets get the `retire.md` review rather than Retro.

### Goal

Retire canceled tickets automatically, with the same rule as done tickets: carry forward anything worth keeping, then delete the ticket. A repo running Dream weekly should end up with no canceled tickets older than one run, and no human should have to type `coga retire` once per ticket.

### Options (pick one with the owner at the start of implement)

1. **Add canceled tickets to Dream's Phase 4 (recommended).** The Retro subagent already loads the knowledge corpus once and batches tickets into themed knowledge PRs. Feed it the canceled tickets too, using the `retire.md` review rules (cancellation reason, rejected approach and why, follow-ups). Keep the same eligibility gates as done tickets (no live checkout, no open PR touching the directory). Update the Phase 4 and Phase 6 text and the run summary's retirement-debt section to match.
   Tradeoff: Dream becomes the single retirement path and its run gets a bit longer.
2. **Bulk `coga retire`.** Accept several slugs, or a `--canceled` flag that selects every canceled ticket, and run one review session over all of them instead of one task each.
   Tradeoff: it stays manual, so the debt builds up until someone runs it.
3. Both: Dream calls the bulk path.

### Acceptance

- A Dream run on a repo with canceled tickets reviews each one, carries forward its durable knowledge (knowledge PR or follow-up ticket), and deletes it. Or, for option 2, one command does the same for all of them.
- Canceled tickets with a live branch or an open PR are skipped and listed, as done tickets are.
- The Dream template, `coga/lifecycle` and `coga/cli` (the `retire` row) all describe the new behaviour. Nothing still says that canceled tickets wait for a human.
- Tests cover choosing which canceled tickets are eligible.

### First consumer

magicator2 (`manycore-com/magicator2`) has 38 canceled tickets waiting. Its repo-local Dream override, `coga/recurring/dream/ticket.md`, will need the same change once this lands.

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
