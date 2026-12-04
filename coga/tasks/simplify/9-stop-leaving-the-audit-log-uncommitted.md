---
title: 9 Publish all coga state to main at session end
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga/git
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
agent: claude
---

## Description

Ordinary Coga use leaves `coga/` state uncommitted: `coga/log.md` lines with nothing that ever publishes them, and new draft tickets from `coga create` that nothing commits. It causes a steady stream of small problems (dirty-tree refusals, diverged bases, hand commits). Owner decision (2026-12-04): "push to main in general — each time at end of session we want to push all `coga/*` to main." Design and implement that rule: at the end of every Coga session (each launch, including bootstrap launches, script tickets and recurring runs, and each state-writing command), every change under `coga/` is committed and pushed to the base, without touching code or the current branch. Recurring jobs that file tickets (autofix, upstream-coga) rely on it to publish their drafts. Done when, after a representative session (create a draft, `coga ticket`, a bootstrap launch such as `coga chat` or `bootstrap/unblock`, a launch whose step exits, and usage recording), `git status` shows nothing under `coga/` modified or untracked once the session's last command has finished, and `<remote>/<base>` has those changes, with tests covering each source listed under Diagnosis and a session run from a feature branch. Lines written after a ticket's last exit (the final `script exited` and usage lines, and anything on a `done`/`canceled` ticket) must have a named publisher too; "they wait" is not an acceptable end state.

## Context

### Diagnosis (2026-12-04, verify at design)

- `logfile.append_log` is called from many places (`create`, `mark`,
  `bump`, `launch`, `launch_script`, `usage`, `notification.slack`,
  `bootstrap/unblock/ticket.py`, `recurring*`, `coga_edge.megalaunch`, ...).
- The only thing that publishes log lines is a ticket's exit script:
  `coga_edge.ticket_git.publish_ticket` commits `merged_log(base, local,
  slug)`, i.e. the base log plus **this slug's** local lines only, and
  `fast_forward_base` carries other pending appends forward in the working
  tree. So lines whose ref never runs an exit script stay dirty forever:
  draft `created` lines, `coga ticket` authoring lines, `bootstrap/*` lines
  (orient, chat, unblock), script-exit and usage lines written after a
  ticket's last exit. Snapshot of a dirty tree on this day: 8 such lines.
- Lines written **after** the exit script has published: `launch_script`'s
  `script exited with code N` and `usage.record`'s usage JSON. Once a
  ticket is `done` or `canceled`, no exit ever runs again, so even "exit
  publishes every pending line" leaves these dirty.
- Workflows with no `exit:` script (`direct/body`, `docs`, `phone-home`,
  `trim-log`, `blocker-reminders` and others; only a handful declare
  `git/ticket-exit` or `git/recurring-exit`).
- Other writers: `coga_edge.phone_home`, `coga_edge.migrate_in_progress`,
  `commands.owner`, `commands.init`, `notification.slack`. Recurring runner
  lines on template refs are owned by simplify/1's runner commit.
- `fast_forward_base` refuses to move the base when the working log is not
  a prefix extension of the base's log, so dirty lines also block
  fast-forwards.
- Owner wants this addressed: it "is creating tons of micro issues".

### Constraints

- The owner chose the rule (push all `coga/` to the base at session end);
  the design decides the mechanism: where "end of session" hooks in (launch
  teardown, command exit, `coga sync`), how it builds the commit (a
  temporary index from `<remote>/<base>` like `publish_ticket`, so it works
  from a feature branch without switching), and how it reconciles with
  concurrent pushes. It may also decide that usage/system JSON should not
  be in the tracked log at all. Fail loud on a rejected push and leave a
  record `coga sync` retries; never silently drop state.
- Scope is `coga/` only (tasks, recurring state, log, contexts and
  workflows the session edited?). Decide and state whether repo-owned
  `coga/` definitions edited by hand (contexts, workflows, `coga.toml`)
  are included or only CLI-written state; code is never included.
- A ticket on a feature branch whose step edits ticket files: say how this
  interacts with the existing exit-script publication (`git/ticket-exit`)
  and whether that path can then be simplified.
- Publication must never carry other tickets' files or code, only log
  lines (that rule is in `publish_ticket`'s contract).
- Lines must not be duplicated on the base (`merged_log` reconciles by
  content; keep that and test it). Order is append order, not timestamp
  order (a dirty tree today has a 12:45 line after 12:53 lines); the
  design states which it guarantees.
- Cover interactions with trim-log compaction, `fast_forward_base`'s prefix
  check, and two megalaunch exits publishing concurrently.

### Related

- `simplify/4-design-git-handling-of-ticket-state` lists this as one of
  several Git frictions; this ticket owns the `coga/log.md` part and
  "tickets created outside a workflow stay untracked", and simplify/4 must
  not redesign their publication.
- `simplify/7-prepare-recurring-checkout-and-dedupe-all-by-rep` exempts
  `coga/log.md` from the recurring dirty-checkout refusal as a stopgap.
- `simplify/1-simplify-recurring-around-copied-run-tickets` adds a
  recurring-runner commit for template state and outcome lines; this
  ticket's rule may subsume it (say so in the design).
- `simplify/8-turn-recurring-autofix-into-an-ordinary-job` and
  `simplify/6-remove-recurring-clone-scope` (upstream-coga) create draft
  tickets from recurring runs and depend on this rule to publish them.
- `coga/git` is attached because the design changes its contract
  ("Shared audit log", ticket-exit). Consider `coga/usage` for the usage
  lines.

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
