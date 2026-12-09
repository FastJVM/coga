---
title: 5 Rethink ticket statuses
status: draft
owner: nicktoper
contexts:
  - coga-dev/principles
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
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
step: 1 (design)
---

## Description

Shrink the ticket status set to `active`, `blocked`, `done` and `canceled`,
removing `draft` and `paused`. Then "ready to run" is the default. "Not ready
yet" is simply a ticket that cannot be launched (typically one with no
workflow), which launch detects. "Waiting on a human" is `blocked` with a
recorded reason. Whether a ticket can run is checked when it is launched, not
stored as a status. Today expressing these takes status juggling (see the problems
below).

Done when:
- `coga create` always produces `active`, and the `default_status` config
  key is gone.
- An `active` ticket without a workflow is valid.
- There is no activation step: `coga mark active` and `coga mark paused` are
  gone.
- `paused` and `draft` are gone from the CLI, validator, megalaunch,
  recurring and notifications.
- Launch and megalaunch refuse or skip (`skipped-unlaunchable`) a ticket
  with no workflow or an empty `## Description`.
- The lifecycle, megalaunch and tickets topics, the ticket template guide
  and the `bootstrap/ticket` skill describe the new model.

Migrating existing tickets is split out into
`simplify/11-migrate-draft-and-paused-tickets-to-the-new-sta`.

## Context

### Proposed direction (owner-approved 2026-12-08, for the design step to refine)

- **`active`** is live and what `coga create` writes. Megalaunch runs it if
  it can be launched. There is no separate activation step: the owner
  reported that `draft` is not really used and tickets are never activated
  by hand.
- **Undesigned tickets are not blocked.** A ticket with no workflow can't
  run, and that is obvious from the ticket itself, so it simply stays
  `active` and unlaunchable until someone adds a workflow. The validator
  stops erroring on a workflow-less `active` ticket.
- **`blocked`** means "not running until a human acts" and always carries a
  reason. It absorbs the human pause and the system pauses, not "not designed
  yet". The owner chose to keep the name `blocked` rather than rename it to
  `held`. `coga block` is allowed from any live ticket, and `coga unblock`
  releases it.
- **No activation (owner: "no need to activate").** Remove the concept, not
  only the status. Today `mark.prepare_active` also freezes a bare-string
  `workflow:` ref and seeds `step: 1`, stores the main `agent:`, checks
  required extension fields and pre-launch authoring notes, and checks that
  the step's operator resolves. Each of these either moves to the point
  where it is needed (freezing and the agent default at `coga launch` or
  `coga workflow set`; the gates in the launch-time check) or is dropped.
  The design step decides which, without reintroducing a separate
  activation command.
- **Launchability is checked at launch.** No workflow, or an empty
  `## Description`, means `coga launch` refuses. Megalaunch reuses its
  existing `skipped-unlaunchable` row (`coga_edge.megalaunch`) and widens
  when it applies, so a fresh `coga create` stub is never run by accident.
  The `--pick` prepare stage currently starts the guided `coga ticket`
  interview when `status == "draft"`; give it a new trigger (no workflow or
  an empty description) or drop the stage.
- **`paused` is removed.** Today nothing writes `paused` automatically: only
  a human runs `coga mark paused`. Recurring runs that do not finish already
  go to `blocked` with a written reason (`recurring_runner._block_if_unfinished`),
  and a timed-out ordinary launch writes no status. The `mark_paused`
  docstring about a liveness-watchdog caller is stale. So the work is
  removing the human hold (it becomes `coga block` with a reason) and every
  reader that special-cases `paused`: `coga_edge.blocker_reminders`,
  `recurring_runner` (draft/paused runs treated as needing activation),
  `bump.REWINDABLE_STATUSES`, `validate._LIVE_WORKFLOW_STATUSES`,
  `launch_script`, `launch` and megalaunch.

### Tradeoffs the owner accepted

- A ticket is runnable as soon as it has a description and a workflow, even
  if nobody has reviewed it. "Don't run this yet" for a designed ticket now
  means blocking it.
- The change touches a lot: `lifecycle`, `mark`, `bump`, `validate`,
  `launch`, `launch_script`, `recurring`/`recurring_runner`, `config`,
  `create`, notifications, the unblock bootstrap ticket,
  `coga_edge.megalaunch` and `coga_edge.blocker_reminders`
  (`grep -rln paused src/` lists them). The `bootstrap/ticket` interview
  skill, the ticket template guide (which lists the status values) and the
  status docs also mention `draft`.

### Topics to edit (cited, not attached)

These are left off `contexts:` because this ticket rewrites them; the agent
reads them as editing targets.

- `coga/lifecycle`:
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md`.
  It owns the status table, writers, blocking and resume, and dependencies.
- `coga/megalaunch`:
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md`.
  Its "Bare sweep" and "Explicit selection" sections (including the `--pick`
  draft-interview prepare stage) depend on `draft`/`paused`.
- `coga/tickets`:
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md`.
  It describes freezing a workflow ref and filling `agent:` at first
  activation.
- `coga/blackboard`:
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md`.
  It describes the pre-launch authoring-notes gate that activation enforces.

### Problems observed (2026-12-04)

- **`draft` means two things.** It is both "still being written" and "written
  but not started". Tickets filed complete from a `coga chat` session stayed
  `draft`, and a bare `coga megalaunch simplify` would have skipped all of
  them (the sweep runs only `active` and `blocked`). They had to be
  activated by hand with `coga mark active`.
- **No way to say "not ready, design pending".** `coga block` refuses a
  `draft`, so parking `simplify/4-design-git-handling-of-ticket-state` took
  `coga mark active` then `coga block`: activating a ticket only to stop it.
- **No way back to `draft`.** `coga mark` allows only active / paused /
  done / canceled. Returning ticket 4 to draft took cancel + delete +
  recreate, leaving canceled/deleted lines for the same slug in the log.
- **Overlapping waiting states.** `paused` (human pause, recurring watchdog
  pause, timed-out session) and `blocked` (open ask) both mean "not running,
  needs someone"; megalaunch and recurring each special-case them.
- History: `in-progress` was already removed; status is the "who is working"
  signal and there is no lock, per `coga/architecture`.

### Coordination

- `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code` (active) moves
  `coga_edge` code, including megalaunch and the one-shot migrations, into
  tickets. Edit whichever location the code is in when this starts.
- `simplify/9-delete-the-one-shot-migrations-after-migrating-e` deletes
  migrations once every repo has run them.
- `simplify/11-migrate-draft-and-paused-tickets-to-the-new-sta` holds the
  migration for this change.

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
